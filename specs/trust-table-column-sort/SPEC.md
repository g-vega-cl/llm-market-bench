# Trust Audits Table Column Sorting

## Objective
Replace the Trustworthy / Excess Return toggle on the homepage Portfolio Trust Audits table with click-to-sort column headers while preserving canonical trust rank as the default order and tiebreaker.

## Metric
- `PortfolioTrustAuditsTable.test.tsx` passes with assertions that the old toggle buttons are absent, all seven headers sort on click, `aria-sort` reflects state, and equal values fall back to canonical trust order.
- `pnpm biome check && pnpm --filter web typecheck` pass; `cd apps/web && pnpm test --maxWorkers=4` passes.
- `/qa` at `1280x900` and `360x800` confirms headers render and sort without overflow.

## Invariants
- Default row order remains canonical trust rank: verdict tier (`PROMOTED`, `COLLECTING DATA`, `NO EDGE`, `DECAYING`) → `p_seq` asc → `excess_return_pct` desc → `alpaca_match_pct` desc → `live_days` desc → `portfolio_id`.
- Sorting any column uses canonical trust rank as the tiebreaker; filters, archived hiding, category chips, row-click navigation, and verdict counts are unchanged.
- Headers stay DS `TableHead` + `Button` controls with `aria-sort`; numeric columns remain right-aligned.

## Simplest Acceptable Version
Keep one local `{ key, direction } | null` sort state; first click on a header sorts numbers high-to-low, names A-to-Z, and verdict best-first; clicking the active header toggles direction. Remove the two sort buttons and the `AuditSort` state.

## Non-goals
- No server, RPC, engine, or database migration changes.
- No persisted or URL-driven sort state and no new trust score.

## Acceptance Criteria
- WHEN the table renders, THE SYSTEM SHALL NOT render the Trustworthy or Excess Return sort buttons.
- WHEN no header has been clicked, THE SYSTEM SHALL render rows in canonical trust rank order with every header `aria-sort="none"`.
- WHEN a numeric header is clicked first, THE SYSTEM SHALL sort that column descending (verdict header sorts best-first ascending, name sorts A-to-Z); a second click reverses it.
- WHEN two rows tie on the sorted column, THE SYSTEM SHALL order them by canonical trust rank.
- WHEN a sort is active, THE SYSTEM SHALL set `aria-sort` on that header only.

## Permitted Paths
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.tsx`
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.test.tsx`
- `wiki/entities/leaderboard.md`
- `specs/trust-table-column-sort/SPEC.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/**`, `.github/workflows/**`

## Verification Commands
- `pnpm biome check && pnpm --filter web typecheck`
- `cd apps/web && pnpm test --maxWorkers=4 apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.test.tsx` (via `npx vitest run`)
