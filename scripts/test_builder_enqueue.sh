#!/usr/bin/env bash
# Applies the builder-enqueue migration to a throwaway Postgres and runs its
# contract tests, including a real two-session race: one guest, two submits, one
# row, one charge.
#
# Usage: scripts/test_builder_enqueue.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Keep this list in sync when adding a migration that the contracts below touch:
# this harness is the only place the admission function is executed before production.
MIGRATIONS=(
    "$ROOT/supabase/migrations/20261203180000_atomic_builder_enqueue.sql"
)
STUB="$ROOT/supabase/tests/000_stub_schema.sql"
CONTRACTS="$ROOT/supabase/tests/003_builder_enqueue_test.sql"
CID="bfy-builder-test-$$"
TMP="$(mktemp -d)"
PASS="builder_test"

cleanup() {
    docker rm -f "$CID" >/dev/null 2>&1 || true
    rm -rf "$TMP"
}
trap cleanup EXIT

if [[ ! -f "$STUB" || ! -f "$CONTRACTS" ]]; then
    echo "FAIL: stub schema or contract file missing under $ROOT/supabase/tests" >&2
    exit 1
fi
for m in "${MIGRATIONS[@]}"; do
    if [[ ! -f "$m" ]]; then
        echo "FAIL: migration not found: $m" >&2
        exit 1
    fi
done

docker run -d --name "$CID" -e POSTGRES_PASSWORD="$PASS" -e POSTGRES_DB=builder_test postgres:16 >/dev/null

READY=0
for _ in $(seq 1 60); do
    if docker exec "$CID" psql -U postgres -d builder_test -c 'SELECT 1' >/dev/null 2>&1; then
        READY=1
        break
    fi
    sleep 1
done

if [[ "$READY" != "1" ]]; then
    echo "FAIL: Postgres never became ready (unit under test did not start)" >&2
    exit 1
fi

psql_() { docker exec -i "$CID" psql -U postgres -d builder_test -v ON_ERROR_STOP=1 "$@"; }

psql_ -q -f - < "$STUB"
for m in "${MIGRATIONS[@]}"; do
    psql_ -q -f - < "$m"
done
psql_ -q -f - < "$CONTRACTS"

# Two sessions, one guest: the second must block, then be refused, and must not
# leave a second charge behind.
psql_ -q -c "DELETE FROM public.recipe_execution_queue;
             DELETE FROM public.guest_daily_usage;
             DELETE FROM public.guest_sessions;
             INSERT INTO public.guest_sessions (id)
             VALUES ('99999999-9999-9999-9999-999999999999');"

( psql_ -tA -c "BEGIN;
                SELECT public.enqueue_builder_compile(
                    '99999999-9999-9999-9999-999999999999', TRUE,
                    'free-llm-proxy', 'free-auto', '{}'::jsonb, 10, 5, 300000);
                SELECT pg_sleep(2);
                COMMIT;" > "$TMP/a.out" 2>&1 ) &
A_PID=$!
sleep 0.5
psql_ -tA -c "SELECT public.enqueue_builder_compile(
                  '99999999-9999-9999-9999-999999999999', TRUE,
                  'free-llm-proxy', 'free-auto', '{}'::jsonb, 10, 5, 300000);" \
    > "$TMP/b.out" 2>&1 || true
wait "$A_PID"

if ! grep -q "builder_refused: single_flight" "$TMP/b.out"; then
    echo "FAIL: the overlapping submit was not refused with single_flight" >&2
    cat "$TMP/b.out" >&2
    exit 1
fi

ROWS="$(psql_ -tA -c 'SELECT COUNT(*) FROM public.recipe_execution_queue;')"
CHARGES="$(psql_ -tA -c 'SELECT COALESCE(MAX(compiles), 0) FROM public.guest_daily_usage;')"
if [[ "$ROWS" != "1" || "$CHARGES" != "1" ]]; then
    echo "FAIL: overlapping submits left rows=$ROWS charges=$CHARGES (want 1 and 1)" >&2
    exit 1
fi

echo "builder enqueue harness: ok (1 row, 1 charge, refused loser)"
