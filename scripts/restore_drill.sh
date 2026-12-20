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

DRILL_RECORDED=0
REASON=""
container="backup-drill-$$"
restore_log=$(mktemp)
work_dir=$(mktemp -d)

fail_drill() {
    local rc=$1 reason=$2 actual=${3:-}
    DRILL_RECORDED=1
    write_drill fail "$reason" "$actual"
    notify "restore drill FAILED - ${reason} ($(basename "${OBJECT:-unknown}"))" || log "notify failed"
    die "$rc" "$reason"
}

cleanup() {
    local exit_rc=$?
    if [ "$exit_rc" -ne 0 ] && [ "${DRILL_RECORDED:-0}" != "1" ]; then
        write_drill fail "${REASON:-restore drill exited unexpectedly (rc=${exit_rc})}"
        notify "restore drill FAILED - ${REASON:-unexpected exit (rc=${exit_rc})} ($(basename "${OBJECT:-unknown}"))" || log "notify failed"
    fi
    if [ "$KEEP" = "1" ]; then
        log "keeping container ${container} and work dir ${work_dir}"
    else
        docker rm -f "$container" >/dev/null 2>&1 || true
        rm -rf "$work_dir"
    fi
    rm -f "$restore_log"
}
trap cleanup EXIT

if [ "$USE_SEED" = "1" ]; then
    OBJECT=$(ls -1t "${BACKUP_ROOT}"/seed-*.sql.gz 2>/dev/null | head -1 || true)
    if [ -z "$OBJECT" ]; then
        fail_drill 2 "no seed dump found in ${BACKUP_ROOT}"
    fi
fi
[ -n "$OBJECT" ] || OBJECT=$(ls -1t "${BACKUP_ROOT}"/market_bench_archive-*.dump.zst.gpg 2>/dev/null | head -1 || true)
if [ -z "$OBJECT" ] || [ ! -r "$OBJECT" ]; then
    fail_drill 2 "no dump object to restore in ${BACKUP_ROOT}"
fi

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
    fail_drill 20 "drill cluster never became ready"
fi

# The roles exist in production and the dump's grants reference them. Without
# them pg_restore drops policies referencing them and every grant, quietly.
docker exec -i "$container" psql -U postgres -d postgres -q -v ON_ERROR_STOP=1 >/dev/null <<'SQL'
CREATE ROLE anon NOLOGIN;
CREATE ROLE authenticated NOLOGIN;
CREATE ROLE service_role NOLOGIN BYPASSRLS;
SQL

set +e
if [[ "$OBJECT" == *.sql.gz ]]; then
    zcat "$OBJECT" | docker exec -i "$container" psql -U postgres -d postgres -q -v ON_ERROR_STOP=1 \
        >"$restore_log" 2>&1
else
    gpg --batch --quiet --decrypt "$OBJECT" | zstd -d -q \
        | docker exec -i "$container" pg_restore -U postgres -d postgres \
        >"$restore_log" 2>&1
fi
restore_rc=$?
set -e

if grep -qiE 'error:|errors ignored on restore' "$restore_log"; then
    head -20 "$restore_log" >&2
    fail_drill 21 "pg_restore reported errors"
fi
if [ "$restore_rc" -ne 0 ]; then
    fail_drill 21 "pg_restore exited ${restore_rc}"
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

docker exec "$container" psql -U postgres -d postgres -tAc "select json_build_object(
  'anon',          (select count(*) from information_schema.role_table_grants where table_schema='public' and grantee='anon'),
  'authenticated', (select count(*) from information_schema.role_table_grants where table_schema='public' and grantee='authenticated')
)" > "${work_dir}/grants.json"

jq -s '{objects: .[0], age_days: .[1], grants: .[2]}' "${work_dir}/objects.json" "${work_dir}/age.json" "${work_dir}/grants.json" > "${work_dir}/actual.json"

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
    fail_drill 22 "object or recency assertion failed" "${work_dir}/actual.json"
fi

DRILL_RECORDED=1
write_drill ok "" "${work_dir}/actual.json"
notify "restore drill ok - $(basename "$OBJECT")" || log "notify failed"
log "drill ok"
