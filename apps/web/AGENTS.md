# Web & UI Rules (`apps/web/AGENTS.md`)

Read `PRODUCT.md` ("show the receipts") and `.agents/rules/design-spec.md` before UI edits.

- **Zero Compute on Frontend**: Keep portfolio math, Sharpe/drawdown, and multi-table joins out of `apps/web`. Materialize metrics in `apps/engine` or Postgres views/RPCs (`[[concepts/zero-frontend-compute]]`) and project scalar columns to strip pgvector `embedding` egress (`[[concepts/vector-egress-stripping]]`).
- **Verify**: `pnpm biome check`, `pnpm --filter web typecheck`, `cd apps/web && pnpm test --maxWorkers=4`, plus `/qa` screenshots (`.scratch/qa/` at `360x800` and `1280x900`) on visual changes.
