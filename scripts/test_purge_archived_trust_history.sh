#!/usr/bin/env bash
# Behaviour test for the archived trust-history purge, on a throwaway PostgreSQL 15.
#
#   ./scripts/test_purge_archived_trust_history.sh
#
# CI has no database, so the engine-side test only asserts SQL text. This script
# boots postgres:15, seeds portfolios (active + archived), trust audits, history,
# trades and performance rows, applies the purge migration TWICE, and runs
# db/tests/012_purge_archived_trust_history.sql, whose assertions fail the script.
#
# It never touches the real database and needs no credentials.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONTAINER="${PURGE_TRUST_TEST_CONTAINER:-purge-trust-history-test-db}"
PORT="${PURGE_TRUST_TEST_PORT:-55434}"
PSQL=(docker exec -i -e PGPASSWORD=test "${CONTAINER}" psql -U postgres -d postgres -v ON_ERROR_STOP=1 -q)
MIGRATION="20261215120000_purge_archived_trust_history.sql"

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

"${PSQL[@]}" -c "CREATE ROLE anon NOLOGIN;" 2>/dev/null || true
"${PSQL[@]}" -c "CREATE ROLE authenticated NOLOGIN;" 2>/dev/null || true
"${PSQL[@]}" -c "CREATE ROLE service_role NOLOGIN BYPASSRLS;" 2>/dev/null || true
"${PSQL[@]}" -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;" >/dev/null

"${PSQL[@]}" <<'SQL'
CREATE TABLE public.portfolios (
    id       uuid PRIMARY KEY,
    owner_id text NOT NULL UNIQUE
);
CREATE TABLE public.portfolio_trust_audits (
    portfolio_id uuid PRIMARY KEY REFERENCES public.portfolios(id),
    verdict      text
);
CREATE TABLE public.portfolio_trust_audit_history (
    session_date date NOT NULL,
    portfolio_id uuid NOT NULL REFERENCES public.portfolios(id),
    trust_rank   integer NOT NULL,
    PRIMARY KEY (session_date, portfolio_id)
);
CREATE TABLE public.trades (
    id           uuid PRIMARY KEY,
    portfolio_id uuid NOT NULL REFERENCES public.portfolios(id)
);
CREATE TABLE public.portfolio_performance (
    portfolio_id uuid NOT NULL REFERENCES public.portfolios(id),
    date         date NOT NULL,
    total_equity numeric
);

INSERT INTO public.portfolios (id, owner_id) VALUES
    ('b0000000-0000-4000-8000-000000000001', 'sys-max-pain'),
    ('b0000000-0000-4000-8000-000000000002', 'sys-sector-uncorr-7d'),
    ('b0000000-0000-4000-8000-000000000003', 'deepseek-v4-flash'),
    ('b0000000-0000-4000-8000-000000000004', 'sys-daily-spy-deepseek-v4-flash');

INSERT INTO public.portfolio_trust_audits (portfolio_id, verdict) VALUES
    ('b0000000-0000-4000-8000-000000000001', 'COLLECTING DATA'),
    ('b0000000-0000-4000-8000-000000000002', 'NO EDGE'),
    ('b0000000-0000-4000-8000-000000000003', 'NO EDGE'),
    ('b0000000-0000-4000-8000-000000000004', 'NO EDGE');

INSERT INTO public.portfolio_trust_audit_history (session_date, portfolio_id, trust_rank) VALUES
    ('2026-12-13', 'b0000000-0000-4000-8000-000000000001', 1),
    ('2026-12-14', 'b0000000-0000-4000-8000-000000000001', 1),
    ('2026-12-13', 'b0000000-0000-4000-8000-000000000002', 2),
    ('2026-12-14', 'b0000000-0000-4000-8000-000000000002', 2),
    ('2026-12-13', 'b0000000-0000-4000-8000-000000000003', 3),
    ('2026-12-14', 'b0000000-0000-4000-8000-000000000003', 3),
    ('2026-12-13', 'b0000000-0000-4000-8000-000000000004', 4),
    ('2026-12-14', 'b0000000-0000-4000-8000-000000000004', 4);

INSERT INTO public.trades (id, portfolio_id) VALUES
    ('c0000000-0000-4000-8000-000000000001', 'b0000000-0000-4000-8000-000000000001'),
    ('c0000000-0000-4000-8000-000000000002', 'b0000000-0000-4000-8000-000000000003');

INSERT INTO public.portfolio_performance (portfolio_id, date, total_equity) VALUES
    ('b0000000-0000-4000-8000-000000000001', '2026-12-14', 10100.00),
    ('b0000000-0000-4000-8000-000000000003', '2026-12-14', 9802.41);
SQL

# Apply twice: the DELETE is idempotent and must be safe to re-run.
for pass in 1 2; do
    echo "applying ${MIGRATION} (pass ${pass})"
    "${PSQL[@]}" < "${REPO_ROOT}/db/migrations/${MIGRATION}"
done

echo "running assertions"
"${PSQL[@]}" < "${REPO_ROOT}/db/tests/012_purge_archived_trust_history.sql"

echo "purge archived trust history behaviour: OK"
