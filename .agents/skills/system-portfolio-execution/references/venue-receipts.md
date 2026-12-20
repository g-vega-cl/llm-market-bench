# Venue receipts on a shared paper account

The receipt book that attests every `sys-*` trade, and the one failure mode that has nothing
to do with the ledger: two receipts for the same symbol pointing opposite ways.

## What a receipt is

One market order of **1 share** per ledger trade, in the trade's direction, on the single
shared paper account (`alpaca_broker._submit_order`, `attest_qty = 1`). The ledger holds the
real size; the venue holds proof that an order was sent at that time.

Lead with that split whenever you explain the lane — the position is `cash // price` (tens of
shares), and "1 share" is only the receipt. Stated without it, "the predictor buys 1 share" is
the natural reading, and the whole size-versus-collision argument then gets built on the wrong
number.

```
client_order_id = <lane>__<TICKER>__<SIGNAL>__<trade_id>
SELL/EXIT/SHORT -> venue side sell      BUY/COVER/LONG -> venue side buy
```

The daily lane's three senders, and they race each other:

| Sender | When | Notes |
| --- | --- | --- |
| lane entry | 09:31 | current code submits **UP only** — a DOWN leg returns before submitting and waits for the drain; removing that early return is safe only once the sides sit on different accounts |
| lane exit | 15:50 / 15:57 | `SELL` for a long, `COVER` (a **buy**) for a short — but `_exit_one` calls `close_short` and returns, so a cover is attested by the drain, not the lane |
| `drain_unattested_trades` | every 30 s in-session | attests rows still `NO_MIRROR`, SHORT and COVER included |

Every other sender in the repo, from a whole-codebase scan. Grep **four** patterns, not two —
`submit_*` finds the callers, but `TradingClient(` finds the doors that bypass them. There is no raw
REST order post anywhere, and the four doors are:

1. `AlpacaBroker._submit_order` — market and limit, every lane below.
2. `attestation._submit` — the drain and the flatten.
3. **`recipes/alpaca_mirror.py` builds its own `TradingClient`** and hands it to
   `attest_trade(client=…)`. Every recipe receipt — the largest lane family — bypasses the broker
   unless that helper is deleted and the shared client map passed instead.
4. **`trading/runner.py` injects a `TradingClient` into `AlpacaBroker`**, and `__init__` returns
   early on an injected client (`alpaca_broker.py:68-70`), so the intraday broker can never hold a
   second account unless the secondary is built regardless of the injection.

Routing doors 1-2 covers the callers below. Doors 3-4 are where a "routing is done" claim silently
fails, and both were found only by grepping `TradingClient(` rather than `submit_`:

| Site | Signals sent | Account under side routing |
| --- | --- | --- |
| `execution/daily_session_orders.py:_submit` | `BUY` entry; `SELL` exits, stale and orphan settles | primary / secondary |
| `execution/sector_trading.py` (4 sites) | `BUY` entries, `SELL` exits — **limit** at the booked print, not a market receipt | primary / secondary |
| `execution/stock_picks_trading.py` | `BUY` only — non-LONG legs skipped | primary |
| `pipeline/decision_processor.py` | `d.signal` from the LLM | by side |
| `trading/intraday_portfolio.py` | `BUY` / `SELL` | primary / secondary |
| `execution/portfolio.py` | delegates to `attest_trade` | by side via the drain |
| `attestation.flatten_receipts` | `flatten__<TICKER>__<day>__<a\|b>__<seq>` | both, per account |

**Signal vocabulary is wider than the daily session.** `sector_trading.py` (`BUY` if long else
`SHORT`, exit `COVER`), `stock_picks_trading.py` (`SHORT` on a down pick, `COVER` on the exit) and
`recipes/portfolio_engine.py` all emit `SHORT`/`COVER`. Those lanes usually do not *submit* them —
picks skips non-LONG legs — so the legs reach the venue through `attest_trade` and the drain. A
routing rule implemented only in the broker therefore mis-routes exactly the legs no test covers.
Grep the literals (`"SHORT"`, `"COVER"`) across the lane modules before claiming a lane is
long-only, and put the routing decision where the side is computed, not where an order happens
to be sent.

So the direction of a receipt is the direction of the **decision**, not the account's net
position. That is what makes the collision structural.

## The wash-trade rejection

Alpaca refuses an order when an opposite-side order on the same symbol is live on that
account:

```json
HTTP 403 {"code":40310000,"message":"potential wash trade detected. use complex orders",
          "reject_reason":"opposite side market/stop order exi…"}
```

Nothing was accepted — no order id, no fill — and the ledger trade is stamped `REJECTED`,
which the drain treats as terminal, so that leg never carries a receipt.

**It is not a capability problem.** The guard keys on side + symbol + open state. Confirmed
the account can short while the rejection still fires: do not conclude "the paper account
won't open a short" without reading the note.

## The other 403: quantity, not side

`40310000` carries a second, unrelated body and it is easy to misread as the wash guard:

```json
HTTP 403 {"available":"0","code":40310000,"existing_qty":"2","held_for_orders":"2",
          "message":"insufficient qty available for order (requested: 1, available: 0)",
          "related_orders":["<order-id>"],"symbol":"SPY"}
```

A **buy** receipt on a symbol where the account is short is a cover, and Alpaca sizes it against
the short's available quantity. `existing_qty` is the position, `held_for_orders` the part already
committed to another order, and `related_orders` names that order — typically a queued pre-open buy
from the live trader that covered the whole short at the open. The buy receipt then arrives with
nothing available and is refused.

Consequences that differ from the wash case:

- The ledger row is `REJECTED`, which the drain treats as terminal, so there is no retry — and in
  practice no `order_attestations` row either, because the send fails before the receipt write.
  The position row, cash and PnL are already booked, so the page looks normal and only the venue
  was never told.
- It is evidence about the **shared account's residual book**, not about the strategy. Resolve
  `related_orders[0]` with `GET /v2/orders/{id}` on that account and name the lane that held the
  short (a live trader, a flatten residue, another receipt family) in the report.
- Only a side-separated account removes the class: a buy receipt on the buy-only account can still
  meet a queued pre-open buy that holds the whole short there, so the pre-open sender is the thing
  to schedule after the receipts, not another routing rule.

## Was it filled in real time?

The question is asked per lane and answered from three records, never one:

| Record | Proves |
| --- | --- |
| `trades` | what we say happened: signal, size, `executed_at`, `price`, `alpaca_status` |
| `order_attestations` | what we asked the venue: one row per `client_order_id`, with `submitted_at` / `filled_at` |
| `GET /v2/orders` on **every** configured account | what the venue did: `status`, `filled_at`, `filled_avg_price`, `type`, `limit_price` |

Run `scripts/audit_fill_timing.py --since <date>` rather than re-deriving it. Then read the lags:

- **Submit lag is measured from `trades.executed_at`, not from the wall clock.** Seconds for a
  market receipt; tens of seconds at the open; and a value that is *the same for every row in a
  group* (≈61 min, ≈86 min) is a fixed-UTC-literal stamp, not a slow scheduler. Confirm with
  `portfolio_positions.last_updated_at` for the same portfolios — that timestamp is written by the
  insert, so it is the real clock (long legs only).
- **Fill lag is the venue's, not ours.** Paper market orders routinely take 1–3 min at the open,
  and a limit receipt fills whenever the print reaches it — or never. Do not present a 120 s fill
  as a late submit, and do not present a limit that rested all day as a broker failure.
- **Check the order `type` before calling an unfilled order a dead mirror.** The sector slice sends
  `submit_limit_order(limit_price=round(entry_price, 2))`; a gap mover leaves that resting `new`
  while the ledger already holds the position and PnL.
- **A zero-length `account/activities` response is not evidence of no fills.** The FILL activities
  endpoint can return an empty list for a day whose orders are plainly filled; use `filled_at` /
  `filled_avg_price` on `/v2/orders` as the fill record and treat activities as a bonus.
- **Query both accounts.** Side routing puts a lane's entry on one account and its exit on the
  other, so a single-account order list under-reports every lane that spans the session.


## Diagnosing one

1. Read `trades.alpaca_note` on the `REJECTED` row. The venue's own body names the mechanism;
   `alpaca_status` alone does not distinguish a wash guard from a rejected short.
2. `GET /v2/account` → `shorting_enabled`, `status`, `trading_blocked`;
   `GET /v2/account/configurations` → `no_shorting`, `max_margin_multiplier`. Both python and
   dashboard agree; a `403 40310000` means neither is the cause.
3. `GET /v2/orders?status=open&symbols=<T>` to see who was live at that instant. Expect
   orders from sources you do not control — the picks and intraday lanes share this account.

## Why sizing cannot fix it

The guard compares sides, never quantities: `SELL 3` against a live `BUY 2` is equally
refused. Randomising receipt size between 1 and 5 shares changes nothing except that the
account's net drift triples, which is the exact cost the 1-share rule exists to avoid.

## What does work — ordering, not sizing

| Option | Trade-off |
| --- | --- |
| **Defer the opposite-side leg** (check open orders for the ticker, skip this tick, attest next) | one tick (≤30 s) of delay for the rare leg; no new state to explain |
| **One direction per symbol per tick** (send the majority side, defer the rest) | deterministic; a mixed tick resolves in two passes |
| **Strict per-symbol queue** (wait for terminal before the next) | strongest, but polls the venue inside a 3-minute exit window |
| **Flatten after the receipts** | removes the flatten-vs-receipt overlap, which is a whole class of collision |
| Batch same-side receipts into one order | breaks one-order-per-trade, the property the whole evidence chain rests on |
| **One account per side** | the only option that removes the collision for *every* lane; costs in-session drift and a per-account flatten — see below |

Check-then-submit is not atomic across the trader and the worker, so the residual race needs
one rule: on a wash 403, write **nothing** on the trade row (leave it `NO_MIRROR`) rather than
stamping `REJECTED`. The leg is then unattested, not failed, and the next tick picks it up.

## Two accounts, one side each

The structural fix when you own a second paper account: **partition by the dimension the guard
constrains — side — not by lane.**

```
BUY, LONG, COVER  -> primary    (this account only ever buys)
SELL, SHORT, EXIT -> secondary  (this account only ever sells)
```

**Round-robin does not work, and the failure is arithmetic rather than luck.** Three lanes on
one symbol assign long, short, long — parity puts the two disagreeing lanes on the same account
in half the arrangements, so the wash trade returns intermittently. Any assignment that is not
a function of the side will eventually seat both directions on one account.

What the rule buys: no account ever holds both sides of a symbol, for **every** lane, including
the picks and intraday senders this repo does not schedule.

What it costs, and must be stated up front:

- **Drift.** Entries and exits of one lane land on different accounts, so the primary accumulates
  longs and the secondary shorts during the session (one share per trade). Both are flattened at
  the close. Pinning a lane to one account keeps both flat but reintroduces the morning
  stale-leg sweep (a SELL) racing the entries (BUYs) on the same account.
- **A per-account flatten.** Iterate the client map, tag the cid with the account
  (`flatten__<TICKER>__<YYYYMMDD>__<a|b>__<seq>`) and count attempts per `(account, ticker)`, or
  one account's retries exhaust the other's budget. Flatten runs after the last receipt window,
  and before each send checks `GET /v2/orders?status=open&symbols=<T>` — the flatten is the one
  moment an account faces the other way.
- **A fallback path.** Absent keys mean single-account behaviour exactly as today; never a
  partial route. A routing failure is evidence on the trade row, never a ledger write.

### Keys are per environment, and env is baked at container creation

- Declare the second pair (`ALPACA_API_KEY_ACC0002` / `ALPACA_SECRET_KEY_ACC0002`) in
  `.env.example` and `core/config.py`; unset must degrade, not raise.
- The MiniPC deploy **rsyncs `apps/engine/.env` from the main checkout**, so a value added only
  on the edge host is overwritten on the next deploy. Keep the authoritative copy in the main
  checkout's `apps/engine/.env` (worktrees carry none) and treat the remote file as a copy.
- A running container keeps the env it was created with, so `docker exec <ctr> sh -c 'test -n
  "$ALPACA_API_KEY_ACC0002"'` reports `unset` after the file is edited and only flips after the
  deploy restarts it. Checking the host file proves the value was written; only the container
  proves it is in use.
- Never enumerate a `.env` to find key names — the terminal secret gate refuses to dump it. Read
  the declared names from `apps/engine/.env.example` / `core/config.py`, and verify a value exists
  by printing only a boolean (`bool(os.getenv(...))`, or `test -n "$VAR"` inside the container).
- Before routing traffic to a second account, probe it read-only: `/v2/account` for `status`,
  `shorting_enabled`, `buying_power`; `/v2/account/configurations` for `no_shorting`; and the
  account number, so the key pair is confirmed to be the account the user named.

## The readers that assume one account

Sending is only half the change. Four readers build or assume a single client, and each fails
**silently** — no exception, no alert, a row that quietly contradicts the venue:

| Reader | Symptom once a second account is live |
| --- | --- |
| `apps/engine/scripts/sync_alpaca_orders.py` | receipts on the second account never leave `SUBMITTED` / `PENDING_OPEN`; the trade row lies forever |
| `audit/attestation_reconciler.py` (`fetch_venue_records`, headers from the primary keys) | half the receipts missing from `order_attestations` and the public coverage views |
| `audit/alpaca_audit.py` | the ledger is compared against one account, so every second-account receipt reads as a discrepancy |
| `alpaca_broker.cancel_open_orders_for_agent` / `try_get_alpaca_position` | cancels and position reads only ever see the primary |

Loop every configured account in each, compute `is_complete` per account so one truncated list
does not mark the other's rows absent, and test each: a receipt known only to the second account
must move its trade row to `FILLED`, appear in the reconciler's union, and not be reported by the
audit.

## Invariants

- A receipt that might have filled is never replayed. Only an order the venue provably refused
  (403 with a reject body, no order id) may be retried or deferred.
- At most `MAX_RECEIPT_ATTEMPTS` (3) receipts per trade, same `client_order_id` lineage, then
  `ABANDONED`.
- `trades.alpaca_status` follows the trigger: `NO_MIRROR → PENDING_OPEN | SUBMITTED | REJECTED` —
  and **not** `ERROR` or `DISABLED`. A retryable venue failure therefore lives on the receipt row
  (`order_attestations`), and "no client for this account" must fall back to the primary with a
  note instead of stamping `DISABLED`. A stamp outside the allowed set raises a check violation
  that `_write_trade_evidence` swallows, so the row keeps its old status while the caller believes
  it wrote — read the migration's transition table before adding a status to a new code path.
- **`order_attestations.venue_account` exists and nothing writes it**
  (`20261202100000_order_attestations.sql`). Stamp it on every row the routing path writes, or the
  only query that proves the partition — `count(distinct side)` grouped by
  `(day, symbol, venue_account)` — cannot be run, and the per-account flatten budget has no key to
  group on. An invariant that names a column needs a named writer and a runnable query; otherwise
  it is a sentence.
- A receipt never changes the ledger: cash, quantity, price and realized PnL are settled before
  the venue is contacted, and a rejection never rolls them back.
