---
tags: [short-positions, portfolios, web, engine, pnl]
category: concept
---

# Short Position Display

System portfolios (notably the long/short sector strategies) hold both long and short legs, and strategy recipes hold shorts as **negative shares** in `paper_positions` (the recipe engine is Long/Short: a `SELL` on a flat ticker opens the short, `COVER` closes it). Because the `portfolio_positions` table enforces a `quantity_not_negative` check constraint, short legs cannot be stored as negative quantities there. Instead, open shorts live in the `trades` table as rows with `signal = 'SHORT'` and `realized_pnl IS NULL`. Both the LLM reporting tools and the web frontend synthesize these two sources on read to present a unified Current Positions view.

## Storage Model

- **Long legs** → `portfolio_positions` (mirrored to Alpaca).
- **Short legs** → `trades` rows with `signal = 'SHORT'` and `realized_pnl IS NULL`.
- **Current prices for shorts** → `market_data_cache`.

## Trade Lifecycle Invariants

To prevent closed historical short trades from resurrecting as open "ghost" positions:
1. **Write Invariant (Symmetrical Closure)**: Whenever a short position is liquidated (via a `COVER` trade in `daily_session_orders.py`, `daily_trading.py`, or `sector_trading.py`), the original entry `SHORT` trade row MUST be updated with `realized_pnl` and `realized_pnl_pct` matching the exit trade.
2. **Read Invariant (FIFO Lot Matching)**: Read paths do not rely solely on `realized_pnl IS NULL`. They query both `SHORT` and `COVER` trades and chronologically match exits against entry lots (FIFO). Any `SHORT` trade that has a matching `COVER` trade in the same session/cycle is immediately excluded from open positions.
3. **Auditor Health & Reconciliation**: `portfolio_auditor.py` continuously audits `trades` for `UNCLOSED_SHORT_DAILY_SPY` anomalies (where a `SHORT` trade has `realized_pnl IS NULL` despite a matching `COVER` trade) and **reports** them during post-market GitHub Actions runs (`main.py audit-portfolios`). It never mutates the rows it flags: the auditor is read-only by construction.

## Engine Read Path

`execute_get_system_portfolios_tool` (`apps/engine/analytics/system_portfolios_report.py`) queries `SHORT` and `COVER` trades, resolves open lots chronologically, joins `market_data_cache` for the latest price, and computes inverted mark-to-market PnL:

- `unrealized_pnl_usd = (avg_cost - current_price) * quantity`
- `unrealized_pnl_pct = (avg_cost - current_price) / avg_cost * 100`

Each short line is tagged `[SHORT]` and labeled "Short Entry" instead of "Avg Cost". Long positions are tagged with `side = "LONG"`.

## Web Read Path

`fetchPositions` (`apps/web/src/features/portfolios/api/fetch-portfolios.ts`) fetches `position_pnl` (longs) and trades (`SHORT` + `COVER`), resolves open short lots chronologically (FIFO), resolves current prices from `market_data_cache`, and merges them into a single `PositionWithReasoning[]` with a `side` field of `LONG` or `SHORT`. Shorts fall back to a default reasoning string ("Systematic short sector allocation.") when no matching decision exists. The combined list is sorted by ticker.

## UI

`PositionsTable` renders a `SHORT` badge for short legs and a `LONG` badge for long legs whenever the portfolio holds any shorts. Invested cash and allocation percentages use gross notional exposure (`Math.abs(quantity * average_cost_basis)`), so shorts contribute positively to the totals. The expanded row shows "Sold Short:" with the trade timestamp for shorts, versus "Bought:" for longs.

## Related

- [[concepts/system-portfolios]]
- [[entities/sector-trading]]
- [[entities/web-app]]
- [[entities/portfolio-auditor]]

