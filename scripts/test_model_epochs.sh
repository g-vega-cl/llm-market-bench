#!/usr/bin/env bash
# Behaviour test for continuous model portfolios: rename migration, model epochs,
# and the trades.model_version BEFORE INSERT trigger, on a throwaway PostgreSQL 16.
#
#   ./scripts/test_model_epochs.sh
#
# CI has no database, so the pytest tests only assert SQL text and the Python bump
# command against a fake client. This script boots postgres:16, seeds pre-rename
# portfolios / decisions / trades / performance rows, applies
# 20261215130000_rename_model_portfolios.sql,
# 20261215140000_model_epochs_and_trade_version.sql, and
# 20261215160000_portfolio_epoch_provider_revision.sql, and runs
# db/tests/013_model_epochs_test.sql, whose assertions fail the script.
#
# It never touches the real database and needs no credentials.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONTAINER="${MODEL_EPOCHS_TEST_CONTAINER:-model-epochs-test-db}"
PORT="${MODEL_EPOCHS_TEST_PORT:-55435}"
PSQL=(docker exec -i -e PGPASSWORD=test "${CONTAINER}" psql -U postgres -d postgres -v ON_ERROR_STOP=1 -q)
MIGRATIONS=(
    20261215130000_rename_model_portfolios.sql
    20261215140000_model_epochs_and_trade_version.sql
    20261215160000_portfolio_epoch_provider_revision.sql
)

cleanup() { docker rm -f "${CONTAINER}" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker rm -f "${CONTAINER}" >/dev/null 2>&1 || true
docker run --rm -d --name "${CONTAINER}" -e POSTGRES_PASSWORD=test -p "${PORT}:5432" postgres:16 >/dev/null

echo "waiting for postgres..."
ready=0
consecutive=0
for _ in $(seq 1 120); do
    if docker inspect -f '{{.State.Running}}' "${CONTAINER}" 2>/dev/null | grep -q true; then
        # The initdb-phase temp server answers briefly, then shuts down; require three
        # consecutive successful probes before treating the final server as ready.
        if "${PSQL[@]}" -c 'select 1' >/dev/null 2>&1; then
            consecutive=$((consecutive + 1))
            if [ "${consecutive}" -ge 3 ]; then ready=1; break; fi
        else
            consecutive=0
        fi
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
    id       uuid PRIMARY KEY,
    owner_id text NOT NULL UNIQUE
);
CREATE TABLE public.decisions (
    id         uuid PRIMARY KEY,
    model_name text
);
CREATE TABLE public.trades (
    id           uuid PRIMARY KEY,
    portfolio_id uuid NOT NULL REFERENCES public.portfolios(id),
    ticker       text,
    signal       text,
    quantity     numeric,
    price        numeric,
    total_cost   numeric,
    realized_pnl numeric,
    decision_id  uuid,
    executed_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.portfolio_performance (
    portfolio_id uuid NOT NULL REFERENCES public.portfolios(id),
    date         date NOT NULL,
    total_equity numeric NOT NULL,
    PRIMARY KEY (portfolio_id, date)
);

INSERT INTO public.portfolios (id, owner_id) VALUES
    ('11111111-1111-1111-1111-111111111111', 'deepseek-flash'),
    ('22222222-2222-2222-2222-222222222222', 'MiniMax-M3.1-Flash'),
    ('33333333-3333-3333-3333-333333333333', 'sys-picks-gpt-6-luna'),
    ('44444444-4444-4444-4444-444444444444', 'sys-max-pain'),
    ('55555555-5555-5555-5555-555555555555', 'gpt-5.6-luna'),
    ('66666666-6666-6666-6666-666666666666', 'claude-haiku-5-5'),
    ('77777777-7777-7777-7777-777777777777', 'sys-daily-spy-close-jev-local-autoresearched'),
    ('88888888-8888-8888-8888-888888888888', 'gemini-3.5-flash-lite');

INSERT INTO public.decisions (id, model_name) VALUES
    ('bbbbbbbb-0000-0000-0000-000000000001', 'MiniMax-M3.1-Flash'),
    ('bbbbbbbb-0000-0000-0000-000000000002', 'deepseek-v9-preview');

INSERT INTO public.portfolio_performance (portfolio_id, date, total_equity) VALUES
    ('11111111-1111-1111-1111-111111111111', '2026-11-20', 10000),
    ('11111111-1111-1111-1111-111111111111', '2026-12-01', 10100),
    ('22222222-2222-2222-2222-222222222222', '2026-11-19', 10000),
    ('33333333-3333-3333-3333-333333333333', '2026-11-21', 10000),
    ('44444444-4444-4444-4444-444444444444', '2026-11-21', 10000),
    ('55555555-5555-5555-5555-555555555555', '2026-11-20', 10000),
    ('55555555-5555-5555-5555-555555555555', '2026-12-09', 9802.41),
    ('66666666-6666-6666-6666-666666666666', '2026-11-18', 10000),
    ('77777777-7777-7777-7777-777777777777', '2026-11-22', 10000);

INSERT INTO public.trades (id, portfolio_id, ticker, signal, quantity, price, decision_id, executed_at) VALUES
    ('aaaaaaaa-0000-0000-0000-000000000001', '11111111-1111-1111-1111-111111111111',
     'SPY', 'BUY', 1, 500, NULL, '2026-12-01T15:00:00Z'),
    ('aaaaaaaa-0000-0000-0000-000000000002', '22222222-2222-2222-2222-222222222222',
     'SPY', 'BUY', 1, 500, 'bbbbbbbb-0000-0000-0000-000000000001', '2026-12-03T15:00:00Z'),
    ('aaaaaaaa-0000-0000-0000-000000000003', '44444444-4444-4444-4444-444444444444',
     'SPY', 'BUY', 1, 500, NULL, '2026-12-02T15:00:00Z'),
    ('aaaaaaaa-0000-0000-0000-000000000004', '55555555-5555-5555-5555-555555555555',
     'SPY', 'SELL', 1, 500, NULL, '2026-12-09T17:34:00Z'),
    ('aaaaaaaa-0000-0000-0000-000000000005', '66666666-6666-6666-6666-666666666666',
     'SPY', 'BUY', 1, 500, NULL, '2026-12-02T15:00:00Z'),
    ('aaaaaaaa-0000-0000-0000-000000000012', '77777777-7777-7777-7777-777777777777',
     'SPY', 'BUY', 1, 500, NULL, '2026-12-05T15:00:00Z');
SQL

for migration in "${MIGRATIONS[@]}"; do
    echo "applying ${migration}"
    "${PSQL[@]}" < "${REPO_ROOT}/db/migrations/${migration}"
done

echo "running assertions"
"${PSQL[@]}" < "${REPO_ROOT}/db/tests/013_model_epochs_test.sql"

echo "model epochs behaviour: OK"
