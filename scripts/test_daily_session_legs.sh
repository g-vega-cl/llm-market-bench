#!/usr/bin/env bash
# Applies the atomic daily-session-legs migration to a throwaway Postgres and runs its
# contract tests. This is the only place those two functions execute before production,
# so it is the check that matters for the lane's money paths.
#
# Usage: scripts/test_daily_session_legs.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MIGRATION="$ROOT/supabase/migrations/20261204190000_atomic_daily_session_legs.sql"
STUB="$ROOT/supabase/tests/000_daily_session_stub.sql"
CONTRACTS="$ROOT/supabase/tests/004_daily_session_legs_test.sql"
CID="bfy-session-legs-$$"
PASS="legs_test"
DB="legs_test"

cleanup() {
    docker rm -f "$CID" >/dev/null 2>&1 || true
}
trap cleanup EXIT

for f in "$STUB" "$MIGRATION" "$CONTRACTS"; do
    if [[ ! -f "$f" ]]; then
        echo "FAIL: missing $f" >&2
        exit 1
    fi
done

docker run -d --name "$CID" -e POSTGRES_PASSWORD="$PASS" -e POSTGRES_DB="$DB" postgres:16 >/dev/null

READY=0
for _ in $(seq 1 60); do
    if docker exec "$CID" psql -U postgres -d "$DB" -c 'SELECT 1' >/dev/null 2>&1; then
        READY=1
        break
    fi
    sleep 1
done
if [[ "$READY" != "1" ]]; then
    echo "FAIL: Postgres never became ready" >&2
    exit 1
fi

psql_() { docker exec -i "$CID" psql -U postgres -d "$DB" -v ON_ERROR_STOP=1 "$@"; }

# The stub has to come first: the functions are declared with `trades%ROWTYPE`.
psql_ -q -f - < "$STUB"
psql_ -q -f - < "$MIGRATION"
psql_ -q -f - < "$CONTRACTS"

echo "PASS: atomic daily session legs"
