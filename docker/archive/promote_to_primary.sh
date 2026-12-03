#!/usr/bin/env bash
set -euo pipefail

# promote_to_primary.sh
# Emergency failover: promote the MiniPC PostgreSQL standby to read-write primary, rewrite the archive
# proxy routing to serve mutations locally, and prove the proxy is actually serving that routing
# before declaring success.
#
# nginx.secondary.conf is a single-file bind mount, so `nginx -s reload` re-reads the stale inode and
# would silently keep the pre-failover routing. The rebind therefore goes through
# ensure_proxy_config.sh (validate -> recreate -> assert), and the .promoted sentinel stops the next
# deploy_secondary.sh run from rsyncing standby routing back over a live failover.
#
# Runs ON the MiniPC, from ~/llm-market-bench/docker/archive.
# Every gate below exits non-zero; "Failover Complete!" prints only after all of them pass.
#
# Usage: promote_to_primary.sh [--check-only] [--force-lag]
#   --check-only  evaluate the host guard and the freshness gate, print one PASS line each, and exit
#                 0/1 without promoting, rewriting routing, or writing the sentinel. Safe drill.
#   --force-lag   promote even when the standby is not streaming, is behind, or has gone quiet. Warns
#                 loudly, because the unreplayed WAL window is discarded. PROMOTE_MAX_LAG_MB=N (default
#                 32, half a WAL segment) and PROMOTE_MAX_STALL_SEC=N (default 60, seconds since the
#                 primary last spoke) raise the tolerances instead of bypassing the checks.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DB_CONTAINER="market-bench-archive-db-replica"
PROXY_CONTAINER="market-bench-archive-proxy-replica"
PROXY_SERVICE="archive-proxy"
COMPOSE_FILE="${SCRIPT_DIR}/docker-compose.secondary.yml"
NGINX_CONF="${SCRIPT_DIR}/nginx.secondary.conf"
SENTINEL="${SCRIPT_DIR}/.promoted"

CHECK_ONLY=false
FORCE_LAG=false
for arg in "$@"; do
    case "${arg}" in
    --check-only) CHECK_ONLY=true ;;
    --force-lag) FORCE_LAG=true ;;
    *)
        echo "ERROR: unknown argument: ${arg}" >&2
        exit 2
        ;;
    esac
done

MAX_LAG_MB="${PROMOTE_MAX_LAG_MB:-32}"
MAX_STALL_SEC="${PROMOTE_MAX_STALL_SEC:-60}"
for _var in MAX_LAG_MB MAX_STALL_SEC; do
    if ! [[ "${!_var}" =~ ^[0-9]+$ ]]; then
        echo "ERROR: ${_var} must be a whole number (got '${!_var}')." >&2
        exit 2
    fi
    # Force base 10: a leading zero would otherwise be parsed as octal by (( )) (08 is a hard error,
    # 010 silently means 8) and the gate would mis-compare or die mid-flight.
    printf -v "${_var}" '%s' "$((10#${!_var}))"
done

# One promotion at a time per host: two overlapping runs would each rewrite routing and recreate the
# proxy against the other's sentinel.
LOCK_FILE="${TMPDIR:-/tmp}/benchify-promote-primary.$(hostname -s).lock"
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
    # 75 (EX_TEMPFAIL): contention is temporary. The deploy watcher rewinds its state file on 75 so
    # an overlapping manual run cannot make it skip this commit permanently.
    echo "ERROR: another promote_to_primary.sh run is already in progress on this host (${LOCK_FILE}); retry later." >&2
    exit 75
fi

PSQL=(docker exec "${DB_CONTAINER}" psql -U postgres -d market_bench_archive -t -c)

echo "=== [1/5] Verifying this host is the edge node ==="
for container in "${DB_CONTAINER}" "${PROXY_CONTAINER}"; do
    if ! docker inspect "${container}" >/dev/null 2>&1; then
        echo "ERROR: this host is not the MiniPC edge node (${container} not found); run promote_to_primary.sh on the MiniPC." >&2
        exit 1
    fi
done

if [[ "$(docker inspect "${DB_CONTAINER}" --format '{{.State.Running}}' 2>/dev/null || echo false)" != "true" ]]; then
    echo "ERROR: ${DB_CONTAINER} is not running! Cannot promote."
    exit 1
fi

IS_RECOVERY="$("${PSQL[@]}" "SELECT pg_is_in_recovery();" | tr -d '[:space:]')"

# An unreadable recovery state must stop here. Falling through would let --check-only report PASS on
# a state where a real run refuses, and the gate below only understands t and f.
case "${IS_RECOVERY}" in
t | f) ;;
*)
    echo "ERROR: could not determine recovery state (got '${IS_RECOVERY}'); refusing to promote blindly." >&2
    exit 1
    ;;
esac

echo "=== [2/5] Verifying replication freshness ==="
GATE_LINE="replication gate: SKIPPED (already read-write primary)"
lag_bytes=0
if [[ "${IS_RECOVERY}" == "t" ]]; then
    # status | unreplayed bytes | seconds since the primary last spoke. Lag alone misses a dead
    # primary: a walreceiver can hold status='streaming' with a near-zero diff while receiving
    # nothing, so staleness is its own gate.
    receiver="$("${PSQL[@]}" "SELECT status || '|' || COALESCE(pg_wal_lsn_diff(pg_last_wal_receive_lsn(), pg_last_wal_replay_lsn()), 0)::bigint || '|' || COALESCE(EXTRACT(EPOCH FROM (now() - last_msg_receipt_time))::bigint, -1) FROM pg_stat_wal_receiver;" 2>/dev/null | tr -d '[:space:]' | head -1)"
    IFS='|' read -r rx_status lag_bytes rx_age <<<"${receiver}"
    [[ "${lag_bytes}" =~ ^[0-9]+$ ]] || lag_bytes=0
    [[ "${rx_age}" =~ ^[0-9]+$ ]] || rx_age=-1
    lag_mb=$((lag_bytes / 1048576))

    if [[ "${rx_status}" != "streaming" ]]; then
        if [[ "${FORCE_LAG}" != "true" ]]; then
            echo "ERROR: standby is not streaming (status=${rx_status:-none}); refusing to promote. Re-run with --force-lag to override." >&2
            exit 1
        fi
        echo "WARNING: --force-lag given; standby status is '${rx_status:-none}', not streaming - promoting anyway, that window is discarded." >&2
        GATE_LINE="replication gate: PASSed under --force-lag (status=${rx_status:-none}, lag ${lag_bytes} bytes)"
    elif (( lag_bytes > MAX_LAG_MB * 1048576 )); then
        if [[ "${FORCE_LAG}" != "true" ]]; then
            echo "ERROR: replay lag ${lag_bytes} bytes ($((lag_bytes / 1024)) KiB) exceeds threshold ${MAX_LAG_MB} MB ($((MAX_LAG_MB * 1024)) KiB); refusing to promote. Override: --force-lag or PROMOTE_MAX_LAG_MB=$((lag_bytes / 1048576 + 1 ))." >&2
            exit 1
        fi
        echo "WARNING: --force-lag given; promoting with ${lag_mb} MB of unreplayed WAL - that window is discarded." >&2
        GATE_LINE="replication gate: PASSed under --force-lag (lag ${lag_bytes} bytes)"
    elif (( rx_age < 0 || rx_age > MAX_STALL_SEC )); then
        if [[ "${FORCE_LAG}" != "true" ]]; then
            echo "ERROR: no WAL message from the primary for ${rx_age}s (limit ${MAX_STALL_SEC}s) while status='streaming'; the standby is stalled, refusing to promote. Override: --force-lag or PROMOTE_MAX_STALL_SEC=." >&2
            exit 1
        fi
        echo "WARNING: --force-lag given; promoting with no primary contact for ${rx_age}s - that window is discarded." >&2
        GATE_LINE="replication gate: PASSed under --force-lag (stalled ${rx_age}s)"
    else
        echo "   standby streaming, replay lag ${lag_mb} MB (threshold ${MAX_LAG_MB} MB), last message ${rx_age}s ago."
        GATE_LINE="replication gate: PASS (streaming, lag ${lag_bytes} bytes, last contact ${rx_age}s ago)"
    fi
fi

if [[ "${CHECK_ONLY}" == "true" ]]; then
    echo "host guard: PASS"
    echo "${GATE_LINE}"
    exit 0
fi

case "${IS_RECOVERY}" in
t)
    echo "=== [3/5] Promoting PostgreSQL standby to primary ==="
    docker exec "${DB_CONTAINER}" su - postgres -c "pg_ctl promote -D /var/lib/postgresql/data"

    # Poll instead of sleeping: pg_ctl promote returns before the server itself leaves recovery.
    NEW_STATE="${IS_RECOVERY}"
    for _ in $(seq 1 15); do
        NEW_STATE="$("${PSQL[@]}" "SELECT pg_is_in_recovery();" | tr -d '[:space:]')"
        [[ "${NEW_STATE}" == "f" ]] && break
        sleep 1
    done
    if [[ "${NEW_STATE}" != "f" ]]; then
        echo "ERROR: ${DB_CONTAINER} is still in recovery (pg_is_in_recovery = ${NEW_STATE}) after promotion."
        exit 1
    fi
    echo "New recovery state: ${NEW_STATE} (f = primary read-write)"
    ;;
f)
    echo "INFO: Database is already in read-write primary mode (pg_is_in_recovery = false)."
    ;;
*)
    echo "ERROR: could not determine recovery state (got '${IS_RECOVERY}'); refusing to promote blindly." >&2
    exit 1
    ;;
esac

echo "=== [4/5] Switching Nginx routing to 100% local processing ==="
# Replace upstream mapping to route all methods (reads + writes) locally
sed -i.bak 's/default primary_write_backend;/default local_read_backend;/g' "${NGINX_CONF}"
sed -i 's/POST    primary_write_backend;/POST    local_read_backend;/g' "${NGINX_CONF}"
sed -i 's/PUT     primary_write_backend;/PUT     local_read_backend;/g' "${NGINX_CONF}"
sed -i 's/PATCH   primary_write_backend;/PATCH   local_read_backend;/g' "${NGINX_CONF}"
sed -i 's/DELETE  primary_write_backend;/DELETE  local_read_backend;/g' "${NGINX_CONF}"

# The seds are whitespace-literal, so assert the rewrite landed instead of trusting it: only the
# now-unused `upstream primary_write_backend` block may survive.
routing_refs="$(grep -c 'primary_write_backend' "${NGINX_CONF}" || true)"
if ! grep -q 'default local_read_backend' "${NGINX_CONF}" || [[ "${routing_refs}" -gt 1 ]]; then
    echo "ERROR: routing rewrite incomplete (${routing_refs} 'primary_write_backend' reference(s) left; only the upstream block may remain)." >&2
    echo "       Nothing was rebound. Fix ${NGINX_CONF} by hand, then re-run this script." >&2
    exit 1
fi

# Written before the rebind so that even a failed rebind cannot be reverted by a later deploy.
printf '%s promoted on %s by %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$(hostname)" "$(id -un)" > "${SENTINEL}"

echo "   rebinding ${PROXY_CONTAINER} (validate -> recreate -> assert)..."
# 9>&-: the child takes its own lock on fd 9; closing ours across the boundary keeps the two locks
# from aliasing and makes "who holds the promote lock" explicit rather than inherited.
if ! bash "${SCRIPT_DIR}/ensure_proxy_config.sh" \
    "${COMPOSE_FILE}" "${PROXY_SERVICE}" "${PROXY_CONTAINER}" "${NGINX_CONF}" 9>&-; then
    echo "ERROR: PostgreSQL is promoted and ${SENTINEL} exists, but ${PROXY_CONTAINER} still serves the pre-failover routing." >&2
    echo "       Writes still point at the dead primary. Re-run by hand:" >&2
    echo "         cd ${SCRIPT_DIR} && bash ensure_proxy_config.sh docker-compose.secondary.yml ${PROXY_SERVICE} ${PROXY_CONTAINER} nginx.secondary.conf" >&2
    exit 1
fi

echo "=== [5/5] Verifying failover state ==="
if ! docker exec "${PROXY_CONTAINER}" grep -q 'default local_read_backend' /etc/nginx/nginx.conf; then
    echo "ERROR: the running proxy does not show local write routing; failover is NOT complete." >&2
    exit 1
fi
echo "   proxy serves local write routing."

# Split-brain check: primary-workstation is an extra_hosts alias inside the proxy container, NOT a
# host-level name, so resolve it there and probe the address from this host.
WORKSTATION_IP="$(docker exec "${PROXY_CONTAINER}" getent hosts primary-workstation 2>/dev/null | awk 'NR==1{print $1}')"
if [[ -z "${WORKSTATION_IP}" ]]; then
    echo "   NOTE: primary-workstation does not resolve inside ${PROXY_CONTAINER}; split-brain check skipped."
elif curl -fsS --max-time 3 -o /dev/null "http://${WORKSTATION_IP}:3001/rest/v1/"; then
    echo "   WARNING: the workstation archive API still answers at ${WORKSTATION_IP}:3001."
    echo "            Two live primaries can accept writes. Stop the workstation archive stack before trusting this state."
else
    echo "   workstation archive API is not answering at ${WORKSTATION_IP}:3001 (expected)."
fi

echo "=== Failover Complete! ==="
echo "MiniPC is now the read-write database and API gateway for benchify.dev."
echo
echo "Demotion (reverse failover), run from the workstation once it is healthy again:"
echo "  1. stop this host's write surface:  docker compose -f docker-compose.secondary.yml stop archive-postgrest"
echo "  2. demote this database: pg_rewind against the recovered workstation primary, or re-run bootstrap_replica.sh"
echo "     NOTE: both discard every write this host accepted during the failover. Export what you need first."
echo "  3. rm -f ${SENTINEL}"
echo "  4. (on the workstation) ./docker/archive/deploy_secondary.sh cv-minipc@minipc   # restores standby routing + rebinds the proxy"
