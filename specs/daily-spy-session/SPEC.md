# SPEC — daily-spy-session

## Objective

`sys-daily-spy-*` must **enter once at 09:31 ET and exit once at 15:57 ET**, at the price the
market is actually trading at that instant, executed by the daemon so that a skipped GitHub
ingestion run can never leave a leg open overnight.

Three production faults were reproduced on 2026-12-04 against
`c071b541-114e-4f2d-8313-2cfe2f413dbc` (`sys-daily-spy-deepseek-flash`):

- **The stamped price is not a price any session printed.** Today's BUY was stamped **733.10** at
  09:27 ET from a pre-market quote, then "reconciled" at 09:52 to **733.71** by a second read of the
  same resolver. Neither is a 09:30 print: the engine's own RTH resolver
  (`fetch_regular_trading_hours_ohlc`, FMP hourly bars) returns **733.71** for today and the Alpaca
  IEX tape opened at **734.21**, so the ledger shows a pre-market number and the "reconciliation"
  merely promoted a vendor's bar open to the position's cost basis.
  `get_daily_session_open_price()` prefers `daily_predictions.open_price` (written pre-market, often
  NULL or stale) and falls back to a quote's pre-market `open_price`, so both the entry and its
  "reconciliation" read a number the session never traded at 09:30.
- **Alpaca never held the trade.** The mirror submits one share per leg with
  `TimeInForce.OPG`. Four SPY OPG buys were submitted 14:27:16–18Z and **all expired** at
  14:31–14:32Z; `GET /v2/positions` shows no SPY while the ledger holds 14 shares. The failure is
  swallowed by `logger.warning` in `_execute_single_moo_portfolio_entry`, and nothing retries.
- **Yesterday's leg is still open.** The 12-03 SHORT (14 @ 733.53) has `realized_pnl IS NULL` and no
  COVER. The 15:30 ET ingestion run logged one line — `Market is currently closed (Time: 15:31 ET)`
  — and returned. `market_calendar._session_close_time` tests
  `day.month in (7, 12) and day.day in (3, 24)`, which marks **Dec 3** and **Jul 24** as 13:00 half
  days (the intent was Jul 3 / Dec 24). The daemon's `run_systematic_strategy_hooks` has no
  daily-SPY block at all, so that GitHub run was the only close path.

## Locked decisions

1. **One entry, one exit.** 09:31 open, 15:57 close, held flat in between. The profit-target limit
   order and the 09:35 open reconciliation are deleted, not disabled.
2. **The stamped price is the price we acted on.** Entry and exit price = the live SPY quote at the
   execution instant. No synthetic slippage is added to the displayed price; the old 5 bps existed
   to model friction on a decision-time quote that we now replace with the quote itself.
3. **The daemon owns the lane.** A dedicated 30 s loop in `trading/runner.py` executes it, so the
   window cannot be missed by a skipped `ingest.yml` run. GitHub ingestion stops trading SPY.
4. **`sys-daily-spy-close-*` keeps its later exit** (session close − 10 min ≈ 15:50) but shares the
   09:31 entry. Both families are closed by the same exit lane.
5. **Half days exit before the bell**, at close − 3 min (12:57 on a 13:00 day); the exit never runs
   after `session.close`.
6. **No schema change.** `trades`, `portfolio_positions`, `portfolios`, `portfolio_performance`
   hold everything needed.
7. **Idempotency is one entry row per (portfolio, session date).** The exit is idempotent on the
   absence of a SELL/COVER at or after that session's exit stamp.
8. **12-03 settlement (approved):** cover the stranded SHORT at that session's close **739.14**
   (the engine's own RTH basis — `fetch_regular_trading_hours_ohlc` and the value already recorded in
   `daily_predictions.close_price`), stamp `2026-12-03` 15:57 ET, and rewrite the 12-03 cash and
   `portfolio_performance` row to match. No other session's history is touched, and nothing is
   backfilled for a session that never traded. (The IEX daily bar closed at 739.03; the repair uses
   the engine basis so PnL and the evaluation agree.)
9. **Today's already-open long is out of scope for re-pricing** (09:31 has passed); the new exit
   closes it at 15:57 once deployed.

## Slices

### A. Calendar half-day predicate — `apps/engine/trading/market_calendar.py`

Replace the tuple test with exact dates: day-after-Thanksgiving, **July 3**, **December 24**.
`session_for(2026-12-03)` and `session_for(2026-07-24)` must return 09:30–16:00;
`session_for(2026-12-24)` and day-after-Thanksgiving must return 09:30–13:00.

### B. Session-minute helper — `apps/engine/trading/market_calendar.py`

`session_offset_utc(target_date, *, after_open=0, before_close=0) -> str` — exactly one of the two
offsets is non-zero; returns a UTC ISO stamp derived from `session_for(day)` with the offline ET
edges as fallback (same contract as `session_edge_utc`, which stays unchanged). Entry stamp =
`after_open=1`; exit stamp = `before_close=3` (or `10`). A 09:31 stamp under EST is `14:31Z`, under
EDT `13:31Z` — the test asserts both.

### C. New slice — `apps/engine/execution/daily_session_orders.py`

- `ENTRY_OFFSET_MINUTES = 1`, `ENTRY_WINDOW_MINUTES = 5`,
  `EXIT_MINUTES_BEFORE_CLOSE = {"sys-daily-spy-close-": 10, "sys-daily-spy-": 3}`.
- `session_trade_window(session, owner_id, phase) -> tuple[datetime, datetime]` — pure; entry
  `[open+1m, open+6m)`, exit `[exit_at, close]`.
- `execute_daily_session_entry(now_et, dry_run=False)` — for every allowed `sys-daily-spy*` owner
  with a today prediction: skip when a trade row already exists for the session; read one live
  quote (`MarketDataManager.get_quote("SPY", force_refresh=True)`); `shares = int(cash // price)`;
  `UP` → BUY row + `portfolio_positions` upsert + cash debit + `broker.submit_market_order(...)`
  (DAY, one-share receipt writes its own `alpaca_status`); `DOWN` → virtual SHORT, no broker leg;
  `HOLD`/no prediction → skip with a reason.
- `execute_daily_session_exit(now_et, dry_run=False)` — for every allowed owner: cancel open orders,
  then close a long (SELL) or an open virtual short (COVER) at the live quote, writing realized PnL,
  cash, `portfolios`, and the `portfolio_performance` upsert. Ledger first, broker second; a broker
  failure marks `alpaca_status` and never rolls back the ledger.

### D. Daemon lane — `apps/engine/trading/runner.py`

`run_daily_spy_session_loop(interval_seconds=30)` started alongside the existing tasks. It calls the
entry inside `[open+0m, open+6m)` and the exit inside
`[close − exit_minutes − 1m, close + 1m)`, both derived from `get_market_calendar().session_for(...)`
(the Alpaca-backed calendar). 30 s ticks put each order within ~30 s of 09:31 / 15:57.

### E. Retire the old path

Delete: `execute_daily_moo_entries`, `_execute_single_moo_portfolio_entry`,
`place_daily_target_limit_orders`, `execute_daily_close_exits`, `get_daily_session_open_price`,
`reconcile_daily_open_trades`, and `execution/daily_reconciliation.py`. Repoint the CLI:
`daily-trade --action entry|exit` → the new functions (window enforced, so a manual run outside the
window refuses); drop the `target-orders` choice and handler branch. Remove the SPY target-limit and
SPY close-exit blocks from `pipeline/runner._run_scheduled_trading_hooks`, and the SPY entry line
from `.github/workflows/daily-predictor.yml` (TLT line stays).

### F. Tests (write first, hermetic, no sleeps)

`execution/test_daily_session_orders.py`
1. no entry at 09:30; one entry at 09:31 stamped `14:31Z` (EST) / `13:31Z` (EDT)
2. entry price equals the quote and `shares == int(cash // quote)`
3. second tick inside the window inserts nothing
4. `DOWN` writes a virtual SHORT and submits no broker order
5. no entry at 09:36 or before 09:31
6. exit fires at 15:57, not 15:56; stamped from the calendar
7. half day: exit fires at 12:57 and never at 15:57
8. exit is idempotent; a second tick adds no SELL/COVER
9. broker failure records `alpaca_status` and leaves the ledger closed
10. `sys-daily-spy-close-*` exits at close − 10 min, not 15:57

`trading/test_market_calendar.py` — Dec 3 / Jul 24 = 16:00; Dec 24 / day-after-Thanksgiving = 13:00;
`session_offset_utc` under EST and EDT.

### G. Wiki + repair

Rewrite `concepts/system-portfolios.md` §4/§4b, delete `concepts/session-open-reconciliation.md`
with its index line and inbound links, update `concepts/daily-spy-live-trading.md`,
`concepts/trade-price-audit.md`, `concepts/state-machines.md` where they assert the old stamps, then
`wiki_lint.py`, `qmd update && qmd embed`. Repair is committed, not scratch: `specs/daily-spy-session/repair_settle_stranded_shorts.py`
(one lane at a time, aborts if a settlement exceeds 20% of equity — that guard exists
because a date-keyed scan once matched TLT shorts and would have covered them at the SPY
close). Post-condition: zero open daily-lane legs, shorts paired 1:1 with covers per
portfolio, `cash_balance == total_equity` on a flat book.
`specs/daily-spy-session/verify_close.py` is the acceptance check for a session: every
portfolio that entered must carry an exit on its family's minute and be flat after it.
Both it and `apps/engine/scripts/picks_close_check.py` derive their exit slots from the
exchange calendar, so a 13:00 half day expects close-10/close-3 stamps (12:50/12:57 ET).

## Failure containment (added after cold review, round 2)

- **Leg ids are deterministic.** Every row a session writes carries
  `uuid5(portfolio, date, leg)` — `BUY`/`SHORT`, `SELL`/`COVER`, and the settlement's
  `SETTLE-SELL`/`SETTLE-COVER`. Idempotency is by identity, so a morning settlement and an
  afternoon exit on the same date can never be mistaken for each other, and a concurrent
  writer (a manual `daily-trade` dispatch racing the daemon) fails the primary-key claim
  instead of both passing a read-then-insert check.
- **The stale-leg settlement emits the broker leg**, exactly like a normal exit. Otherwise
  the ledger closes while the paper account stays long.
- **A close credits cash before it deletes the position.** The two failure modes are not
  symmetric: credit-then-crash leaves a visible double-book (`DESYNCED_EQUITY`), while
  delete-then-crash loses the proceeds silently and locks the portfolio out of trading.
  The recovery branch therefore clears the position **without** crediting again — a SELL
  with a live position means the credit already landed.
- **The daemon gate uses `session_bounds`**, which falls back to the offline ET edges on a
  calendar API error, so a `/v2/calendar` blip cannot drop the only exit window of the day.
- **An exit that closed nothing and raised reports `status: "error"`**, and the loop records
  a skipped session-day run as a loop error rather than a heartbeat. It also heartbeats on
  every tick, because a lane that is only alive twice a day would otherwise read as stale
  for the other 23 hours.
- **`--ticker ALL --target-date` still runs the TLT leg**; only the SPY leg is refused.
- **`session_bounds` prefers the offline edges over a closed calendar.** On a weekday whose
  `/v2/calendar` call fails, the lane trades 09:30-16:00 even if the exchange closed early
  ad-hoc. That is the deliberate trade: a missed exit costs an overnight hold, a false exit
  costs nothing. `session_for` stays authoritative when it answers.
- **Accepted residual (not fixable without a migration):** an entry is 4 PostgREST writes and a
  close is 5, so a crash mid-sequence is possible. `execute_portfolio_trade` is atomic but stamps
  `executed_at = now()` and accepts no SHORT/COVER, so it cannot carry the 09:31/15:57 edge this
  change exists for. The writes are therefore ordered for the recoverable failure mode and the
  recovery paths are idempotent by leg id; a crash in the narrow uncredited window is visible as
  `DESYNCED_EQUITY` and needs a human, not a silent corruption.

## Failure containment (added after cold review)

A three-minute exit window replaces a one-hour retry budget, so interruption is the default
assumption, not an edge case:

- per-portfolio `try/except` in both loops — one bad row must not strand the book;
- the long exit is keyed on the ledger (SELL row → clear position → credit cash), so an
  interrupted close is *finished* on the next tick rather than sold twice;
- the entry settles a leg left open by an earlier session at the current quote before sizing,
  which is the only thing that stops a missed exit from permanently locking the portfolio out;
- exits are not filtered by `is_allowed_daily_spy_owner`: a delisted model or an archived
  portfolio still has to give its shares back;
- prices come from `MarketDataManager.get_fresh_quote`, which skips the cache and the 24h
  last-known-price fallback, so a provider failure skips the day instead of booking a stale print;
- the loop re-reads the clock *after* acquiring the shared strategy lock, and records a skipped
  session-day run as a loop error rather than a heartbeat;
- the auditor's `INVALID_ENTRY_PRICE_DAILY_SPY` check applies only to sessions before
  2026-12-04, because the lane no longer prices at the 09:30 open.

## Permitted paths

`apps/engine/trading/market_calendar.py`, `apps/engine/trading/runner.py`,
`apps/engine/execution/daily_session_orders.py`, `apps/engine/execution/test_daily_session_orders.py`,
`apps/engine/execution/daily_live_trading.py`, `apps/engine/execution/daily_trading.py`,
`apps/engine/execution/daily_reconciliation.py` (delete), `apps/engine/execution/test_daily_live_*`,
`apps/engine/execution/test_daily_reconciliation.py` (delete), `apps/engine/pipeline/runner.py`,
`apps/engine/cli/trading.py`, `apps/engine/cli/parser.py`, `apps/engine/cli/test_cli.py`,
`.github/workflows/daily-predictor.yml`, `wiki/**`, `specs/daily-spy-session/**`.

## Verification

- `./.agents/skills/verify/scripts/verify.sh --engine` (frozen tree), plus `wiki_lint.py`.
- After `/ship`: rsync `apps/engine` to the MiniPC and
  `docker compose -f docker-compose.secondary.yml up -d --build live-spy-trader`; verify inside the
  image (`docker exec market-bench-live-spy-trader grep -n "session_orders" /app/apps/engine/...`)
  and confirm the loop start line in `docker logs`.
- Live acceptance, next session: exactly one entry row stamped 09:31 ET, `alpaca_status` not
  `EXPIRED`, a broker SPY position immediately after, exactly one SELL/COVER stamped 15:57 ET, and
  no open leg at 16:00.

## Out of scope

TLT bond trading, sector/horizon, picks, max pain, sentiment fader; `execute_daily_spy_trade` (the
`--backfill-trades` evaluation path, which writes both legs in one call).
