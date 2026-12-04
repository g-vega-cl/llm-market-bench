# Surface Ledger Reconciliation & IC Receipts on `/audits`

## Objective
Pre-materialize offline ledger reconciliation (`live_recipe_paper`, `recipe_backtest`) and `daily_predictions` IC / Rank-IC receipts into Supabase via an engine publisher piggybacked on `.github/workflows/audit.yml`, and render them in-flow on `/audits` inside recessed `.voxel-trough` slots with zero frontend computation and strict labeling.

## Prior Art (QMD)
- `[[entities/auditability]]`, `[[concepts/zero-frontend-compute]]`, `[[concepts/in-flow-inspection]]`, `[[concepts/rls-enforcement-standard]]`, `[[concepts/supabase-grant-convention]]`, `[[concepts/workflow-consolidation]]`.

## Acceptance Criteria
- WHEN migration `supabase/migrations/20261204200000_create_ledger_reconciliation_receipts.sql` runs, THE SYSTEM SHALL create `public.ledger_reconciliation_receipts` (`id`, `dataset_source`, `subject_key`, `oracle_engine`, `date_window`, `sample_size`, `slippage_bps`, `return_basis`, `hold_handling`, `passed`, `metrics` JSONB, `audited_at`, unique `(dataset_source, subject_key)`), enable RLS with public `SELECT` policy (`anon, authenticated`) and `service_role` write access (`GRANT SELECT` + `GRANT ALL`).
- WHEN `apps/engine/scripts/publish_ledger_receipts.py` executes against Supabase (or injected mock client), THE SYSTEM SHALL read live `strategy_recipes`, latest completed `recipe_execution_queue` backtest `result_json`, and evaluated `daily_predictions`, invoke `reconcile_live_recipe_paper`, `reconcile_recipe_backtest`, and `group_daily_prediction_rows`, and upsert bounded receipts without modifying trading/ledger tables or running `allow_nan` serialization.
- WHEN `.github/workflows/audit.yml` runs, THE SYSTEM SHALL execute `python scripts/publish_ledger_receipts.py` after existing audit steps with `SUPABASE_PROJECT_URL` and `SUPABASE_SERVICE_ROLE_KEY`.
- WHEN `/audits` renders, THE SYSTEM SHALL fetch pre-materialized `ledger_reconciliation_receipts` via a dedicated server function (`fetchLedgerReceipts`, graceful empty/error state without breaking existing `Database Audits` and `System Log Analysis` sections) and render a 3rd section (`Ledger & IC Receipts`) in-flow using `.voxel-card` / `.voxel-trough` primitives (no modals, accordions, tooltips, `sm:`/`md:`/`lg:` breakpoints, or nested cards), displaying `dataset_source`, `oracle_engine`, `date_window`, `N`, `slippage_bps`, `final_equity_drift_bps` / `IC` / `Rank-IC` (`NA` when `null`), and `PASS`/`FAIL`/`INFO` status.

## Permitted Paths
- `specs/surface-ledger-receipts/SPEC.md`
- `supabase/migrations/20261204200000_create_ledger_reconciliation_receipts.sql`
- `apps/engine/scripts/publish_ledger_receipts.py`, `apps/engine/scripts/test_publish_ledger_receipts.py`
- `.github/workflows/audit.yml`
- `apps/web/src/routes/audits/index.tsx`
- `apps/web/src/features/audits/api/fetch-ledger-receipts.ts`, `apps/web/src/features/audits/api/fetch-ledger-receipts.test.ts`
- `apps/web/src/features/audits/components/LedgerReceiptsSection.tsx`, `apps/web/src/features/audits/components/LedgerReceiptsSection.test.tsx`
- `apps/web/src/features/audits/pages/AuditsPage.tsx`, `apps/web/src/features/audits/pages/AuditsPage.test.tsx`
- `apps/web/src/features/audits/queries/keys.ts`, `apps/web/src/features/audits/queries/options.ts`, `apps/web/src/features/audits/index.ts`

## Forbidden Red-Line Paths
- `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, `apps/engine/recipes/portfolio_engine.py`, `apps/engine/recipes/backtest_accounting.py`, `apps/engine/requirements.txt`, `packages/config/*`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest scripts/test_publish_ledger_receipts.py tests/test_migration_grants.py`
- `cd apps/web && pnpm test --maxWorkers=4 --coverage`
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `./.agents/skills/verify/scripts/verify.sh`
- On `/ship`: `./docker/archive/deploy_secondary.sh cv-minipc@minipc` + `200 OK` PostgREST probe on `https://benchify-archive-db.clvg.uk/rest/v1/ledger_reconciliation_receipts?limit=1`
