# Web & UI Rules (`apps/web/AGENTS.md`)

Read `PRODUCT.md` ("show the receipts") and `.agents/rules/design-spec.md` before changing components or routes.

## Zero Compute on Frontend

- Keep portfolio aggregations, Sharpe/drawdown math, and multi-table joins out of `apps/web`.
- Materialize derived metrics in `apps/engine` or PostgreSQL views/RPCs (`[[concepts/zero-frontend-compute]]`), and select explicit scalar columns to strip pgvector `embedding` egress (`[[concepts/vector-egress-stripping]]`).

## Verification

1. `pnpm biome check`
2. `pnpm --filter web typecheck`
3. `cd apps/web && pnpm test --maxWorkers=4`
4. `/qa` live browser verification with `.scratch/qa/` screenshots (`360x800` and `1280x900`) on layout or user-flow changes.
