# Live-trader open-position dotted lines

## Objective
Make open positions obvious on the `/live-trader` chart with a dotted horizontal entry-price line and label visible even when the buy marker is scrolled out of view.

## Metric
`cd apps/web && pnpm vitest run src/features/home/components/SPYCandlestickChart.test.tsx src/features/home/components/LiveAgentConsole.test.tsx` passes with one dotted line + `OPEN <agent> $<price>` label per open position and no line when flat.

## Invariants
- No engine, DB, migration, RPC, or API changes; use existing `portfolio.position_shares` and `position_cost_basis`.
- Chart scroll/follow-latest, marker selection, marker labels, legend, and palette-only styling remain unchanged.
- Open lines render only for `position_shares > 0` with a positive finite cost basis; Jev line only on BTC.
- No new popovers, tooltips, native `<title>`, or HTML `title` attributes.

## Simplest Acceptable Version
Add an `openPositions` prop to `SPYCandlestickChart`, draw a dotted horizontal line at each entry price across the plot, include entry prices in the visible price domain, and show a compact dotted-swatch legend above the chart wired from the existing portfolio summaries.

## Non-goals
- Closed-position entry lines, drag/click interaction on open lines, P&L badges, or live-order changes.
- Changing marker colors/shapes or adding open-position fields to the ledger API.

## Acceptance Criteria
- WHEN `SPYCandlestickChart` receives `openPositions=[{agent:'auto-go', price:581.25}]`, THE SYSTEM SHALL render a dotted `.open-position-line--auto-go` at that price and a legend reading `OPEN auto-go` and `$581.25`.
- WHEN both BTC agents are open at different prices, THE SYSTEM SHALL render two dotted lines with distinct palette inks and labels `OPEN auto-go` and `OPEN Jev`.
- WHEN an open entry price is outside the visible candles' high/low, THE SYSTEM SHALL include it in the price scale so the line stays inside the plot.
- WHEN `LiveAgentConsole` has a flat portfolio, THE SYSTEM SHALL render no open-position line or legend.
- WHEN `LiveAgentConsole` receives open SPY/BTC portfolios, THE SYSTEM SHALL pass the matching auto-go/Jev positions to the chart.

## Permitted Paths
- `apps/web/src/features/home/components/SPYCandlestickChart.tsx`
- `apps/web/src/features/home/components/spy-candlestick-d3.ts`
- `apps/web/src/features/home/components/SPYCandlestickChart.test.tsx`
- `apps/web/src/features/home/components/LiveAgentConsole.tsx`
- `apps/web/src/features/home/components/LiveAgentConsole.test.tsx`
- `wiki/entities/live-agent-trader.md`
- `specs/live-trader-open-position-line/SPEC.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/autoresearch/evaluator.py`

## Verification Commands
- `cd apps/web && pnpm vitest run src/features/home/components/SPYCandlestickChart.test.tsx src/features/home/components/LiveAgentConsole.test.tsx`
- `cd apps/web && pnpm run typecheck`
- `./.agents/skills/verify/scripts/verify.sh --web`
- `python3 tests/test_no_native_tooltips.py` (if present; otherwise covered by verify)
