---
name: portfolio-mark-to-market
description: Audit or write portfolio mark-to-market, intraday P&L, and 1D/7D/30D metrics. Invoke with /portfolio-mark-to-market.
disable-model-invocation: true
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

## Midday Snapshots for Copy and Cards

- Build the book snapshot from `daily-recap --json` rows (they apply the archived-owner filter). For a refresh, compute `(portfolio_performance.total_equity - open_equity) / open_equity` per active book and keep the 15-min `portfolio_performance.total_equity` rather than 5-min `portfolios.total_equity` so the numbers match the site's 1D basis.
- Override the recap's SPY mark mid-session only: use live `market_data_cache.price` against today's `price_history.open`. `daily-recap`'s `spy.current` and `open_to_current_pct` read the today `price_history` row, whose `close` can trail the live cache during the session. After the close, use the settled `price_history` close; a post-close cache tick can be an outlier.
- Re-read immediately before presenting and stamp the ET time from `market_data_cache.fetched_at` in both copy and card. Live marks move tenths of a point per minute, so an un-stamped midday quote is stale by the time it posts.
- Make breadth sum: up + down + flat equals the active count. Include flat books (`8 up, 20 down, 4 flat` of 32) and check the arithmetic before showing copy or card.
- Run from `apps/engine`: `env -u PYTHONPATH ./.venv/bin/python3 main.py daily-recap --json`. `main.py` loads `.env` through `core.config`, so do not source `.env` in the command; the Secret Protection Gate blocks `. ../../.env`. `python -m cli` fails because the package has no `__main__`; an inherited `PYTHONPATH` can load another Python's pydantic into the engine venv and break imports.
- Ad-hoc 1200x675 cards: reuse `marketing.cards.render_card_png` with a `RenderedPost`; caps and QA steps are in the `xurl` skill's post-copy-rules reference.

## After-Close Audit for Recap Copy

- Freshness: `portfolio_performance` has no `updated_at`. Check `portfolios.last_updated_at` for the active rows; at the close all active books should carry the final 5-min MTM stamp. A second `daily-recap --json` run minutes later returning identical numbers confirms the mark is frozen.
- Reconcile every active book before quoting: `cash_balance + sum(qty * market_data_cache price) + sum(open SHORT qty * (entry - price)) == total_equity`. Omit the open `SHORT` rows from `trades` (`signal='SHORT'`, `realized_pnl IS NULL`) and sector long/short books look overvalued. Confirm each flat book has `cash_balance == total_equity`, no positions, and no trades today before counting it in breadth.
- SPY after the close: use today's `price_history` `open -> close`; its `fetched_at` is date-stamped midnight, so filter on the date prefix. A post-close `market_data_cache` tick can be an outlier, so cross-check it against `price_history.close` and an external close before overriding.
- Report the basis: book returns are `open_equity -> mark`. Compare them with SPY open-to-close, not Friday close to today close, and put "from the open" beside both figures in copy.

## Loop Mechanics & Verification

- `get_quotes(..., force_refresh=True)` can fall back up to 24h on provider errors; do not re-stamp stale fallbacks as fresh observations.
- Sleep in 1s ticks checking a shutdown flag for clean SIGTERM/SIGINT exit.
- Re-check time windows after acquiring `strategy_lock`; log `WindowLapsed` instead of stamping a mid-morning open.
- Unit-test with fake PostgREST tables asserting: cash-only `buying_power == excess_liquidity == max(0, cash)`, archived owners skipped, active-only ticker scope, and zero `price_history` writes.
- Use `apps/engine/cli/recap.py` (`daily-recap --json`) for deterministic open-vs-now portfolio returns and SPY checks.
- Detailed intraday reconstruction math: `references/intraday-pnl-reconstruction.md`.
