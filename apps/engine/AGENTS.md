# Engine Rules (`apps/engine/AGENTS.md`)

Loaded when working under `apps/engine/` or `packages/config/`.

## Imports & Agency

- **Import root**: CI runs with `working-directory: apps/engine`. Import relative to `apps/engine` (`from core.config import ...`), never `from apps.engine.`, and keep `__init__.py` in every subpackage.
- **Baseline prompts stay neutral**: Keep trading heuristics, ticker filters, and fixed tool sequences out of baseline prompts (`CORE_ANALYSIS_SYSTEM_PROMPT`). Prompt evolution lives in `apps/engine/autoresearch/prompt_blocks.py` (`auto-go` / free proxy; Strata is retired).
- **Tool sync**: Sync every new tool across `packages/config/tools.json`, `apps/engine/core/llm/tools.py`, `apps/engine/autoresearch/program.md`, and `apps/engine/tests/test_tools_consistency.py`.
- **Red-Line files**: Do not edit `apps/engine/autoresearch/evaluator.py` or `apps/engine/local_autoresearch/single_prompt_ratchet.py` without explicit user approval.

## Financial, Timezone & Ledger Invariants

- Validate IV `>= 0`, spot `> 0`, option deltas, and HTTP `400`/`401`/`403`/`429` errors. Keep spot VIX separate from VIX futures ETFs.
- Use `MarketCalendar` in `America/New_York` (`09:15 ET` zero-lookahead cutoff), never naive `datetime.now()`.
- Keep ledger writes idempotent (`ON CONFLICT`), enforce FIFO lot matching, and prevent unintended shorts on exit `SELL`.

## Migrations, Replica Cache & CI

- Every new table in `db/migrations/*.sql` needs `ENABLE ROW LEVEL SECURITY` and PostgREST `GRANT`s (`tests/test_migration_grants.py`).
- Streaming replication does not forward `NOTIFY pgrst, 'reload schema'`. On `/ship` after any migration, run `./docker/archive/deploy_secondary.sh cv-minipc@minipc` and verify `200 OK` (zero `PGRST205`) on `https://benchify-archive-db.clvg.uk`.
- Piggyback periodic tasks onto existing `.github/workflows/*.yml` and pass all required secrets in every `python main.py` step `env:`.
