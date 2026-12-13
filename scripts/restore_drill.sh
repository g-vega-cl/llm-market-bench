#!/usr/bin/env bash
# Restore the newest dump into a throwaway PG 15 cluster and assert its shape.
# Proves the object can be decrypted and used, which is the only claim that matters.
set -euo pipefail

SELF_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/backup_common.sh
source "${SELF_DIR}/lib/backup_common.sh"

DRILL_IMAGE=${DRILL_IMAGE:-ankane/pgvector:latest}
EXPECTED=${EXPECTED:-${REPO_ROOT}/docker/archive/backup/expected_objects.json}
OBJECT=""
USE_SEED=0
KEEP=0

while [ $# -gt 0 ]; do
    case "$1" in
        --latest) OBJECT=$(ls -1t "${BACKUP_ROOT}"/market_bench_archive-*.dump.zst.gpg 2>/dev/null | head -1 || true) ;;
        --seed) USE_SEED=1 ;;
        --object) OBJECT=${2:-}; shift ;;
        --keep) KEEP=1 ;;
        -h|--help) sed -n '2,4p' "$0"; exit 0 ;;
        *) die 2 "unknown argument: $1" ;;
    esac
    shift
done

if [ "$USE_SEED" = "1" ]; then
    OBJECT=$(ls -1t "${BACKUP_ROOT}"/seed-*.sql.gz 2>/dev/null | head -1 || true)
    if [ -z "$OBJECT" ]; then
        REASON="no seed dump found in ${BACKUP_ROOT}"
        write_drill fail "$REASON"
        notify "restore drill FAILED - ${REASON}" || log "notify failed"
        die 2 "$REASON"
    fi
fi
[ -n "$OBJECT" ] || OBJECT=$(ls -1t "${BACKUP_ROOT}"/market_bench_archive-*.dump.zst.gpg 2>/dev/null | head -1 || true)
if [ -z "$OBJECT" ] || [ ! -r "$OBJECT" ]; then
    REASON="no dump object to restore in ${BACKUP_ROOT}"
    write_drill fail "$REASON"
    notify "restore drill FAILED - ${REASON}" || log "notify failed"
    die 2 "$REASON"
fi

container="backup-drill-$$"
restore_log=$(mktemp)
work_dir=$(mktemp -d)

cleanup() {
    if [ "$KEEP" = "1" ]; then
        log "keeping container ${container} and work dir ${work_dir}"
    else
        docker rm -f "$container" >/dev/null 2>&1 || true
        rm -rf "$work_dir"
    fi
    rm -f "$restore_log"
}
trap cleanup EXIT

log "drill: restoring $(basename "$OBJECT") with ${DRILL_IMAGE}"
docker run -d --name "$container" -e POSTGRES_PASSWORD=drill -e POSTGRES_DB=postgres \
    "$DRILL_IMAGE" >/dev/null

# Wait for the *real* server, not initdb's temporary one: a single successful
# query can land on the bootstrap server, which then shuts down under you.
healthy=0
for _ in $(seq 1 180); do
    if docker exec "$container" psql -U postgres -d postgres -tAc 'select 1' >/dev/null 2>&1; then
        healthy=$((healthy + 1))
        [ "$healthy" -ge 2 ] && break
    else
        healthy=0
    fi
    sleep 1
done
if [ "$healthy" -lt 2 ]; then
    REASON="drill cluster never became ready"
    write_drill fail "$REASON"
    notify "restore drill FAILED - ${REASON} ($(basename "$OBJECT"))" || log "notify failed"
    die 20 "$REASON"
fi

# The roles exist in production and the dump's grants reference them. Without
# them pg_restore drops 46 of 119 policies and every grant, quietly.
docker exec -i "$container" psql -U postgres -d postgres -q -v ON_ERROR_STOP=1 >/dev/null <<'SQL'
CREATE ROLE anon NOLOGIN;
CREATE ROLE authenticated NOLOGIN;
CREATE ROLE service_role NOLOGIN BYPASSRLS;
SQL

set +e
if [[ "$OBJECT" == *.sql.gz ]]; then
    zcat "$OBJECT" | docker exec -i "$container" psql -U postgres -d postgres -q \
        >"$restore_log" 2>&1
else
    gpg --batch --quiet --decrypt "$OBJECT" | zstd -d -q \
        | docker exec -i "$container" pg_restore -U postgres -d postgres \
        >"$restore_log" 2>&1
fi
restore_rc=$?
set -e

if grep -qE 'error:|errors ignored on restore' "$restore_log"; then
    head -20 "$restore_log" >&2
    REASON="pg_restore reported errors"
    write_drill fail "$REASON"
    notify "restore drill FAILED - ${REASON} ($(basename "$OBJECT"))" || log "notify failed"
    die 21 "$REASON"
fi
if [ "$restore_rc" -ne 0 ]; then
    REASON="pg_restore exited ${restore_rc}"
    write_drill fail "$REASON"
    notify "restore drill FAILED - ${REASON}" || log "notify failed"
    die 21 "$REASON"
fi

docker exec "$container" psql -U postgres -d postgres -tAc "select json_build_object(
  'tables',      (select count(*) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind='r'),
  'views',       (select count(*) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind='v'),
  'indexes',     (select count(*) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind='i'),
  'policies',    (select count(*) from pg_policies where schemaname='public'),
  'triggers',    (select count(*) from pg_trigger t join pg_class c on c.oid=t.tgrelid join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and not t.tgisinternal),
  'rls_tables',  (select count(*) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relrowsecurity),
  'extensions',  (select count(*) from pg_extension),
  'functions',   (select count(*) from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='public')
)" > "${work_dir}/objects.json"

docker exec "$container" psql -U postgres -d postgres -tAc "select json_build_object(
  'trades.executed_at',        coalesce(extract(epoch from now() - (select max(executed_at) from trades)) / 86400, 9999),
  'price_history.fetched_at',  coalesce(extract(epoch from now() - (select max(fetched_at) from price_history)) / 86400, 9999)
)" > "${work_dir}/age.json"

jq -s '{objects: .[0], age_days: .[1]}' "${work_dir}/objects.json" "${work_dir}/age.json" > "${work_dir}/actual.json"

PYTHON_BIN=${PYTHON_BIN:-}
if [ -z "$PYTHON_BIN" ]; then
    if [ -x "${REPO_ROOT}/apps/engine/.venv/bin/python3" ]; then
        PYTHON_BIN="${REPO_ROOT}/apps/engine/.venv/bin/python3"
    else
        PYTHON_BIN=$(command -v python3)
    fi
fi

if ! "$PYTHON_BIN" "${SELF_DIR}/verify_restore.py" \
        --expected "$EXPECTED" --actual "${work_dir}/actual.json"; then
    cp "${work_dir}/actual.json" "${BACKUP_ROOT}/drill-actual.json" 2>/dev/null || true
    REASON="object or recency assertion failed"
    write_drill fail "$REASON" "${work_dir}/actual.json"
    notify "restore drill FAILED - ${REASON} ($(basename "$OBJECT"))" || log "notify failed"
    die 22 "$REASON"
fi

write_drill ok "" "${work_dir}/actual.json"
notify "restore drill ok - $(basename "$OBJECT")" || log "notify failed"
log "drill ok"
