# Live Trader Scrollable Candle History

## Objective
Make `/live-trader?asset=spy|btc` candlesticks horizontally scrollable with real multi-session 1m history and trade markers matched to the visible bar range, so recent BUY/SELL trades stay visible across ET midnight and weekends.

## Metric
- `cd apps/web && pnpm test --maxWorkers=4` and `cd apps/engine && ./.venv/bin/python3 -m pytest trading/test_live_trader_bars.py trading/test_runner.py tests/test_migration_grants.py`
- Chart renders 60+ bars in a horizontal scroll container with pinned right price axis; live page shows BUY/SELL markers for SPY and BTC windows. The price and volume scales fit only the visible bar window (plus 2 bars of edge padding), so offscreen history moves no longer shrink current candles; scrolling rescales the axis and only paints the visible candle/marker slice.

## Invariants
- Agent LLM prompts, VWAP/RSI/EMA windows, and decision logic stay unchanged.
- No synthetic bars; only real Alpaca 1m bars.
- Trade marker click/telemetry slot, keyboard activation, and SPY|BTC switcher keep working.
- Existing `/api/tape/stream` SSE snapshot and `market_feeling.trades_summary.bars` fallback stay intact.

## Simplest Acceptable Version
Engine tape polls upsert 1m bars into a new `live_trader_bars` table with a 5-day SPY / 24h BTC startup backfill; web loads last 1200 SPY / 1440 BTC bars for the chart and queries trades by visible bar range; chart uses a fixed 9px candle step inside a native horizontal scroll with a pinned price axis and right-edge default scroll. Candles, volume, and trade markers are virtualized to the visible window (2-bar padding), and the d3 y-domain is derived from that slice so the axis rescales as the user pans instead of spanning all loaded history.

## Non-goals
- New chart library, other timeframes, or history older than the 5-day Windows / 24h crypto backfill.
- Rewriting agent decision windows or changing portfolio execution.

## Acceptance Criteria
- WHEN a user opens `/live-trader?asset=btc` or `?asset=spy`, THE SYSTEM SHALL render the latest candles pinned at the right edge and allow scrolling left through stored history.
- WHEN bars span ET midnight or several sessions, THE SYSTEM SHALL fetch trades overlapping the full visible bar range and render their markers on matching bars.
- WHEN new SSE bars arrive while the user is at the right edge, THE SYSTEM SHALL keep following the latest bar; when scrolled left, THE SYSTEM SHALL not yank the view.
- WHEN the history table is empty or unavailable, THE SYSTEM SHALL fall back to existing `trades_summary.bars` (≤120 bars).

## Permitted Paths
- `db/migrations/20261226030000_create_live_trader_bars.sql` (approved migration)
- `packages/database/database-types.ts`
- `apps/engine/trading/live_trader_bars.py`, `apps/engine/trading/runner.py`, `apps/engine/trading/test_live_trader_bars.py`
- `apps/web/src/features/home/api/fetch-intraday-tape.ts`, `fetch-intraday-tape.test.ts`, `fetch-live-trader-bars.test.ts`
- `apps/web/src/features/home/hooks/useLiveTapeStream.ts`, `useLiveTapeStream.test.ts`
- `apps/web/src/features/home/components/SPYCandlestickChart.tsx`, `SPYCandlestickChart.test.tsx`, `spy-candlestick-d3.ts`
- `apps/web/src/features/home/pages/HomePage.tsx`
- `apps/web/src/routes/live-trader.tsx`
- `wiki/entities/live-agent-trader.md`, `specs/live-trader-chart-scroll/SPEC.md`

## Forbidden Red-Line Paths
- `apps/engine/autoresearch/evaluator.py`, `.github/workflows/*`, hooks/finish-gate scripts.
- Any migration other than the approved `live_trader_bars` creation.

## Verification Commands
- `pnpm biome check apps/web/src/features/home apps/web/src/routes/live-trader.tsx`
- `pnpm --filter web typecheck`
- `cd apps/engine && ./.venv/bin/python3 -m pytest trading/test_live_trader_bars.py tests/test_migration_grants.py`
- `./.agents/skills/verify/scripts/verify.sh` (with `ALLOW_REDLINE_EDIT=1` for the approved migration)
