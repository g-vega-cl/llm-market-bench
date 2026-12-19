# Engine Rules (`apps/engine/AGENTS.md`)

Loaded progressively when working inside `apps/engine/` or backend workflows.

## Import Root & Working Directory Parity

- CI and test runners execute with `working-directory: apps/engine`.
- Import relative to `apps/engine` (`from core.config import ...`, `from execution.portfolio import ...`) rather than `from apps.engine.` so production modules resolve identically in CI and local runs.
- Keep an `__init__.py` in every subdirectory package under `apps/engine/` so relative imports stay consistent across runners.

## Tool-First, Agency-Driven Architecture

- **Autonomous Trading & Predictor Agents**: Keep trading heuristics, ticker filters, and fixed tool-call sequences out of baseline system prompts (`CORE_ANALYSIS_SYSTEM_PROMPT`, etc.) so evaluations measure agent reasoning instead of scripted rules.
- **Provide Tools, Not Data Dumps**: Expose new data sources as callable tools synchronized across all four locations:
  1. `packages/config/tools.json`
  2. `apps/engine/core/llm/tools.py`
  3. `apps/engine/autoresearch/program.md`
  4. `apps/engine/tests/test_tools_consistency.py`
- **Autoresearch Owns Prompt Evolution**: Keep prompt mutations inside the Autoresearcher loop (`PromptResearchResult`) and `apps/engine/autoresearch/prompt_blocks.py` so benchmark baselines stay reproducible. Deterministic editorial utilities (`cleaner.py`, `newsletter_generator.py`) may use direct prompts via `auto-go` (`[[concepts/auto-go-utility-llm]]`).
- **Hermetic Local Autoresearch (Strata deprecated)**: Strata is deprecated; active inference runs on `auto-go` / free proxy. `apps/engine/autoresearch/evaluator.py` and `apps/engine/local_autoresearch/single_prompt_ratchet.py` are Red-Line files: leave them unchanged during routine tasks without explicit user approval because they guard benchmark scoring.

## Financial, Timezone & API Invariants

- **Bounds & Error Handling**: Validate non-negative implied volatility, positive spot prices, valid option deltas, and explicit HTTP 401, 403, 429, and 400 handling. Keep spot VIX separate from VIX futures ETFs because futures roll yield distorts spot volatility signals.
- **Timezone & Calendar**: Use `MarketCalendar` in `America/New_York` instead of naive `datetime.now()` to preserve the `09:15 ET` zero-lookahead cutoff across market sessions and predictors.
- **Order & Ledger Safety**: Keep ledger mutations idempotent (`ON CONFLICT` / idempotency keys), enforce FIFO lot matching, and prevent unintended short positions on exit `SELL` orders.

## Database Migrations, Replica Cache & CI Secrets

- **RLS & Grants**: Every new table in `db/migrations/*.sql` must declare `ENABLE ROW LEVEL SECURITY` and explicit PostgREST `GRANT` statements (`tests/test_migration_grants.py`).
- **MiniPC Replica Reload (`PGRST205` Guard)**: Physical PostgreSQL streaming replication does not forward `NOTIFY pgrst, 'reload schema'`, while `docker/archive/nginx.secondary.conf` routes `GET` reads to MiniPC PostgREST. On `/ship` after any migration, run `./docker/archive/deploy_secondary.sh cv-minipc@minipc` to restart `archive-postgrest` and verify `200 OK` with zero `PGRST205` errors against `https://benchify-archive-db.clvg.uk`.
- **Workflow Secrets & Piggybacking**: Piggyback periodic tasks onto existing `.github/workflows/*.yml` files rather than adding standalone workflows, and inject all required secrets (`FMP_API_KEY`, `FRED_API_KEY`, `ARCHIVE_DB_URL`, `ARCHIVE_DB_SERVICE_ROLE_KEY`, `FREE_LLM_PROXY_URL`, `FREE_PROXY_MASTER_KEY`, provider keys) in every `python main.py` step `env:` block.
