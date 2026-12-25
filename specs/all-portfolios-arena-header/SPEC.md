# All-Portfolios Homepage Header & Profit-First Chart

## Objective
Remove the visible hero title, left-align "Inspect books ›", count all active portfolios in the homepage header stats, and plot all active portfolios ranked by excess return vs SPY (top 5 colored + pilled, rest muted + interactive) in the 180D chart.

## Metric
- SQL migration `20261225003000_homepage_header_stats_all_portfolios.sql` removes the trust-audit gate from `get_homepage_header_stats()` cohort while keeping the `portfolio_performance` anchor check.
- `vitest run` on all touched tests passes; `pnpm biome check`, `pnpm --filter web typecheck`, `pnpm build:web`, and `render-audit.mjs` (0px overflow across 320–1280px) pass.

## Invariants
- `PortfolioTrustAuditsTable`, `ArenaSignificanceBanner`, and `CohortDistributionPlot` keep their existing trust verdicts and `isArenaEligible` flags.
- Archived portfolios stay excluded across SQL and TS loaders (fail-closed owner lookup).
- Books without a real `portfolio_performance` mark at or before the anchor date stay excluded from 7D/30D header windows (never the `10000.00` fallback).
- 0px horizontal overflow across `320–1280px`.

## Simplest Acceptable Version
Hide the visible `<h1>` with `sr-only`, drop `ml-auto` on "Inspect books ›", replace `get_homepage_header_stats()` cohort CTE with `SELECT m.portfolio_id FROM metrics_30 m`, build the Arena series from `comparison.portfolios` ranked by excess return desc, color/pill top 5 + selected, and draw rank 6+ as muted interactive lines.

## Non-goals
- Redesigning the receipts tape or beeswarm dot plot.
- Changing trust-audit verdicts, `isArenaEligible`, or promotion thresholds.

## Acceptance Criteria
- WHEN `/` renders, THE SYSTEM SHALL show no visible "Can AI outperform the market?" heading and SHALL left-align "Inspect books ›" next to the header stats.
- WHEN `get_homepage_header_stats()` runs, THE SYSTEM SHALL aggregate all active portfolios in `get_llm_leaderboard_metrics(30)` that have a real anchor mark in each window (no trust-audit filter).
- WHEN `fetchArenaPayload()` runs, THE SYSTEM SHALL include all non-archived portfolios from `comparison` ranked by excess return vs SPY desc (no trust gate, no top-5 slice).
- WHEN `ArenaChartPanel` renders, THE SYSTEM SHALL plot all active curves (top 5 colored + endpoint pills, rank 6+ muted background lines highlighted on hover/select) and list all books in the scrollable legend.

## Permitted Paths
- `specs/all-portfolios-arena-header/SPEC.md`
- `db/migrations/20261225003000_homepage_header_stats_all_portfolios.sql`
- `db/tests/015_homepage_header_stats_test.sql`
- `apps/web/src/features/leaderboard/components/HomepageHeaderBar.tsx`
- `apps/web/src/features/leaderboard/components/HomepageHeaderBar.test.tsx`
- `apps/web/src/features/leaderboard/api/fetch-arena-data.ts`
- `apps/web/src/features/leaderboard/api/fetch-arena-data.test.ts`
- `apps/web/src/features/leaderboard/api/fetch-arena-data.archived.test.ts`
- `apps/web/src/features/leaderboard/lib/arena-timeline.ts`
- `apps/web/src/features/leaderboard/lib/arena-timeline.test.ts`
- `apps/web/src/features/leaderboard/components/ArenaChartSvg.tsx`
- `apps/web/src/features/leaderboard/components/ArenaChartPanel.tsx`
- `apps/web/src/features/leaderboard/components/ArenaChartPanel.test.tsx`
- `apps/web/src/features/leaderboard/pages/LeaderboardPage.test.tsx`

## Forbidden Red-Line Paths
- `apps/engine/autoresearch/evaluator.py`
- `apps/engine/local_autoresearch/single_prompt_ratchet.py`
- `.github/workflows/*`

## Verification Commands
- `cd .worktrees/all-portfolios-arena-header && pnpm biome check apps/web/src/features/leaderboard/`
- `cd .worktrees/all-portfolios-arena-header && pnpm --filter web typecheck && pnpm build:web`
- `cd .worktrees/all-portfolios-arena-header/apps/web && npx vitest run src/features/leaderboard/`
