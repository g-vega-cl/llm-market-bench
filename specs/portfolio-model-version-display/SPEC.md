# Portfolio Model Version Display

## Objective
Show the configured LLM version (raw model id), epoch start date, and captured provider minor/snapshot revision in the portfolio detail header subtitle.

## Simplest Acceptable Version
Read the latest `portfolio_model_epochs` row for the portfolio in the existing detail loader and append `<model_id> [· <provider_revision>] · since YYYY-MM-DD` to the subtitle (closed epochs: `<start> → <end>`). Add nullable `provider_revision` populated from provider catalogs when an epoch opens.

## Non-goals
- No scheduled background refresh for same-alias provider revision changes (a manual `model-epoch --slot` run detects them).
- No revision capture for providers that expose none (OpenAI, Anthropic, MiniMax).
- No changes to non-model system portfolios (no epoch row → subtitle unchanged).

## Acceptance Criteria
- WHEN a portfolio has an open epoch, THE detail page subtitle SHALL include the raw `model_id` and `since <Eastern date of started_at>`.
- WHEN a portfolio has only closed epochs, THE subtitle SHALL include the raw `model_id` and `<start> → <end>`.
- WHEN `provider_revision` is non-null, THE subtitle SHALL include it after `model_id`.
- WHEN `main.py model-epoch --slot <slot>` opens a new epoch, THE new row SHALL store the provider catalog revision for Gemini (`version`) and DeepSeek (`name`), NULL otherwise.
- WHEN `model-epoch` sees a changed catalog revision for the same `model_id`, THE open epoch SHALL close and a new epoch with the new revision SHALL open.
- WHEN the portfolio has no epoch, THE subtitle SHALL remain unchanged.

## Permitted Paths
- `apps/web/src/features/portfolios/api/fetch-portfolios.ts`
- `apps/web/src/routes/portfolios/$portfolioId.tsx`
- `apps/web/src/features/portfolios/pages/PortfolioDetailPage.tsx`
- `apps/web/src/features/portfolios/pages/PortfolioDetailPage.test.tsx`
- `apps/web/src/features/portfolios/pages/PortfolioDetailPageBenchmark.test.tsx`
- `apps/web/src/features/portfolios/api/fetch-portfolios.test.ts`
- `apps/engine/core/llm/model_catalog.py`
- `apps/engine/cli/audit.py`
- `apps/engine/tests/test_model_epochs.py`
- `apps/engine/tests/test_model_catalog.py`
- `db/migrations/20261215160000_portfolio_epoch_provider_revision.sql`
- `db/tests/013_model_epochs_test.sql`
- `scripts/test_model_epochs.sh`
- `packages/database/database-types.ts`
- `wiki/entities/database.md`, `wiki/concepts/model-registry.md`

## Forbidden Red-Line Paths
- `db/migrations/*` beyond the approved `20261215160000_portfolio_epoch_provider_revision.sql`
- `apps/engine/autoresearch/evaluator.py`
- safety/finish-gate/hook scripts

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_model_epochs.py tests/test_model_catalog.py`
- `./scripts/test_model_epochs.sh`
- `cd apps/web && pnpm run typecheck && NODE_OPTIONS="--no-warnings --no-deprecation" npx vitest run src/features/portfolios/pages/PortfolioDetailPage.test.tsx src/features/portfolios/api/fetch-portfolios.test.ts`
- `./scripts/check_types_drift.sh`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
