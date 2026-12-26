# Live Trader Jev Chart Markers

## Objective
Show both auto-go and Jev BTC fills on the `/live-trader` chart, visually distinct, each with a fill-price label and agent telemetry.

## Metric
Targeted vitest chart + trade fetch tests pass; `pnpm biome check` and `pnpm --filter web typecheck` pass.

## Invariants
- SPY chart remains auto-go only.
- Marker click/keyboard selection, scroll, and follow-latest behavior unchanged.
- No engine or database changes; palette-only styling.

## Simplest Acceptable Version
Fetch `live-btc-jev` trades alongside `live-btc-trader` for BTC, tag markers with `agent`, render Jev as diamonds with a legend, and draw a small mono fill-price label beside each marker with simple collision staggering.

## Non-goals
- Changing trade ledger pagination or engine trade logic.
- Adding Jev markers to SPY.
- Floating tooltips/popovers.

## Acceptance Criteria
- WHEN BTC trades include both owners, THE SYSTEM SHALL render auto-go triangles and Jev diamonds with agent classes and a legend.
- WHEN any marker renders, THE SYSTEM SHALL show its exact fill price in a small SVG text label.
- WHEN a marker is selected, THE SYSTEM SHALL display its agent in the trade detail slot.
- WHEN the BTC tape refreshes, THE SYSTEM SHALL merge live-btc-trader and live-btc-jev trades chronologically.

## Permitted Paths
- `apps/web/src/features/home/components/SPYCandlestickChart.tsx`
- `apps/web/src/features/home/components/SPYCandlestickChart.test.tsx`
- `apps/web/src/features/home/components/spy-candlestick-d3.ts`
- `apps/web/src/features/home/api/fetch-intraday-tape.ts`
- `apps/web/src/features/home/api/fetch-live-trader-bars.test.ts`
- `apps/web/src/routes/live-trader.tsx`
- `wiki/entities/live-agent-trader.md`
- `specs/live-trader-jev-markers/SPEC.md`

## Forbidden Red-Line Paths
- `db/migrations/*`
- `apps/engine/autoresearch/evaluator.py`

## Verification Commands
- `cd apps/web && npx vitest run src/features/home/components/SPYCandlestickChart.test.tsx src/features/home/components/spy-candlestick-d3.test.ts src/features/home/api/fetch-live-trader-bars.test.ts`
- `pnpm biome check apps/web/src/features/home apps/web/src/routes/live-trader.tsx`
- `cd apps/web && pnpm run typecheck`
