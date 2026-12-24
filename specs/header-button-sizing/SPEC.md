# Header Button Height To Fit Wrapped Labels

## Objective
Grow the Portfolio Trust Audits sortable header buttons from 64px to 88px (`h-16` -> `h-22`) so four-line wrapped labels at narrower panel widths stay inside the button with breathing room.

## Metric
- At 1180px (card 1109px, table 1170px) the tallest header labels (`Chance it's luck (p_seq)`, `Independent ledger (since Dec 14)`) wrap to four lines (70px) and previously overflowed the 64px button by 3px top/bottom; with `h-22` (88px) every header button shows >= 9px label clearance and all seven share one height across 320-1280px.
- `PortfolioTrustAuditsTable.test.tsx` passes asserting the header buttons use `w-full h-22`.
- `verify.sh --web --sequential` passes (biome, typecheck, build, render-audit, web tests).

## Invariants
- All seven header buttons stay one uniform height at every viewport.
- Filter chips remain the equal-width 3-column grid; filtering, sorting, `aria-sort`, counts, and row navigation unchanged.
- No label copy, column order, or table width changes.

## Simplest Acceptable Version
Swap `h-16` for `h-22` on the header `Button` className and update the one class assertion.

## Non-goals
- No copy edits, tooltips, column-width redesign, or mobile card changes.

## Acceptance Criteria
- WHEN the table renders at any supported width, THE SYSTEM SHALL give every sortable header button `w-full h-22` with no label extending past the button border.
- WHEN labels wrap to four lines below 1209px, THE SYSTEM SHALL keep them inside the button with at least 8px vertical clearance.

## Permitted Paths
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.tsx`
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.test.tsx`
- `wiki/entities/leaderboard.md`
- `specs/header-button-sizing/SPEC.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/**`, `.github/workflows/**`

## Verification Commands
- `pnpm biome check && pnpm --filter web typecheck`
- `cd apps/web && npx vitest run src/features/leaderboard/components/PortfolioTrustAuditsTable.test.tsx`
