---
tags: [concept, execution, daily-predictor, spy, session-orders]
category: concept
---

# Daily SPY Live Trading

`apps/engine/execution/daily_session_orders.py` — a table of lanes (`SPY_LANE`, `TLT_LANE`)
driven by one executor: each `sys-daily-spy*` portfolio opens once at **09:31 ET** and closes
once **three minutes before the bell (15:57 ET)**; the close family closes at 15:50, and the
`sys-daily-tlt-close*` lane does the same at 15:50 on a forced-fresh TLT quote. Every leg is
priced off the live quote at the instant the order is placed, and every leg is written in a
single Postgres transaction (see *One transaction per leg*).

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
| TLT exit | `[close-10m, close]` — 15:50 | same, on the `TLT_LANE` ticker |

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
6. `UP` becomes a `BUY` row, `portfolio_positions` upsert, cash debit, and a one-share Alpaca **DAY**
   market order on the primary account. `DOWN` becomes a `SHORT` row with its own one-share
   sell receipt on the **secondary** account. Both directions reach the broker at the open,
   and the two accounts prevent a buy and a sell for the same symbol from colliding as a
   wash trade. Both `SPY_LANE` and `TLT_LANE` mirror live (`TLT_LANE.mirror = True` in `apps/engine/execution/daily_session_orders.py`).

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

## One transaction per leg

A leg is not a set of independent writes. `open_daily_session_leg` and
`close_daily_session_leg` (`db/migrations/20261204190000_atomic_daily_session_legs.sql`)
each apply the whole leg inside Postgres, under a `FOR UPDATE` lock on the portfolio row:

| Function | Writes |
| --- | --- |
| `open_daily_session_leg` | entry row, cash debit, `portfolio_positions` upsert, entry marker |
| `close_daily_session_leg` | exit row, cash delta, entry stamp, position delete, performance upsert |
| `settle_orphan_buy_leg` | the same, for a legacy BUY that never got a position row |

The deterministic leg id is the idempotency claim *inside* the function: a replay returns the
first caller's figures and writes nothing. Cash moves as a **delta** (`cash_balance + p_credit`),
never as an absolute balance read a tick earlier, so a concurrent writer cannot lose an update.
Nothing clamps at zero — a losing close larger than residual cash is recorded as the negative
it is.

The engine calls these through `execution/daily_session_ledger.py` (`open_leg`, `close_long`,
`close_short`, `settle_orphan_buy`). The *domain* decision stays in Python — realized PnL, the
credit owed, whether a legacy row ever paid for its cost — and the database applies it. When a
function is missing, the error names the migration instead of failing obscurely; the lane
fails closed rather than booking a partial leg.

`db/tests/004_daily_session_legs_test.sql`, run by `scripts/test_daily_session_legs.sh`
against a throwaway `postgres:16`, asserts the debit, replay idempotency, the close credit with
its entry stamp and position delete, a second close as a delta, and a losing cover going
negative. That harness is the only place these functions run before production.

## Failure containment

A three-minute exit window is unforgiving, so the lane assumes it will be interrupted.

- **Per-portfolio isolation.** One bad row is logged and skipped; the rest of the book still
  closes inside the window.
- **Legs are identified, not dated.** Every row carries `uuid5(portfolio, date, leg)` — `BUY`/`SHORT`,
  `SELL`/`COVER`, `SETTLE-SELL`/`SETTLE-COVER` — so an interrupted close is finished by id rather
  than by "a SELL exists today", and a second writer fails the primary-key claim instead of
  buying twice.
- **A close is one transaction.** `close_daily_session_leg` writes the exit row, applies the
  cash delta, stamps the entry and clears the position in one Postgres call. The credit-then-delete
  ordering, and the recovery branch that deletes without crediting again, now matter only for rows
  written before 2026-12-04 — a SELL with a live position there means the credit already landed.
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
