# Live Trader Shorting (SPY + BTC + Jev)

## Objective
Allow `live-spy-trader`, `live-btc-trader`, and `live-btc-jev` to open and cover up to 25% short positions with auto-flatten flips, accurate fractional MTM, autoresearch support, and `/live-trader` UI badges/markers.

## Metric
- `cd apps/engine && ./.venv/bin/python3 -m pytest trading/test_intraday_portfolio.py trading/test_live_intraday_agent.py trading/test_live_btc_agent.py trading/test_live_prompt_store.py execution/test_mtm_loop.py autoresearch/test_live_trader_autoresearch.py tests/test_migration_grants.py -q` passes.
- `pnpm biome check && pnpm --filter web typecheck` and `cd apps/web && npx vitest run src/features/home/` pass.

## Invariants
- `portfolio_positions` stays long-only (`quantity >= 0`); open shorts live in `trades` (`signal='SHORT'`, `realized_pnl IS NULL`) closed by `COVER` (`wiki/entities/live-agent-trader.md`, `portfolio-mark-to-market`).
- `SPY` shorts mirror to Alpaca secondary (`venue_side.py`); `BTC/USD` shorts record `alpaca_status='NO_MIRROR'` without calling Alpaca.
- No simultaneous long and short leg for the same ticker in one portfolio (`SHORT` auto-flattens any open long first; `BUY` auto-covers any open short first).
- Fractional `NUMERIC(18,8)` quantities are preserved across short RPCs, `system_shorts.py`, and `mtm_loop.py`.

## Simplest Acceptable Version
Widen `open_system_short` / `close_system_short` to `NUMERIC(18,8)` + `p_reasoning_trace`, wire 5-action (`BUY`/`SELL`/`SHORT`/`COVER`/`HOLD`) sizing and auto-flip execution into `intraday_portfolio.py`, update prompts/Jev/autoresearch, and render `SHORT`/`COVER` states in `/live-trader`.

## Non-goals
- New crypto perp broker integrations or leverage above 25% per side.
- Changes to `sys-daily-spy-*` (already supports `SHORT`/`COVER`).

## Acceptance Criteria
- WHEN a live trader emits `SHORT` while flat, THE SYSTEM SHALL open a short up to 25% equity at `price - $0.03`, mirror SPY to Alpaca secondary, and mark BTC `NO_MIRROR`.
- WHEN a live trader emits `SHORT` while long, THE SYSTEM SHALL liquidate 100% of the long (`SELL`) and open a 25% short in the same turn (and symmetrically `BUY` while short auto-covers before buying).
- WHEN a live trader emits `COVER` while short, THE SYSTEM SHALL close 100% of open short lots at `price + $0.03` and settle realized P&L into cash.
- WHEN MTM runs on fractional BTC longs or shorts, THE SYSTEM SHALL compute `cash + long_mv + sum((entry - price) * float_qty)` without integer truncation.
- WHEN `/live-trader` renders `SHORT`/`COVER` trades or an open short position, THE SYSTEM SHALL show short badges, chart markers, signed short position strip, and only show realized P&L on `SELL`/`COVER` exits.

## Permitted Paths
- `specs/live-trader-shorting/SPEC.md`
- `db/migrations/20261227160000_fractional_short_ops.sql`
- `apps/engine/execution/system_shorts.py`, `apps/engine/execution/mtm_loop.py`, `apps/engine/execution/test_mtm_loop.py`, `apps/engine/tests/test_system_shorts_and_strategies.py`
- `apps/engine/trading/intraday_portfolio.py`, `apps/engine/trading/intraday_portfolio_legs.py`, `apps/engine/trading/live_intraday_agent.py`, `apps/engine/trading/live_btc_agent.py`, `apps/engine/trading/live_prompt_store.py`, `apps/engine/trading/test_*.py`
- `apps/engine/autoresearch/live_trader_autoresearch.py`, `apps/engine/autoresearch/live_trader_context.py`, `apps/engine/autoresearch/live_trader_metrics.py`, `apps/engine/autoresearch/test_live_trader_*.py`
- `apps/web/src/features/home/api/fetch-intraday-tape.ts`, `apps/web/src/features/home/api/fetch-live-trader-ledger.ts`, `apps/web/src/features/home/components/LiveAgentConsole.tsx`, `apps/web/src/features/home/components/ConsolePortfolioStrip.tsx`, `apps/web/src/features/home/components/SPYCandlestickChart.tsx`, `apps/web/src/features/home/components/spy-candlestick-d3.ts`, `apps/web/src/features/home/components/LiveTraderLedger.tsx`, and colocated `*.test.ts(x)`

## Forbidden Red-Line Paths
- Existing `db/migrations/*.sql`, `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, `.github/workflows/*`

## Verification Commands
- `./.agents/skills/verify/scripts/verify.sh`
