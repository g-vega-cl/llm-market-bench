# Trust-First Audited Strategies & Full-Width Cards

## Objective
Lead `/` with live audit and Alpaca paper-order receipts instead of a negative pass-rate banner, rank portfolios by trustworthiness by default, and give every portfolio card full width with uniform legend chips.

## Simplest acceptable version
Extend `get_leaderboard_page` to support `p_sort_by = 'trust'` (left-joining `portfolio_trust_audits`), default `/` and initial Top 3 chart plots to `trust`, replace the `0 of N pass` summary with an aggregate receipts strip linking to `/audits`, render `LeaderboardCards` in `grid-cols-1` with deduplicated aligned receipts, and use an equal-width grid in `LeaderboardPlotLegend`.

## Non-goals
- Altering statistical verdict math or thresholds in `apps/engine/audit/strategy_trust.py`.
- Adding floating tooltips, popovers, accordions, or viewport breakpoints.
- Modifying `/chat`, `/audits` backend, or autoresearch pipelines.

## Acceptance criteria
- WHEN `/` loads, THE SYSTEM SHALL replace the `0 of N pass the mirror bar` banner with live receipts (audited strategies, verified trades, aggregate Alpaca match %, `as_of_date`, `/audits` link).
- WHEN `/` opens or switches window/cohort, THE SYSTEM SHALL rank portfolios by `trust` descending (`PROMOTED` > `COLLECTING DATA` > `NO EDGE` > `DECAYING` > unaudited, then lower `p_seq`, higher `excess_return_pct`, higher `alpaca_match_pct`, more `live_days`, active before idle) and plot the top 3 trustworthy portfolios.
- WHEN `LeaderboardCards` renders, THE SYSTEM SHALL stack cards at `100%` container width (`grid-cols-1`) with uniform width, aligned `.voxel-trough` telemetry, and deduplicated footer metrics.
- WHEN `LeaderboardPlotLegend` renders, THE SYSTEM SHALL display series items in an equal-width CSS grid (`repeat(auto-fit, minmax(min(100%, 12rem), 1fr))`).

## Permitted paths
- `db/migrations/20261212003000_leaderboard_sort_trust.sql`, `db/tests/010_leaderboard_stub_schema.sql`, `db/tests/011_leaderboard_sort_test.sql`
- `scripts/test_leaderboard_rpc.sh`, `scripts/render-audit.mjs`
- `apps/web/src/routes/index.tsx`, `apps/web/src/features/leaderboard/**`
- `specs/trust-first-leaderboard/SPEC.md`

## Forbidden red-line paths
- `apps/engine/**`, `packages/ui-design-system/**`, `.github/workflows/**`

## Verification commands
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `cd apps/web && pnpm test --maxWorkers=4 --coverage`
