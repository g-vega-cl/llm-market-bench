# SPEC — audit-p0-fixes

## Objective
Remediate the verified P0/P1 findings from the multi-agent audit with minimal, reversible, side-effect-free changes. No money-math, god-file, or transaction refactors in this branch (deferred to domain-reviewed follow-ups).

## Mechanical Acceptance Criteria
- WHEN the `exec_sql` migration is applied, THE SYSTEM SHALL `REVOKE ALL ON FUNCTION public.exec_sql(TEXT) FROM PUBLIC, anon, authenticated` and `GRANT EXECUTE ... TO service_role` (audit runner keeps working; anon loses arbitrary-SQL).
- WHEN `FREE_PROXY_MASTER_KEY` is unset, THE free_llm_proxy SYSTEM SHALL raise at startup (no hardcoded fallback).
- WHEN the proxy starts, THE SYSTEM SHALL NOT print any master-key characters.
- WHEN a date/queue/FRED/DTE parse fails in news_corpus/worker/analyst_personas/massive, THE SYSTEM SHALL log the exception (no silent swallow).
- WHEN an httpx client is created in update_market_barometer/evaluator, THE SYSTEM SHALL pass an explicit `timeout=`.
- WHEN the branch is done, THE removed symbols (run_lin_renko_autoresearch, build_discovery_messages, build_asset_ranking_messages, _extract_keywords, _get_90d_mentions, backfill_sector_horizon_portfolios) and deps (jsonref, pyiceberg, google-auth-oauthlib, redaxios, mitata) SHALL have zero remaining references.

## Permitted Paths
- `supabase/migrations/20261201100000_revoke_exec_sql_anon.sql` (new)
- `apps/free_llm_proxy/config.py`, `apps/free_llm_proxy/main.py`
- `apps/engine/recipes/news_corpus.py`, `apps/engine/recipes/worker.py`, `apps/engine/tools/analyst_personas.py`, `apps/engine/execution/providers/massive.py`
- `apps/engine/scripts/update_market_barometer.py`, `apps/engine/autoresearch/evaluator.py`
- dead-code files listed above; `apps/engine/requirements.txt`; `apps/web/package.json`

## Forbidden Red-Line Paths (do NOT touch here)
- money/Decimal, idempotency-key, max_pain cash, non-atomic→transaction, god-file splits, `.github/workflows/*`, new package deps.

## Exact Verification Commands
- `./apps/engine/.venv/bin/ruff check apps/engine/`
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/ -k "news or worker or analyst or massive or evaluator" -q`
- live DB: `docker exec market-bench-archive-db psql -U postgres -d market_bench_archive -c "\df+ public.exec_sql"` before/after
- `grep -rn "<removed-symbol>" apps packages` (expect 0)