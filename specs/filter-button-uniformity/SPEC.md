# Uniform Trust Audit Table Controls

## Objective
Make the Portfolio Trust Audits filter chips equal width and the sortable column-header buttons equal height so the homepage table controls no longer render at ragged sizes.

## Metric
- `PortfolioTrustAuditsTable.test.tsx` passes with assertions that the chip group is a 3-column grid of `w-full whitespace-nowrap` buttons and every header button carries `w-full h-16` (56/69px and 46/64/79px mismatches gone on live build).
- `pnpm biome check && pnpm --filter web typecheck` pass; `cd apps/web && pnpm test --maxWorkers=4` passes.
- `/qa` at 1280x900 and 360x800 confirms no overflow; measured chips share one width/height and all seven header buttons share one height.

## Invariants
- Filtering, sorting, `aria-sort`, counts, accessible names, row navigation, and column alignment are unchanged.
- Columns keep content-driven widths; header labels still wrap instead of triggering horizontal scroll at 1280px.
- Controls remain DS `Button` primitives inside the existing `.voxel-trough` groups.

## Simplest Acceptable Version
Change only className strings: chip container becomes `grid grid-cols-3` (plus `w-full` on each chip), and header buttons become full-width fixed-height (`w-full h-16`) centered boxes.

## Non-goals
- No behavior, data, RPC, engine, or database changes.
- No redesign of other homepage buttons (1D/7D/30D, Replay, Playhead/Latest).

## Acceptance Criteria
- WHEN the category chips render, THE SYSTEM SHALL place All, LLMs, and System in three equal-width grid tracks with full-width non-wrapping buttons.
- WHEN the sortable header row renders, THE SYSTEM SHALL render all seven header buttons at one fixed height and full column-cell width.
- WHEN a header is clicked, THE SYSTEM SHALL sort and update `aria-sort` exactly as before.

## Permitted Paths
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.tsx`
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.test.tsx`
- `wiki/entities/leaderboard.md`
- `specs/filter-button-uniformity/SPEC.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/**`, `.github/workflows/**`

## Verification Commands
- `pnpm biome check && pnpm --filter web typecheck`
- `cd apps/web && npx vitest run src/features/leaderboard/components/PortfolioTrustAuditsTable.test.tsx`
