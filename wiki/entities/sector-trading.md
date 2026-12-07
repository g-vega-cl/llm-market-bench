---
tags: [execution, portfolio, system, sector]
category: entity
---

# Systematic Weekly Sector Trading

Live execution engine for 7 systematic sector strategy portfolios across weekly and multi-horizon cycles: 5 weekly strategies (long/short consensus, 20-day uncorrelated momentum, 7-day uncorrelated momentum, naive momentum benchmark, and mean reversion) plus 2 multi-horizon strategies (30-day and 90-day long/short consensus). Enters positions Monday at market open (9:35 AM ET) and exits at the Friday close minus 35 minutes (12:25 on a 13:00 half day).

## Architecture

- **Live Entry (`execute_system_sector_entry`, `execute_mechanical_sector_entry`)**: Settles first. `execution/sector_settlement.settle_before_new_cycle` reads each weekly portfolio for legs an earlier cycle left open (`open_entries_for` returns only sessions *strictly earlier* — today's legs belong to the run in progress and a partial rerun still completes them by leg id, while a later session's legs are the live cycle a backdated `--target-date` run must never touch), closes exactly those leg ids through the lane's own exit path at today's quote (`plan_exits(only_entry_ids=…)`; without the ids the exit would re-plan the whole book and also sell a half-written same-session lot), and returns the owners whose entry must not run: a leg still open afterwards, an owner whose legs are not all priced (a partial close would book cash-only equity over an open position), or an exit that closed its legs but raised before crediting the cash (the ledger reads flat, so only the status sees it). Blocking is per owner — one unpriced lane does not freeze the other four, and the run reports `partial` instead of `success` — and only the live Monday entry settles at all (`should_settle_before_entry`); `refusal_for_open_legs` is the second guard inside both entry functions, scoped to *any* session other than the run's own so a backdated entry cannot replace the live lot's row either. Without it the entry buys a ticker it already holds and the `portfolio_positions` upsert on `(portfolio_id, ticker)` replaces the older lot's row while cash is debited again, so the mark values one lot against two lots' cash. Then it fetches the latest single-cycle predictions (`max(prediction_date)`) and correlation data, resolves sector tickers, deducts purchase cost from `cash_balance`, inserts `BUY`/`SHORT` trades into `trades` with `alpaca_status = NO_MIRROR`, a row id of `uuid5(portfolio, session day, ticker, signal)` and `executed_at` set to the instant the cycle decided (never a fixed UTC session literal), and upserts active long holdings into `portfolio_positions`.
- **Live Exit (`execute_system_sector_exit`, `execute_mechanical_sector_exit`)**: Locates open entries, calculates realized PnL, credits proceeds and realized PnL back to `cash_balance`, inserts `SELL`/`COVER` trades under the same `NO_MIRROR` and deterministic-id rules, clears `portfolio_positions`, and records `portfolio_performance` snapshots. A ticker that already has an exit row for the session day is skipped, whether that row carries the new stamp or the legacy `20:00:00Z` literal.
- **Orchestration (`run_sector_trade`)**: Central dispatcher handling `entry`, `exit`, and `status` actions. Fetches market data via `MarketDataManager`, resolves sector tickers from predictions and correlation data, and delegates to the appropriate entry/exit functions.
- **Zero Backfilling**: Retroactive rebalancing during weekend evaluations in `evaluate_predictions.py` has been removed. All portfolios execute in real time on Mondays/Fridays and mirror to Alpaca without hindsight modifications.
- **Venue receipts**: Every sector leg across the systematic portfolios (`sys-sector-uncorr-20d`, `sys-sector-uncorr-7d`, `sys-sector-naive-momentum`, `sys-sector-mean-reversion`, and `sys-sector-ls-consensus`) is booked `NO_MIRROR`; `drain_unattested_trades` (30 s cadence in the recipe worker) sends one 1-share market receipt per leg, routed by side — buys to the primary paper account, sells to the secondary — and records it in `order_attestations`. The lane submits no limit orders, so a receipt cannot rest at a print the session has already left; the ledger price stays the open-print basis the arena grades. Because the row stamp is the decision instant, a rebalance now falls inside the trade feed's two-minute live window and posts to Telegram/Discord (the old fixed literals were silently dropped as stale); a ~20-row burst can exhaust the pacer's per-channel budget, so the tail may be dropped by `expire_trade_broadcasts` — the ledger and cash are unaffected.
- **Short Tracking**: Short positions are tracked via the `trades` table (DB constraint `quantity_not_negative` prevents negative `portfolio_positions`). Open shorts are loaded separately during daily price updates to compute unrealized PnL and total equity. The web frontend read path (`fetchPositions`) and system portfolio reporting tools synthesize these open shorts alongside long holdings, surfacing them in Current Positions with dedicated `[SHORT]` badges, trade timestamps, and inverse PnL calculations.

## Strategies Executed

1. `sys-sector-ls-consensus` — Weekly Sector Long/Short Consensus Strategy (trend-following, 7d horizon)
2. `sys-sector-ls-30d` — 30-Day Sector Long/Short Consensus Strategy (monthly cycle, 30d horizon)
3. `sys-sector-ls-90d` — 90-Day Sector Long/Short Consensus Strategy (quarterly cycle, 90d horizon)
4. `sys-sector-uncorr-20d` — 20-Day Uncorrelated Sector Momentum
5. `sys-sector-uncorr-7d` — 7-Day Uncorrelated Sector Momentum
6. `sys-sector-naive-momentum` — 20-Day Unconstrained Momentum Benchmark Control
7. `sys-sector-mean-reversion` — 7-Day Sector Mean Reversion

## Scheduling

- **Monday 9:35 AM ET**: Entry triggered by `sector-trade.yml` (GitHub Actions schedule) and Monday morning ingestion hook in `main.py run_ingest`. For 30d and 90d portfolios, if an existing cycle reached maturity, it automatically liquidates the matured leg (booking `SELL`/`COVER` rows the receipt sweep attests) before rolling into the next prediction cycle.
- **Friday close − 35 min**: Exit triggered by the Friday afternoon hook in `run_systematic_strategy_hooks` (the gate is `min(15:25 ET, session_close − 35 min)`, so a 13:00 half day exits at 12:25), by the `live-spy-trader` daemon's `run_systematic_hooks_loop` (which calls it every 300s during the market session), and `sector-trade.yml` schedule as a backup. Rows carry the instant the exit actually decided, not the 16:00 bell. Weekly portfolios close out, and horizon portfolios are checked for maturity. The former `update-prices.yml` GitHub Actions workflow was deleted; the daemon is the single owner of time-gated strategy hooks. **The gate is the close, not a clock hour**: a fixed 15:25 was unreachable inside the calendar-bounded hooks window on a half day, so the 2026-11-27 exit never ran and the cycle carried into the next Monday.
- **Daily close − 35 min Horizon Maturity Check**: On all trading days (Mon-Fri) inside the same calendar-derived gate, the daemon's `run_systematic_hooks_loop` calls `run_systematic_strategy_hooks`, which checks whether active 30d or 90d positions have reached their target maturity date. If matured, it executes `execute_horizon_sector_exits`, liquidates holdings, and books the exit rows the receipt sweep attests.
- **Manual trigger**: `python3 main.py sector-trade --action entry|exit|status --target-date YYYY-MM-DD --dry-run`

## Known limitations

- **A crash between an exit's ledger rows and its cash credit is not detected.** `execute_system_sector_exit` writes each `SELL`/`COVER` row and clears the position, then credits cash once after the loop. A process kill in that gap leaves a leg every open-leg query reads as closed: the settlement releases the owner and the next entry sizes against money that never arrived. The write ordering is deliberate (a visible double-book beats losing the proceeds), and the repair needs one transactional plpgsql function rather than another client-side ordering. Logged in [[entities/triage-inbox]].
- **A missing quote on the Friday exit still writes a cash-only mark.** When a held ticker has no price, the exit skips that leg, closes the rest, and writes `portfolios.total_equity = cash` plus a `portfolio_performance` row while returning `success`. The marks loop overwrites both within five minutes, so the exposure is a transient chart artifact rather than a persisted row — the all-or-nothing version (gather every price before writing anything) is not implemented.
- **A dry run cannot preview the settle-then-enter sequence.** `sector-trade --dry-run` writes nothing, so `refusal_for_open_legs` still sees the stranded legs and reports that lane as skipped after the settlement has previewed their close; the live run settles and then enters.
- **A refused backdated entry still reports overall `success`.** `--target-date <past>` skips settlement by design and the entry guard then refuses that lane with `status: skipped`; the run's overall status stays `success` (only settlement-blocked lanes make it `partial`).

## Related

- [[concepts/system-portfolios]] — Overview of all system portfolio strategies
- [[entities/sector-predictor-arena]] — Weekly sector ETF predictions and evaluation pipeline
- [[entities/pipeline]] — Full daily pipeline including Monday market data ingestion
- [[entities/engine]] — Python data engine
- [[entities/database]] — `trades`, `portfolio_positions`, `portfolio_performance` tables
- [[concepts/execution]] — Pre-market validation and trade settlement
