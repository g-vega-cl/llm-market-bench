# Arena Editorial Polish & Below-Chart Banner

## Objective
Move `ArenaSignificanceBanner` below the Arena chart, replace the wrapping legend grid with a fixed-height horizontal ticker strip, add collision-avoided right-edge print-ink `%` endpoint pills, strip plot/header formula clutter, and tighten `ArenaReceiptsTape` with a side filter.

## Metric
Targeted Vitest (`ArenaChartPanel.test.tsx`, `ArenaReceiptsTape.test.tsx`, `LeaderboardPage.test.tsx`, `contrast-audit.test.tsx`, `design-variant-budget.test.tsx`), `pnpm biome check`, `pnpm --filter web typecheck`, `pnpm build:web`, and `node scripts/render-audit.mjs --serve apps/web` all pass with zero overflow and `CLS`-safe single-line ticker strip height.

## Invariants
- Keep active excess-vs-SPY metric, `SPY ACTUAL` sub-strip, Play/Pause/Scrub replay, and `HomepageHeaderBar` `1D|7D|30D` unchanged.
- Keep desktop side-by-side chart + receipts tape and `PortfolioTrustAuditsTable` below on `/`.
- Keep sticky topbar (no mobile bottom nav bar).
- Preserve reasoning excerpts, Alpaca status badges, and BaseScan proof links on `ArenaReceiptsTape`.
- Follow `.agents/rules/design-spec.md`: light newsprint palette, print-ink series, `#fdfcf9` pill text (never `text-white`), zero floating tooltips/popovers/accordions, zero raw `<button>`, and `minLabelPx >= 10`.
- Cite prior art: `wiki/concepts/homepage-live-arena.md`, `specs/editorial-design-system/SPEC.md`.

## Simplest Acceptable Version
Update `ArenaChartPanel.tsx`, `ArenaChartSvg.tsx`, and `ArenaReceiptsTape.tsx` in place inside an isolated worktree; record the deliberate endpoint-pill right gutter in `scripts/render-audit.baseline.json`.

## Non-goals
- No `1D | 1W | 1M | ALL` or `$ | %` toggle on the chart.
- No underline tab bar replacing the desktop side-by-side layout.
- No `Positions` / `Open orders` tabs or backend/DB/API changes.
- No external logo SVGs or mobile bottom nav bar.

## Acceptance Criteria
- WHEN `/` renders, THE SYSTEM SHALL place `ArenaSignificanceBanner` after the chart frame, ticker strip, and playback bar.
- WHEN `ArenaChartPanel` renders active curves, THE SYSTEM SHALL display a single-line horizontally scrollable ticker strip (`overflow-x-auto flex-nowrap`) so replay swaps never wrap rows or shift chart height.
- WHEN curves plot inside `ArenaPlotCanvas`, THE SYSTEM SHALL render collision-avoided print-ink `%` endpoint pills in a reserved right gutter without overlapping pill rects or removing the dashed `0.0%` baseline line.
- WHEN `ArenaChartPanel` renders, THE SYSTEM SHALL omit the header `Active excess d_t = r_p - r_SPY (0.0% = SPY)` formula and the in-plot `SPY = 0.0% BENCHMARK` box.
- WHEN the user picks `All`, `Buy`, or `Sell` in `ArenaReceiptsTape`, THE SYSTEM SHALL filter visible receipts client-side by `signal` alongside any active model filter.
- WHEN `ArenaReceiptsTape` renders cards, THE SYSTEM SHALL tighten vertical padding while keeping reasoning excerpt, Alpaca badge, and BaseScan link.

## Permitted Paths
- `apps/web/src/features/leaderboard/components/ArenaChartPanel.tsx`
- `apps/web/src/features/leaderboard/components/ArenaChartSvg.tsx`
- `apps/web/src/features/leaderboard/components/ArenaReceiptsTape.tsx`
- `apps/web/src/features/leaderboard/components/ArenaChartPanel.test.tsx`
- `apps/web/src/features/leaderboard/components/ArenaReceiptsTape.test.tsx`
- `scripts/render-audit.baseline.json`
- `specs/arena-editorial-polish/SPEC.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/*`, `apps/web/src/routes/*`, `packages/ui-design-system/*`, `.agents/*`, `.github/workflows/*`

## Verification Commands
- `pnpm biome check apps/web/src/features/leaderboard/components/ArenaChartPanel.tsx apps/web/src/features/leaderboard/components/ArenaChartSvg.tsx apps/web/src/features/leaderboard/components/ArenaReceiptsTape.tsx apps/web/src/features/leaderboard/components/ArenaChartPanel.test.tsx apps/web/src/features/leaderboard/components/ArenaReceiptsTape.test.tsx`
- `pnpm --filter web typecheck`
- `cd apps/web && npx vitest run src/features/leaderboard/components/ArenaChartPanel.test.tsx src/features/leaderboard/components/ArenaReceiptsTape.test.tsx src/features/leaderboard/pages/LeaderboardPage.test.tsx src/test/contrast-audit.test.tsx src/test/design-variant-budget.test.tsx`
- `pnpm build:web`
- `node scripts/render-audit.mjs --serve apps/web`
