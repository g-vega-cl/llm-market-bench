#!/usr/bin/env bash
# Behaviour test for the trade broadcast outbox, on a throwaway PostgreSQL 15.
#
#   ./scripts/test_trade_broadcast.sh
#
# CI has no database and apps/engine/conftest.py blocks sockets, so the engine-side
# test (apps/engine/tests/test_trade_broadcast_scope.py) can only assert SQL text.
# This script proves the behaviour: it boots postgres:15, builds mock versions of
# the four tables the trigger reads, applies BOTH migrations, and runs
# supabase/tests/trade_broadcast_test.sql, whose assertions fail the script.
#
# It never touches the real database and needs no credentials.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONTAINER="${TRADE_BROADCAST_TEST_CONTAINER:-trade-broadcast-test-db}"
PORT="${TRADE_BROADCAST_TEST_PORT:-55433}"
PSQL=(docker exec -i -e PGPASSWORD=test "${CONTAINER}" psql -U postgres -d postgres -v ON_ERROR_STOP=1 -q)

cleanup() { docker rm -f "${CONTAINER}" >/dev/null 2>&1 || true; }
trap cleanup EXIT

# Always start clean: a container left shutting down on the same name/port would
# otherwise fail the connection on the first probe.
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

"${PSQL[@]}" -c "CREATE ROLE anon NOLOGIN;" 2>/dev/null || true
"${PSQL[@]}" -c "CREATE ROLE authenticated NOLOGIN;" 2>/dev/null || true
"${PSQL[@]}" -c "CREATE ROLE service_role NOLOGIN BYPASSRLS;" 2>/dev/null || true
"${PSQL[@]}" -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;" >/dev/null

"${PSQL[@]}" <<'SQL'
CREATE TABLE public.portfolios (
    id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id text NOT NULL UNIQUE
);
CREATE TABLE public.decisions (
    id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    reasoning text
);
CREATE TABLE public.daily_stock_picks (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    basket_id  uuid NOT NULL,
    ticker     text NOT NULL,
    reasoning  text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.trades (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    portfolio_id uuid NOT NULL REFERENCES public.portfolios(id),
    ticker       text,
    signal       text,
    quantity     integer,
    price        numeric,
    total_cost   numeric,
    realized_pnl numeric,
    reasoning    text,
    decision_id  uuid,
    executed_at  timestamptz NOT NULL DEFAULT now()
);
INSERT INTO public.portfolios (id, owner_id) VALUES
    ('11111111-1111-1111-1111-111111111111', 'sys-picks-gpt-6-luna'),
    ('22222222-2222-2222-2222-222222222222', 'test_model'),
    ('33333333-3333-3333-3333-333333333333', 'sys-daily-spy-MiniMax-M3');
SQL

for migration in 20261205120000_create_trade_broadcast_outbox.sql 20261205130000_trade_broadcast_delivery_fixes.sql 20261205140000_trade_broadcast_send_intent.sql 20261205150000_trade_broadcast_live_window.sql; do
    echo "applying ${migration}"
    "${PSQL[@]}" < "${REPO_ROOT}/supabase/migrations/${migration}"
done

echo "running assertions"
"${PSQL[@]}" < "${REPO_ROOT}/supabase/tests/trade_broadcast_test.sql"

echo "trade broadcast behaviour: OK"
