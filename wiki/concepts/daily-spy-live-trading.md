---
tags: [concept, execution, daily-predictor, spy, session-orders]
category: concept
---

# Daily SPY Live Trading

`apps/engine/execution/daily_session_orders.py` — opens every `sys-daily-spy*` portfolio
once at **09:31 ET** and closes it once **three minutes before the bell (15:57 ET)**, both
priced off the live quote at the instant the order is placed.

The pre-market Market-On-Open entry, the 09:35 open reconciliation and the profit-target
limit order were deleted with that change. Between them they priced the ledger at a number
the session never printed (a pre-market quote, then a vendor's bar open), and the OPG mirror
order expired unfilled while the ledger showed a position.

## Timing

| Order | Window | Stamp |
| --- | --- | --- |
| Entry | `[open+1m, open+6m)` — 09:31 through 09:35 | `session_offset_utc(day, after_open=1)` |
| Intraday exit | `[close-3m, close]` — 15:57 | `session_offset_utc(day, before_close=3)` |
| Close-family exit | `[close-10m, close]` — 15:50 | `session_offset_utc(day, before_close=10)` |

On a half day (13:00 close) those become 09:31 / 12:57 / 12:50 automatically, because both
the windows and the stamps come from `market_calendar.session_for(day)`. The close is a hard
ceiling: a tick after it returns `skipped: After the session close` rather than trading.

A daemon that was down through the entry window does **not** enter late — `09:36` is a skip
with a reason, never a fill on a 09:31 signal at 11:00.

## Who runs it

`trading.runner.run_daily_spy_session_loop` — a dedicated 30 s lane started next to the
hooks loop. The 300 s hooks tick would land the entry anywhere in 09:31-09:36, so this is
its own loop, and it is deliberately *not* reachable from GitHub ingestion: `ingest.yml`
no longer touches SPY. The `daily-trade --action entry|exit` CLI still works and enforces the
same window, so a manual replay outside it is refused instead of being silently booked.

`_daily_session_phase(now_et)` decides the tick: `"entry"` in `[open+1m, open+6m)`, `"exit"`
in `[close-11m, close]`, otherwise `None`. Holidays have no session and therefore no lane.

## Entry

1. Reads `daily_predictions` for the session date, `ticker = "SPY"`.
2. Skips models outside `ALLOWED_DAILY_SPY_MODELS` (see [[concepts/daily-spy-owner-allowlist]])
   and directions that are not `UP`/`DOWN` (a `HOLD` holds cash).
3. `resolve_daily_spy_owners(model, expected_return_pct)` — the close owner always, plus the
   intraday owner when the magnitude is non-zero. Both families share the 09:31 entry.
4. Skips a portfolio that already has a trade stamped today (idempotent across ticks).
5. Sizes `shares = int(cash_balance // quote)`, so a leg that rounds to zero shares is skipped
   rather than renormalised.
6. `UP` → `BUY` row + `portfolio_positions` upsert + cash debit + a one-share Alpaca **DAY**
   market order. `DOWN` → a virtual `SHORT` row marked `NO_MIRROR`; shorts never reach the
   broker.

## Exit

1. Portfolios are `like sys-daily-spy%` and **not** filtered through `is_allowed_daily_spy_owner`: a retired model still has to be able to close its own leg.
2. Each owner only becomes due at its own family's minute, so one lane serves 15:50 and 15:57.
3. Open limit orders for that agent are cancelled first (nothing should be resting, but an old
   order from a previous regime must not survive).
4. A long position sells at the quote and is deleted; an open virtual short is covered at the
   quote. In both cases the **entry row is stamped with the same realized PnL**, so
   `realized_pnl IS NULL` is a valid open-leg test again — the old lane left every `BUY`
   permanently null and only the `SELL` carried the number.
5. Cash, `portfolios`, and the `portfolio_performance` upsert for the session are written from
   the same equity figure.

Ledger first, broker second: a raising broker marks `alpaca_status = ERROR` on the row and
never rolls back the ledger, because the ledger is the record of what the strategy did.

## Failure containment

A three-minute exit window is unforgiving, so the lane assumes it will be interrupted.

- **Per-portfolio isolation.** One bad row is logged and skipped; the rest of the book still
  closes inside the window.
- **Legs are identified, not dated.** Every row carries `uuid5(portfolio, date, leg)` — `BUY`/`SHORT`,
  `SELL`/`COVER`, `SETTLE-SELL`/`SETTLE-COVER` — so an interrupted close is finished by id rather
  than by "a SELL exists today", and a second writer fails the primary-key claim instead of
  buying twice.
- **A close credits cash before it clears the position.** The failure modes are not symmetric:
  credit-then-crash leaves a visible double-book (`DESYNCED_EQUITY`), while delete-then-crash
  loses the proceeds silently and locks the portfolio out of trading. The recovery branch
  therefore deletes without crediting again — a SELL with a live position means the credit
  already landed. A close cannot be one transaction over PostgREST (`execute_portfolio_trade`
  stamps `now()` and cannot carry the session edge), so this ordering *is* the safety policy.
- **A settlement checks the ledger before selling.** If the newest exit is newer than the newest
  entry, the leg is already sold and only the position row is stale — the morning clears the row
  instead of selling again.
- **The entry settles a stale leg first.** If an exit was missed entirely, the long's cash is
  already spent and a new entry would size zero shares and silently stop trading. Instead the
  prior-session leg is closed at the current quote, stamped with the settlement instant (not a
  session edge), and only then is the new session sized off the refreshed cash.
- **Exits are not filtered by the allowlist.** A model dropped from `ALLOWED_DAILY_SPY_MODELS`, or
  a portfolio archived, must still be able to give its shares back; otherwise the leg has no
  automated path out at all. Only portfolios with an open leg do anything.
- **The quote must be fresh.** `MarketDataManager.get_fresh_quote` skips both the cache and the
  24h last-known-price fallback, so a provider failure yields "No SPY price" and a skipped day
  rather than a fill stamped at yesterday's close.

## Session Stamps

All three stamps go through `trading.market_calendar.session_offset_utc`, which derives the
session from the calendar (Alpaca-backed in the daemon, offline ET rules as fallback). A fixed
`13:30Z` is 09:30 ET only under EDT; in EST it stamps 08:30 ET and makes a regular-session
entry read as a pre-market trade. `tests/test_daily_session_timestamps.py` scans this module
for fixed UTC session literals so the bug cannot return.

A half day matters twice: the exit minute moves with the close, and the offline calendar used
to mark **Dec 3** and **Jul 24** as 13:00 half days because the predicate tested month and day
as independent sets. That is what aborted the 2026-12-03 afternoon ingestion run with
`Market is currently closed (Time: 15:31 ET)` and left that day's short open.

## Related

- [[entities/daily-market-predictor]]
- [[entities/daily-postmortem]]
- [[concepts/execution]]
- [[concepts/system-portfolios]]
- [[concepts/daily-spy-owner-allowlist]]
- [[concepts/daily-tlt-live-trading]]
- [[concepts/alpaca-order-sync]]
- [[concepts/trade-price-audit]]
