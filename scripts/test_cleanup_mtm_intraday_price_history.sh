#!/usr/bin/env bash
# Behaviour test for the mtm intraday price-history cleanup, on a throwaway PostgreSQL 15.
#
#   ./scripts/test_cleanup_mtm_intraday_price_history.sh
#
# Seeds a minimal price_history table with three synthetic 5-minute ticks plus
# preserved rows (a real daily bar inside the window, rows at both window
# boundaries, a row with volume, and an older daily bar), applies the cleanup
# migration TWICE, and runs db/tests/014_cleanup_mtm_intraday_price_history.sql.
#
# It never touches the real database and needs no credentials.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONTAINER="${MTM_PRICE_CLEANUP_TEST_CONTAINER:-mtm-price-cleanup-test-db}"
PORT="${MTM_PRICE_CLEANUP_TEST_PORT:-55435}"
PSQL=(docker exec -i -e PGPASSWORD=test "${CONTAINER}" psql -U postgres -d postgres -v ON_ERROR_STOP=1 -q)
MIGRATION="20261215170000_cleanup_mtm_intraday_price_history.sql"

cleanup() { docker rm -f "${CONTAINER}" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker rm -f "${CONTAINER}" >/dev/null 2>&1 || true
docker run --rm -d --name "${CONTAINER}" -e POSTGRES_PASSWORD=test -p "${PORT}:5432" postgres:15 >/dev/null

echo "waiting for postgres..."
ready=0
for _ in $(seq 1 60); do
    if docker inspect -f '{{.State.Running}}' "${CONTAINER}" 2>/dev/null | grep -q true; then
        if "${PSQL[@]}" -c 'select 1' >/dev/null 2>&1; then ready=1; break; fi
    fi
    sleep 1
done
if [ "${ready}" != 1 ]; then
    echo "postgres did not become ready" >&2
    docker logs --tail 20 "${CONTAINER}" >&2 || true
    exit 1
fi

"${PSQL[@]}" -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;" >/dev/null

"${PSQL[@]}" <<'SQL'
CREATE TABLE public.price_history (
    ticker     text NOT NULL,
    price      numeric NOT NULL,
    market_cap numeric NOT NULL,
    fetched_at timestamptz NOT NULL,
    open       numeric,
    high       numeric,
    low        numeric,
    close      numeric,
    volume     bigint
);

INSERT INTO public.price_history (ticker, price, market_cap, fetched_at, open, high, low, close, volume) VALUES
    -- synthetic 5-minute ticks inside the old container's window (must be deleted)
    ('SPY',  690.0, 1e11, '2026-12-15 18:08:49+00', NULL, NULL, NULL, 690.0, NULL),
    ('NVDA', 120.0, 3e12, '2026-12-15 19:05:00+00', NULL, NULL, NULL, 120.0, NULL),
    ('AAPL', 250.0, 4e12, '2026-12-15 20:05:51+00', NULL, NULL, NULL, 250.0, NULL),
    -- NULL-OHLCV shape just before the window (preserved)
    ('SPY',  688.0, 1e11, '2026-12-15 18:07:59+00', NULL, NULL, NULL, 688.0, NULL),
    -- real daily bar inside the window (preserved)
    ('SPY',  689.0, 1e11, '2026-12-15 18:30:00+00', 688, 691, 687, 690, 123456),
    -- NULL-OHLCV shape at the exclusive upper bound (preserved)
    ('SPY',  694.0, 1e11, '2026-12-15 20:10:00+00', NULL, NULL, NULL, 694.0, NULL),
    -- row with volume inside the window does not match the tick shape (preserved)
    ('AAPL', 251.0, 4e12, '2026-12-15 19:00:00+00', NULL, NULL, NULL, 251.0, 1000),
    -- older daily bar (preserved)
    ('NVDA', 118.0, 3e12, '2026-12-14 21:00:00+00', 117, 119, 116, 118, 2222);
SQL

for pass in 1 2; do
    echo "applying ${MIGRATION} (pass ${pass})"
    "${PSQL[@]}" < "${REPO_ROOT}/db/migrations/${MIGRATION}"
done

echo "running assertions"
"${PSQL[@]}" < "${REPO_ROOT}/db/tests/014_cleanup_mtm_intraday_price_history.sql"

echo "cleanup mtm intraday price-history behaviour: OK"
