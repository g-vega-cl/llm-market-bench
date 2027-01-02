# Cohort Distribution Dot Plot vs. SPY

## Objective
Add a full-width, filter-synced 1D beeswarm dot plot inside `#trust-audits` on `/` showing every active audited portfolio's excess return vs. SPY (`0.0% = SPY`) with a fixed-height in-flow readout bar and table row highlight.

## Prior Art
- `wiki/concepts/homepage-live-arena.md` (`isArenaEligible`, `useChartFrameSize`, `render-audit.mjs`)
- `.agents/rules/design-spec.md` (§1.1 CSS-px SVG sizing, §5 print-ink tokens, §8 zero floating tooltips, §9 plain-text routine verdicts)

## Metric
- `cd apps/web && npx vitest run src/features/leaderboard/components/CohortDistributionPlot.test.tsx src/features/leaderboard/components/PortfolioTrustAuditsTable.test.tsx src/test/design-variant-budget.test.tsx src/test/contrast-audit.test.tsx` passes
- `pnpm biome check`, `pnpm --filter web typecheck`, `pnpm build:web`, and `node scripts/render-audit.mjs --serve apps/web --baseline scripts/render-audit.baseline.json` exit 0 (`0px` overflow across 320–1280px)

## Invariants
- Zero floating tooltips, HTML `title`, or SVG `<title>` tags
- Zero raw `<button>` tags (`design-variant-budget.test.tsx`), zero `border-l-2/4/8`, zero `dark:` or legacy tokens, zero `<Badge>` on routine verdicts
- Fixed-height `bg-stone` readout slot prevents CLS when switching dots or filters
- Arena chart, trade tape, and backend/API queries remain untouched

## Simplest Acceptable Version
A pure `layoutCohortDots()` beeswarm packer and `CohortDistributionPlot` component using `useChartFrameSize()` mounted in `PortfolioTrustAuditsTable.tsx` directly between the filter bar and table.

## Non-goals
- Retired/archived portfolio fetches or survivorship-bias query changes
- Window toggling inside `HomepageHeaderBar` (now a static 5-column metric table)
- Cross-linking dots to `ArenaChartPanel` playback selection

## Acceptance Criteria
- WHEN `filteredRows` is non-empty, THE SYSTEM SHALL render a linear X-axis spanning all plotted `excess_return_pct` values and `0.0%`, a vertical dashed `SPY 0.0%` line, collision-avoided beeswarm dots (`#166534` pine for `>= 0%`, `#B8371F` terracotta for `< 0%`; solid fill if `isArenaEligible`, hollow ring otherwise), and a header summary (`X of N beating SPY · Median +Y.YY%`).
- WHEN verdict gate or category (`All | LLMs | System`) filters change, THE SYSTEM SHALL update both the plotted dots and summary stats to match `filteredRows`, collapsing the plot when `0` rows match.
- WHEN the plot mounts or filters drop the selected dot, THE SYSTEM SHALL select the highest-excess portfolio in `filteredRows`, render its details and `/portfolios/$portfolioId` link in the fixed-height `bg-stone` readout bar, and highlight its matching row in the table (`bg-parchment`).
- WHEN a user clicks or presses Enter/Space on any dot, THE SYSTEM SHALL move the selection ring, update the readout bar, and highlight that portfolio's table row.

## Permitted Paths
- `specs/cohort-distribution-dotplot/SPEC.md`
- `apps/web/src/features/leaderboard/components/CohortDistributionPlot.tsx`
- `apps/web/src/features/leaderboard/components/CohortDistributionPlot.test.tsx`
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.tsx`
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.test.tsx`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/*`, `apps/web/src/routes/*`, `.github/workflows/*`

## Verification Commands
- `cd apps/web && npx vitest run src/features/leaderboard/components/CohortDistributionPlot.test.tsx src/features/leaderboard/components/PortfolioTrustAuditsTable.test.tsx src/test/design-variant-budget.test.tsx src/test/contrast-audit.test.tsx`
- `pnpm biome check apps/web/src/features/leaderboard/components/CohortDistributionPlot.tsx apps/web/src/features/leaderboard/components/CohortDistributionPlot.test.tsx apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.tsx apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.test.tsx`
- `pnpm --filter web typecheck && pnpm build:web`
- `node scripts/render-audit.mjs --serve apps/web --baseline scripts/render-audit.baseline.json`
