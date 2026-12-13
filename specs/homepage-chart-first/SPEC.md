# Homepage Opens on the Benchmark Chart

## Objective
On the homepage (`/`, which renders `LeaderboardPage`), the benchmark chart is
the first visible component: the All/LLMs/System filter and window tabs move
into the chart controls row directly above the chart, the three RANK podium
cards above the chart are deleted, and the SPY readout card above the chart
SVG is deleted.

## Simplest Acceptable Version
Relocate the existing cohort/window button row into the controls row that
already sits above `PortfolioComparisonChart`, delete `LeaderboardPodium`
plus its top-winners read (server fn, query, SSR seed), and delete the
date + benchmark readout block inside `PortfolioComparisonChart`.

## Non-goals
- No copy, styling, or layout redesign beyond the relocation.
- No change to standings rows, sort, paging, or the leaderboard queries.
- No change to chart series, crosshair, or legend behavior.
- No new dependencies, migrations, or API changes.

## Acceptance Criteria
- WHEN the homepage renders, THE SYSTEM SHALL show no "RANK 1/2/3" cards and
  the benchmark chart section SHALL precede the standings in document order.
- WHEN the homepage renders, THE SYSTEM SHALL place the All/LLMs/System cohort
  buttons and the 7D/30D/90D/ALL window buttons in the controls row directly
  above the chart, still switching category/window exactly as before.
- WHEN the chart renders with data, THE SYSTEM SHALL NOT render the readout
  block showing the latest date and the benchmark name/return above the SVG;
  the benchmark return remains visible in the legend chip and standings rows.
- WHEN the top-winners read is deleted, THE SYSTEM SHALL NOT fetch
  `fetchLeaderboardTopWinners` from the route loader or the page query.

## Permitted Paths
- `apps/web/src/features/leaderboard/pages/LeaderboardPage.tsx` (+ test)
- `apps/web/src/features/leaderboard/components/LeaderboardPodium.tsx` (delete, + test)
- `apps/web/src/features/leaderboard/api/fetch-top-winners.ts` (delete)
- `apps/web/src/features/leaderboard/lib/top-winners.ts` (delete, + test)
- `apps/web/src/features/portfolios/components/PortfolioComparisonChart.tsx` (+ test)
- `apps/web/src/routes/index.tsx`
- `specs/homepage-chart-first/SPEC.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/**`, `.github/workflows/*`

## Verification Commands
- `cd apps/web && pnpm exec vitest run src/features/leaderboard/pages/LeaderboardPage.test.tsx src/features/portfolios/components/PortfolioComparisonChart.test.tsx`
- `pnpm biome check <touched files>` and `pnpm --filter web typecheck`
