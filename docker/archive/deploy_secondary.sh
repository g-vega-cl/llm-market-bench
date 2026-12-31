#!/usr/bin/env bash
set -euo pipefail

# deploy_secondary.sh
# Synchronizes edge configurations, Docker compose stacks, and secrets from Workstation to MiniPC.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

# One deploy at a time per host: two overlapping runs would rsync and restart over each other.
LOCK_FILE="${TMPDIR:-/tmp}/benchify-deploy-secondary.$(hostname -s).lock"
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
    # 75 (EX_TEMPFAIL): contention is temporary. The deploy watcher rewinds its state file on 75 so
    # an overlapping manual run cannot make it skip this commit permanently.
    echo "ERROR: another deploy_secondary.sh run is already in progress on this host (${LOCK_FILE}); retry later." >&2
    exit 75
fi

TARGET_HOST="${1:-cv-minipc@minipc}"
REMOTE_DIR="~/llm-market-bench"

echo "=== [1/6] Testing SSH reachability to ${TARGET_HOST} ==="
if ! ssh -o ConnectTimeout=5 "${TARGET_HOST}" "echo 'SSH connection successful.'" >/dev/null 2>&1; then
    echo "ERROR: Unable to connect via SSH to ${TARGET_HOST}."
    echo "Please verify that Tailscale is running and key authentication is configured."
    exit 1
fi
echo "SSH connection verified."

echo "=== [2/6] Ensuring remote workspace directories exist ==="

# A --delete sync from a checkout that lacks the gitignored .env deletes it on the edge host, and the
# "sync .env if present" steps below then skip in silence; the loss only surfaces when compose refuses
# to start a container whose env_file is gone. Refuse before touching the remote at all.
for env_rel in apps/engine/.env apps/free_llm_proxy/.env; do
    if [[ ! -f "${REPO_ROOT}/${env_rel}" ]] && ssh "${TARGET_HOST}" "test -f ${REMOTE_DIR}/${env_rel}"; then
        echo "ERROR: ${env_rel} exists on ${TARGET_HOST} but not in ${REPO_ROOT}; a --delete sync would remove it." >&2
        echo "       Deploy from the main checkout (a worktree carries no gitignored .env), or copy it in, then retry." >&2
        exit 1
    fi
done

# The rsync steps copy the working tree, not HEAD: an uncommitted edit under any synced path rides
# to the edge and into the rebuilt image (a staged negative-short picks_legs.py did exactly that on
# 2026-12-16). Refuse before the first rsync unless git proves those paths clean.
SYNCED_PATHS=("apps/engine" "apps/free_llm_proxy" "docker/archive" "packages/config")
if ! command -v git >/dev/null 2>&1 || ! git -C "${REPO_ROOT}" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "ERROR: cannot verify that ${REPO_ROOT} is a git worktree with clean synced paths." >&2
    echo "       Refusing to deploy: the rsync steps copy the working tree, not HEAD." >&2
    exit 1
fi
DIRTY_TREE="$(git -C "${REPO_ROOT}" status --porcelain -- "${SYNCED_PATHS[@]}")"
if [[ -n "${DIRTY_TREE}" ]]; then
    echo "ERROR: refusing to deploy from a dirty working tree; uncommitted changes under synced paths would be rsynced to ${TARGET_HOST}:" >&2
    printf '%s\n' "${DIRTY_TREE}" >&2
    echo "       Commit or drop these changes, then retry." >&2
    exit 1
fi

ssh "${TARGET_HOST}" "mkdir -p ${REMOTE_DIR}/docker/archive ${REMOTE_DIR}/apps/free_llm_proxy ${REMOTE_DIR}/apps/engine ${REMOTE_DIR}/packages/config"

echo "=== [3/6] Syncing configurations, trader engine, and Docker files via rsync ==="
rsync -avz --delete \
    --exclude '__pycache__' \
    --exclude '*.pyc' \
    --exclude 'data/' \
    --exclude '.env' \
    "${SCRIPT_DIR}/docker-compose.secondary.yml" \
    "${SCRIPT_DIR}/ensure_proxy_config.sh" \
    "${SCRIPT_DIR}/bootstrap_replica.sh" \
    "${SCRIPT_DIR}/promote_to_primary.sh" \
    "${SCRIPT_DIR}/Dockerfile.trader" \
    "${SCRIPT_DIR}/nginx.web.secondary.conf" \
    "${TARGET_HOST}:${REMOTE_DIR}/docker/archive/"

# Routing config is failover state, not code: a promotion rewrites nginx.secondary.conf in place and
# leaves .promoted behind, so a routine deploy must not rsync standby routing back over it. Distinguish
# "sentinel absent" (rc 1) from "cannot tell" (ssh 255, DNS/Tailscale blip) and abort on the latter:
# failing open here would silently revert a live failover.
if ssh "${TARGET_HOST}" "test -f ${REMOTE_DIR}/docker/archive/.promoted"; then
    echo "WARNING: ${TARGET_HOST} is in promoted (local-write) failover state; keeping its nginx.secondary.conf."
    echo "         Clear with: ssh ${TARGET_HOST} 'rm -f ${REMOTE_DIR}/docker/archive/.promoted' once the workstation is primary again."
else
    sentinel_rc=$?
    if [[ "${sentinel_rc}" -ne 1 ]]; then
        echo "ERROR: cannot determine failover state on ${TARGET_HOST} (ssh/test exited ${sentinel_rc})." >&2
        echo "       Refusing to sync nginx.secondary.conf: a blind sync could revert a live failover." >&2
        exit 1
    fi
    rsync -avz "${SCRIPT_DIR}/nginx.secondary.conf" "${TARGET_HOST}:${REMOTE_DIR}/docker/archive/"
fi

rsync -avz --delete \
    --exclude '__pycache__' \
    --exclude '*.pyc' \
    --exclude 'data/' \
    --exclude '.env' \
    "${REPO_ROOT}/apps/free_llm_proxy/" \
    "${TARGET_HOST}:${REMOTE_DIR}/apps/free_llm_proxy/"

rsync -avz --delete \
    --exclude '__pycache__' \
    --exclude '*.pyc' \
    --exclude '.venv' \
    --exclude 'market' \
    --exclude '.pytest_cache' \
    --exclude 'tests' \
    --exclude '*.db' \
    --exclude '*.db-wal' \
    --exclude '*.db-shm' \
    --exclude '.env' \
    "${REPO_ROOT}/apps/engine/" \
    "${TARGET_HOST}:${REMOTE_DIR}/apps/engine/"

rsync -avz --delete \
    --exclude '.env' \
    "${REPO_ROOT}/packages/config/" \
    "${TARGET_HOST}:${REMOTE_DIR}/packages/config/"

# Sync .env if present (strict owner-only permissions)
if [[ -f "${SCRIPT_DIR}/.env" ]]; then
    echo "Syncing docker/archive/.env..."
    rsync -avz --chmod=F600 "${SCRIPT_DIR}/.env" "${TARGET_HOST}:${REMOTE_DIR}/docker/archive/.env"
fi

if [[ -f "${REPO_ROOT}/apps/engine/.env" ]]; then
    echo "Syncing apps/engine/.env..."
    rsync -avz --chmod=F600 "${REPO_ROOT}/apps/engine/.env" "${TARGET_HOST}:${REMOTE_DIR}/apps/engine/.env"
fi

if [[ -f "${REPO_ROOT}/apps/free_llm_proxy/.env" ]]; then
    echo "Syncing apps/free_llm_proxy/.env..."
    rsync -avz --chmod=F600 "${REPO_ROOT}/apps/free_llm_proxy/.env" "${TARGET_HOST}:${REMOTE_DIR}/apps/free_llm_proxy/.env"
fi

echo "=== [4/6] Setting permissions on remote helper scripts and env files ==="
ssh "${TARGET_HOST}" "chmod +x ${REMOTE_DIR}/docker/archive/*.sh && for f in ${REMOTE_DIR}/docker/archive/.env ${REMOTE_DIR}/apps/engine/.env ${REMOTE_DIR}/apps/free_llm_proxy/.env; do if [ -f \"\$f\" ]; then chmod 600 \"\$f\"; fi; done"

# Workstation-only sidecar URLs must not land on the edge: strip FIRECRAWL_BASE_URL
# after the sync so a dead local service cannot look configured to the MiniPC.
ssh "${TARGET_HOST}" "python3 - <<'PY'
import os
p = os.path.expanduser('${REMOTE_DIR}/apps/engine/.env')
lines = open(p).read().splitlines(keepends=True)
kept = [line for line in lines if not line.startswith('FIRECRAWL_BASE_URL=')]
print('stripped FIRECRAWL_BASE_URL', len(lines) - len(kept))
open(p, 'w').writelines(kept)
PY"

echo "=== [5/6] Rebuilding, launching Docker containers, and reloading PostgREST schema cache on ${TARGET_HOST} ==="
BUILD_SERVICES="free-llm-proxy proxy-db-maintenance live-spy-trader trade-broadcast mtm-loop workflow-dispatcher"
UP_SERVICES="archive-db-replica archive-postgrest archive-proxy free-llm-proxy proxy-db-maintenance live-spy-trader trade-broadcast mtm-loop workflow-dispatcher"
ssh "${TARGET_HOST}" "cd ${REMOTE_DIR}/docker/archive && bash ensure_proxy_config.sh --validate-only docker-compose.secondary.yml archive-proxy market-bench-archive-proxy-replica nginx.secondary.conf && docker compose -f docker-compose.secondary.yml build ${BUILD_SERVICES} && docker compose -f docker-compose.secondary.yml run --rm -T --no-deps -u 0 --entrypoint chown free-llm-proxy -R 1000:1000 /app/apps/free_llm_proxy/data && docker compose -f docker-compose.secondary.yml up -d ${UP_SERVICES} && bash ensure_proxy_config.sh docker-compose.secondary.yml archive-proxy market-bench-archive-proxy-replica nginx.secondary.conf && bash ensure_proxy_config.sh docker-compose.secondary.yml web-proxy market-bench-web-proxy-secondary nginx.web.secondary.conf && docker compose -f docker-compose.secondary.yml restart archive-postgrest && docker compose -f docker-compose.secondary.yml ps"

echo "=== [6/6] Verifying local read replica endpoint health on ${TARGET_HOST} ==="
if ! ssh "${TARGET_HOST}" "curl -s -f -o /dev/null http://localhost:3001/rest/v1/"; then
    echo "ERROR: Local PostgREST read endpoint on ${TARGET_HOST} did not return 200 OK." >&2
    echo "       The replica is up but not serving reads; do not treat this deploy as complete. Inspect the archive-postgrest logs." >&2
    exit 1
fi
echo "PostgREST read endpoint on ${TARGET_HOST} is healthy and schema cache reloaded."

# The free-llm-proxy sits in front of every LLM call on the MiniPC; a dead container there is
# silent because callers fall back to the public proxy. Its SQLite data on free_llm_proxy_data
# used to be root:root 0644 and the image runs as uid 1000 on the workstation, so a permissions
# regression shows up as a restart loop rather than an error in the deploy output.
if ! ssh "${TARGET_HOST}" "curl -s -f -o /dev/null http://localhost:8086/health"; then
    echo "ERROR: free-llm-proxy on ${TARGET_HOST} is not answering /health." >&2
    echo "       Check 'docker logs free-llm-proxy-secondary' and the ownership of the" >&2
    echo "       free_llm_proxy_data volume (the SQLite file must be writable by the container uid)." >&2
    exit 1
fi
echo "free-llm-proxy on ${TARGET_HOST} is healthy."


# trade-broadcast is a loop with no HTTP port, so a curl probe has nothing to call and
# `docker compose up -d` returns while the container is still `starting`: poll it. This runs
# after the archive-postgrest restart above, so a relay fault can never skip the schema reload
# the migration needs.
if ! ssh "${TARGET_HOST}" bash -s <<'REMOTE_PROBE'
set -u
TARGET=market-bench-trade-broadcast
status=missing
for _ in $(seq 1 45); do
    status=$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}no-health{{end}}' "$TARGET" 2>/dev/null || echo missing)
    [ "$status" = healthy ] && break
    sleep 2
done
if [ "$status" != healthy ]; then
    echo "trade-broadcast health is ${status:-unknown}" >&2
    docker logs --tail 50 "$TARGET" >&2
    exit 1
fi
# RestartCount is cumulative for the container's lifetime: it is non-zero after any
# host reboot or after the deliberate archive-postgrest restart in [5/6], so it cannot
# be used as a crash-loop gate. Liveness + health + a functional probe are the real signal.
if [ "$(docker inspect --format '{{.State.Status}}' "$TARGET")" != running ]; then
    echo "trade-broadcast is not running" >&2
    docker logs --tail 50 "$TARGET" >&2
    exit 1
fi
# Functional probe: imports, DB reachability, grants and rendering, without claiming or sending.
cd "$HOME/llm-market-bench/docker/archive" &&
    docker compose -f docker-compose.secondary.yml exec -T trade-broadcast \
        python3 -m notifications.relay --dry-run >/dev/null
REMOTE_PROBE
then
    echo "ERROR: trade-broadcast on ${TARGET_HOST} is unhealthy, restarting, or cannot read the outbox." >&2
    echo "       The outbox will not drain; inspect 'docker logs market-bench-trade-broadcast'." >&2
    exit 1
fi
echo "trade-broadcast on ${TARGET_HOST} is healthy and can read the outbox."

# live-spy-trader health check
if ! ssh "${TARGET_HOST}" bash -s <<'REMOTE_PROBE'
set -u
TARGET=market-bench-live-spy-trader
status=missing
for _ in $(seq 1 30); do
    status=$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}no-health{{end}}' "$TARGET" 2>/dev/null || echo missing)
    [ "$status" = healthy ] && break
    sleep 2
done
if [ "$status" != healthy ]; then
    echo "live-spy-trader health is ${status:-unknown}" >&2
    docker logs --tail 50 "$TARGET" >&2
    exit 1
fi
if [ "$(docker inspect --format '{{.State.Status}}' "$TARGET")" != running ]; then
    echo "live-spy-trader is not running" >&2
    docker logs --tail 50 "$TARGET" >&2
    exit 1
fi
REMOTE_PROBE
then
    echo "ERROR: live-spy-trader on ${TARGET_HOST} is unhealthy, restarting, or not running." >&2
    echo "       Inspect 'docker logs market-bench-live-spy-trader'." >&2
    exit 1
fi
echo "live-spy-trader on ${TARGET_HOST} is healthy and running."

# proxy-db-maintenance status check (sleeps 24h between runs; verify running and not restarting/exited)
if ! ssh "${TARGET_HOST}" bash -s <<'REMOTE_PROBE'
set -u
TARGET=market-bench-proxy-db-maintenance
state=$(docker inspect --format '{{.State.Status}}' "$TARGET" 2>/dev/null || echo missing)
restarting=$(docker inspect --format '{{.State.Restarting}}' "$TARGET" 2>/dev/null || echo true)
if [ "$state" != running ] || [ "$restarting" = true ]; then
    echo "proxy-db-maintenance state=${state} restarting=${restarting}" >&2
    docker logs --tail 50 "$TARGET" >&2
    exit 1
fi
REMOTE_PROBE
then
    echo "ERROR: proxy-db-maintenance on ${TARGET_HOST} is not running cleanly." >&2
    echo "       Inspect 'docker logs market-bench-proxy-db-maintenance'." >&2
    exit 1
fi
echo "proxy-db-maintenance on ${TARGET_HOST} is running."

# mtm-loop health check (includes /tmp/mtm_loop.heartbeat freshness <= 900s)
if ! ssh "${TARGET_HOST}" bash -s <<'REMOTE_PROBE'
set -u
TARGET=market-bench-mtm-loop
status=missing
for _ in $(seq 1 30); do
    status=$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}no-health{{end}}' "$TARGET" 2>/dev/null || echo missing)
    [ "$status" = healthy ] && break
    sleep 2
done
if [ "$status" != healthy ]; then
    echo "mtm-loop health is ${status:-unknown}" >&2
    docker logs --tail 50 "$TARGET" >&2
    exit 1
fi
if [ "$(docker inspect --format '{{.State.Status}}' "$TARGET")" != running ]; then
    echo "mtm-loop is not running" >&2
    docker logs --tail 50 "$TARGET" >&2
    exit 1
fi
docker exec "$TARGET" python3 -c "import os,sys,time; p='/tmp/mtm_loop.heartbeat'; sys.exit(0 if os.path.exists(p) and (time.time() - os.path.getmtime(p)) <= 900 else 1)"
REMOTE_PROBE
then
    echo "ERROR: mtm-loop on ${TARGET_HOST} is unhealthy, stale heartbeat, restarting, or not running." >&2
    echo "       Inspect 'docker logs market-bench-mtm-loop'." >&2
    exit 1
fi
echo "mtm-loop on ${TARGET_HOST} is healthy and running."

# workflow-dispatcher health check (/tmp/workflow_dispatcher.heartbeat freshness <= 120s)
if ! ssh "${TARGET_HOST}" bash -s <<'REMOTE_PROBE'
set -u
TARGET=market-bench-workflow-dispatcher
status=missing
for _ in $(seq 1 30); do
    status=$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}no-health{{end}}' "$TARGET" 2>/dev/null || echo missing)
    [ "$status" = healthy ] && break
    sleep 2
done
if [ "$status" != healthy ]; then
    echo "workflow-dispatcher health is ${status:-unknown}" >&2
    docker logs --tail 50 "$TARGET" >&2
    exit 1
fi
if [ "$(docker inspect --format '{{.State.Status}}' "$TARGET")" != running ]; then
    echo "workflow-dispatcher is not running" >&2
    docker logs --tail 50 "$TARGET" >&2
    exit 1
fi
docker exec "$TARGET" python3 -c "import os,sys,time; p='/tmp/workflow_dispatcher.heartbeat'; sys.exit(0 if os.path.exists(p) and (time.time() - os.path.getmtime(p)) <= 120 else 1)"
REMOTE_PROBE
then
    echo "ERROR: workflow-dispatcher on ${TARGET_HOST} is unhealthy, stale heartbeat, restarting, or not running." >&2
    echo "       Inspect 'docker logs market-bench-workflow-dispatcher'." >&2
    exit 1
fi
echo "workflow-dispatcher on ${TARGET_HOST} is healthy and running."

# The live swarm loop is a user-level systemd service on this workstation, not a container.
# Restart it after the image/code sync so a process started before the alias fix can't keep
# sending auto-go. Skip silently when this host doesn't run the service.
if command -v systemctl >/dev/null 2>&1 && systemctl --user cat llm-bench-swarm-live.service >/dev/null 2>&1; then
    systemctl --user restart llm-bench-swarm-live.service
    for _ in $(seq 1 20); do
        systemctl --user is-active --quiet llm-bench-swarm-live.service && break
        sleep 1
    done
    if ! systemctl --user is-active --quiet llm-bench-swarm-live.service; then
        echo "ERROR: llm-bench-swarm-live.service is not active after restart." >&2
        systemctl --user status llm-bench-swarm-live.service --no-pager --lines=20 >&2
        exit 1
    fi
    echo "llm-bench-swarm-live on this workstation is active."
fi

echo "=== Deployment to ${TARGET_HOST} complete and services started! ==="