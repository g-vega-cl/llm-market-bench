---
name: portfolio-mark-to-market
description: Use when writing, reviewing, or auditing portfolio mark-to-market writers, intraday P&L, or homepage header 1D/7D/30D numbers.
---

# Portfolio Mark-to-Market Writers

Apply these rules when editing marks loops, quote persistence, intraday P&L audits, or the homepage micro-bar stats (`get_homepage_header_stats`).

## Invariants

1. **Equity formula**: `total_equity = cash_balance + sum(quantity * price)`, falling back to `average_cost_basis` when no quote exists. Other metric columns follow `calculate_reg_t_metrics` in `apps/engine/execution/reg_t_validation.py`.
2. **Cash-only buying power**: Keep `buying_power` and `excess_liquidity` equal to `max(0, cash_balance)`. Never copy `total_equity` into either field; `Portfolio.initialize` in `apps/engine/execution/portfolio.py` loads stored values directly.
3. **Active portfolios only**: Skip `is_archived_portfolio(owner_id)` owners and unapproved `sys-daily-spy*` rows (same filter as `_fetch_portfolio_owners` in `apps/engine/scripts/update_prices.py`) for both ticker sampling and row writes.
4. **Exchange calendar gate**: Gate on `MarketDataManager.is_market_open()` (`apps/engine/trading/market_calendar.py`), never a private weekday + 09:30–16:00 ET check that misses half days and holidays.
5. **`price_history` is daily EOD OHLCV only**: Never write intraday ticks into `price_history`; live quotes belong in `market_data_cache`. Technicals (`apps/engine/tools/technicals.py`), SPY returns (`apps/engine/autoresearch/metrics.py`), and trade-price audits treat `price_history` rows as daily bars.
6. **Shorts live in `trades`, never negative `portfolio_positions`**: `portfolio_positions` enforces `quantity >= 0`. Value open `SHORT` rows from `trades` via `cash + longs + sum(shares * (entry - price))` using `apply_open_shorts_to_metrics`. Never insert negative quantities (causes double counting and halves balanced books).
7. **Reuse `refresh_portfolio_marks`**: Do not build a second marks writer when a cadence change to `apps/engine/scripts/update_prices.py` suffices.

## Performance Snapshots & 1D Semantics

- `portfolio_performance` stores one rolling row per `(portfolio_id, date)`. `created_at` is the first insert, not the last refresh; `total_equity` reflects the latest marks cycle (15-min loop) or trade RPC write.
- **1D is close vs `open_equity`**: `1D = (total_equity - open_equity) / open_equity` against SPY `price_history.open -> close` on the same session. Never map UI `1D` to `get_leaderboard_page(p_time_window_days := 1)` (that anchors `NOW() - 1 day`, previous-close to now).
- **Nullable `open_equity`**: Written once per active book by `run_open_snapshot_loop` in `apps/engine/trading/runner.py` (09:30:30–09:33 ET, `UPDATE ... WHERE open_equity IS NULL`). When NULL, report unavailable or reconstruct from prior-session cash + pre-open positions * today's opens — never substitute rolling `total_equity` as the open (guarantees fake `0.00%`).
- **Pre-open rebuilds**: Union `portfolio_positions` and today's `trades` so tickers sold out today are not dropped. Pull short entry prices from open `SHORT` rows (`realized_pnl IS NULL`), never `max(price)`. Cross-check rebuilt opens against prior-close equity (expect within ~0.2%).
- **Homepage header stats (`get_homepage_header_stats`)**: Ranks `portfolio_trust_audits`-gated cohort (`live_days >= 60`, `total_trades >= 10`, `alpaca_match_pct >= 95`, `auditor_passed IS NOT FALSE`, not `COLLECTING DATA`/`DECAYING`). Check `cohort_size` and `as_of_date` before interpreting aggregates as AI vs SPY. Note that `portfolio_performance.total_equity` (15-min refresh) can trail `portfolios.total_equity` (5-min `apps/engine/execution/mtm_loop.py`) by up to ~0.1pp.
- **Live universe**: Use `portfolio_leaderboard` and exclude `ARCHIVED_PORTFOLIO_OWNER_IDS` (`packages/config/models.json`).

## Loop Mechanics & Verification

- `get_quotes(..., force_refresh=True)` can fall back up to 24h on provider errors; do not re-stamp stale fallbacks as fresh observations.
- Sleep in 1s ticks checking a shutdown flag for clean SIGTERM/SIGINT exit.
- Re-check time windows after acquiring `strategy_lock`; log `WindowLapsed` instead of stamping a mid-morning open.
- Unit-test with fake PostgREST tables asserting: cash-only `buying_power == excess_liquidity == max(0, cash)`, archived owners skipped, active-only ticker scope, and zero `price_history` writes.
- Use `apps/engine/cli/recap.py` (`daily-recap --json`) for deterministic open-vs-now portfolio returns and SPY checks.
- Detailed intraday reconstruction math: `references/intraday-pnl-reconstruction.md`.
