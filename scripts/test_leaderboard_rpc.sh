#!/usr/bin/env bash
# Applies the leaderboard RPC migration to a throwaway Postgres 16 and runs the RPC contract tests.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPT_DIR="$ROOT/scripts"
MIGRATIONS=(
    "$ROOT/db/migrations/20261127120100_leaderboard_up_days_rpc.sql"
    "$ROOT/db/migrations/20261201130000_leaderboard_sort_rank.sql"
    "$ROOT/db/migrations/20261210120000_leaderboard_active_first_rank.sql"
    "$ROOT/db/migrations/20261211224500_leaderboard_exclude_user_bots.sql"
    "$ROOT/db/migrations/20261212003000_leaderboard_sort_trust.sql"
    "$ROOT/db/migrations/20261215150000_leaderboard_metrics_portfolio_slots.sql"
    "$ROOT/db/migrations/20261217005600_homepage_header_stats.sql"
    "$ROOT/db/migrations/20261217131000_homepage_header_stats_arena_cohort.sql"
    "$ROOT/db/migrations/20261225003000_homepage_header_stats_all_portfolios.sql"
    "$ROOT/db/migrations/20261226010000_homepage_header_stats_metric_rows.sql"
    "$ROOT/db/migrations/20261226020000_homepage_header_stats_32_cohort.sql"
    "$ROOT/db/migrations/20261227120000_auto_go_research_swarm.sql"
    "$ROOT/db/migrations/20261228120000_auto_go_swarm_phase2.sql"
)
STUB="$ROOT/db/tests/010_leaderboard_stub_schema.sql"
CONTRACTS="$ROOT/db/tests/011_leaderboard_sort_test.sql"
MINT_CONTRACTS="$ROOT/db/tests/011_leaderboard_sort_test.sql"  # reuse same file
LIVE_CONTRACTS="$ROOT/db/tests/011_leaderboard_sort_test.sql"
HEADER_CONTRACTS="$ROOT/db/tests/015_homepage_header_stats_test.sql"
SWARM_CONTRACTS="$ROOT/db/tests/016_swarm_isolation_test.sql"

CID="leaderboard-rpc-test-$$"
TMP="$(mktemp -d)"
PASS="leaderboard_test"

cleanup() {
    docker rm -f "$CID" >/dev/null 2>&1 || true
    rm -rf "$TMP"
}
trap cleanup EXIT

if [[ ! -f "${MIGRATIONS[0]}" ]]; then
    echo "FAIL: migration not found under $ROOT/db/migrations" >&2
    exit 1
fi

for m in "${MIGRATIONS[@]}"; do
    if [[ ! -f "$m" ]]; then
        echo "FAIL: migration not found: $m" >&2
        exit 1
    fi
done

# Start a fresh Postgres 16 container
docker run -d --name "$CID" -e POSTGRES_PASSWORD="$PASS" -e POSTGRES_DB=leaderboard_test postgres:16 >/dev/null

READY=0
for _ in $(seq 1 60); do
    if docker exec "$CID" psql -U postgres -d leaderboard_test -c 'SELECT 1' >/dev/null 2>&1; then
        READY=1
        break
    fi
    sleep 1
done

if [[ "$READY" != "1" ]]; then
    echo "FAIL: Postgres never became ready (unit under test did not start)" >&2
    exit 1
fi

psql_() { docker exec -i "$CID" psql -U postgres -d leaderboard_test -v ON_ERROR_STOP=1 "$@"; }

# Apply the stub schema (creates roles, tables, indexes)
psql_ -q -f - < "$STUB"

# Apply the RPC migration
for m in "${MIGRATIONS[@]}"; do
    psql_ -q -f - < "$m"
done

# Run the contract tests
psql_ -q -f - < "$CONTRACTS"
psql_ -q -f - < "$HEADER_CONTRACTS"
psql_ -q -f - < "$SWARM_CONTRACTS"

echo "PASS leaderboard + homepage header + swarm isolation RPC contracts"