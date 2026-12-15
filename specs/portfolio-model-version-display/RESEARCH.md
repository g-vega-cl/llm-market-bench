# Research: Portfolio Model Version Display

## Existing structure
- Portfolio detail route loader: `apps/web/src/routes/portfolios/$portfolioId.tsx` (`getPortfolioData` server fn).
- Page header subtitle: `apps/web/src/features/portfolios/pages/PortfolioDetailPage.tsx` currently renders `Portfolio analysis and performance timeline.`
- `portfolio_model_epochs` (migration `20261215140000_model_epochs_and_trade_version.sql`) stores `portfolio_id, model_id, started_at, ended_at`; public read RLS + grants already applied. No web consumer before this change.
- `packages/database/database-types.ts` has the `portfolio_model_epochs` table block.
- Wiki prior art: `wiki/entities/database.md` (`portfolio_model_epochs` entry), `wiki/concepts/model-registry.md` (continuous portfolios, bumping a model version), `wiki/concepts/daily-move.md` (Portfolio Detail Page header), `wiki/concepts/system-portfolios.md`.

## Provider revision probes (2026-12-15, production keys)
One 1-token call per provider, plus read-only model catalog lists:

| Configured id | Inference response model/version | Catalog revision field |
| :--- | :--- | :--- |
| `gpt-6-luna` | `gpt-6-luna` | none (`id` only; `created` timestamp) |
| `claude-haiku-5-5` | `claude-haiku-5-5` | none (`id`, `display_name`, `created_at`) |
| `gemini-3.5-flash-lite` | `model_version: gemini-3.5-flash-lite` | `version: "3.5-flash-lite-07-2026"` |
| `deepseek-flash` | `deepseek-flash` | `name: "DeepSeek-V4.1-Flash"` |
| `MiniMax-M3.1-Flash` | `MiniMax-M3.1-Flash` | none (`id`, `display_name`, `created_at`) |

Inference responses echo the configured alias for every provider, so only the Gemini and DeepSeek catalogs expose a distinct minor/snapshot code.

## Current database state (pre-migration)
- 28 epoch rows exist (17 open, 11 closed); migration backfills current open Gemini and DeepSeek epochs only.
