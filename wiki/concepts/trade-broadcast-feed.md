---
tags: [telegram, discord, notifications, outbox, delivery, triggers]
category: concept
---

# Trade Broadcast Feed

Every executed paper trade in the owner's portfolios is published to a public
Telegram channel and a Discord channel. The feed is an **outbox**, not a second
writer: a trigger on `public.trades` queues rows, and one drain process delivers
them. Nothing in the trading paths calls Telegram.

## Why an outbox

Trade writes are scattered — the `execute_portfolio_trade` RPC, direct inserts in
`sector_trading.py` / `stock_picks_trading.py` / `daily_trading.py`, the SQL leg
functions, and operator repair scripts. Hooking each caller would miss the next
one; an `AFTER INSERT` trigger sees all of them. Delivery state then lives in the
database, so a restarted container resumes instead of losing a position in a
queue that only existed in memory.

## Shape

- `trade_broadcasts` — one row per `(trade_id, channel)`. A single row with one
  `status` cannot express "Telegram delivered, Discord 500": the retry would
  re-post to the channel that already succeeded.
- `trade_broadcast_pacer` — one row, one column per channel. The relay reserves a
  slot **per message** before every send, so the 24/7 loop and every CI drain
  share one budget. Pacing per claim would be three to sixty times Telegram's
  ceiling, because one claim returns a whole portfolio.
- Triggers: `trg_enqueue_trade_broadcasts` (AFTER INSERT) and
  `trg_cancel_trade_broadcasts` (AFTER DELETE). Both bodies sit inside an
  exception-guarded subtransaction — a feed bug logs a `WARNING` and the trade
  commits regardless.
- RPCs: `claim_trade_broadcasts`, `reserve_trade_broadcast_slot`,
  `expire_trade_broadcasts`, `mark_trade_broadcast_sent`,
  `mark_trade_broadcast_attempt`, `mark_trade_broadcast_failed`,
  `mark_trade_broadcast_sending`, `release_trade_broadcasts`.
- The **live window**: `deliver_by` is `executed_at + 2 minutes`. The feed is meant
  to be mirrored, so a price older than that is not a late post, it is a wrong
  one. Rows that outlive the window fail as `stale` and are never sent; an outage
  drops its window instead of dumping it late.

Drain code lives in `apps/engine/notifications/` (`relay.py`, `message.py`,
`transport.py`).

## Invariants

1. **The ledger row is the trade.** `alpaca_status` is the venue receipt book and
   is never a gate — see [[concepts/external-order-attestation]]. Waiting for a
   `FILLED` receipt would delay the 09:31 burst by minutes and drop every
   `NO_MIRROR` lane.
2. **At most once per (economic event, channel).** Neither provider takes an
   idempotency key (Discord's `nonce` exists only on bot message-create, not on
   Execute Webhook; Telegram has none), so the guarantee is built locally:
   `send_started_at` is written immediately before the HTTP call, the claim never
   hands a marked row out again, and the sweep fails a marked row whose lease
   expired as `delivery unknown: not re-sent`. A crash between the marker and
   connect loses one message rather than posting it twice; a duplicate is
   unrecoverable, a loss is a visible gap.
3. **A rebuilt trade is silent.** The content key includes the channel, quantity,
   price and realized PnL, so the two-lot exits that share a timestamp stay two
   events while a delete-and-reinsert of the same window is suppressed.
4. **A failed send cannot fail the trade.** Trigger bodies are guarded; provider
   errors land in `trade_broadcasts.error`, never in the trading transaction.
5. **Nothing stale is published.** The enqueue trigger skips any trade more than
   two minutes old, so backfills, nightly repair and rebuilds are silent by
   construction rather than by a second rule.
6. **Latency is arithmetic, not a hope.** Telegram's ceiling is ~20 messages/min,
   so 3 s per message is the floor; 14 portfolios is 42 s, and 20 messages is the
   60 s budget. Channels are drained **round-robin** (one message each per round),
   so Discord never waits behind Telegram's backlog; a wider burst is slow, never
   silently dropped or coalesced.
5. **The message carries the session stamp, not the send time.** `trades.executed_at`
   is a scheduled session edge, and the daily lanes can be written hours later. A
   post that showed "now" would read as live when it is not.

## Failure modes and what they do

- **429** → the row returns to `pending` with `next_attempt_at` from the provider's
  `retry_after`, the channel's pacer column is pushed out, and `send_attempts` is
  not charged (nothing was refused on merit).
- **5xx** → one attempt charged, exponential backoff.
- **Read/write timeout** → the provider may have accepted the message, so the row
  is failed as `uncertain` rather than re-sent. Re-sending blind duplicates.
- **Permanent 4xx** → failed immediately; retrying cannot fix bad markup.
- **Permanent 429** → `deliver_by` (six hours from enqueue) is the terminal
  backstop, because a 429 never consumes an attempt and the attempt cap could
  never fire.
- **`mark_sending` timeout/error** → the write proxy can commit the marker after
  the client gave up. The relay reads the rows back (a short poll, since GET hits
  the replica): when every row is still `sending`, carries this claim's
  `claimed_at` and has `send_started_at` set, it sends. Otherwise it stops with
  an error and the 90 s sweep handles the row as before; a row re-claimed by
  another sender is never sent.
- **PostgREST down** → the pass logs and returns; the loop keeps running instead
  of crash-looping the container.

## Operations

- Preflight both endpoints without printing a credential:
  `apps/engine/scripts/check_trade_channels.py`.
- `python3 -m notifications.relay --dry-run` renders pending rows and makes no
  claim and no HTTP call. It exits non-zero when a requested channel has no
  credentials, or when trades exist in the last 48 hours with an empty outbox —
  the signature of a broken trigger, which otherwise looks exactly like a quiet
  market.
- `--drain` returns non-zero only on a database error; a backlog is advisory.
- The MiniPC service is `trade-broadcast` in
  `docker/archive/docker-compose.secondary.yml`, healthchecked on
  `/proc/1/cmdline` and probed by `docker/archive/deploy_secondary.sh` after the
  `archive-postgrest` restart.
- The same drain runs as a gated step in `sector-trade.yml`, `daily-predictor.yml`,
  `frontier-tech.yml`, `future-forces.yml` and `smid-compounder.yml`, so trades
  written by CI post immediately instead of waiting for the MiniPC tick.

## Not in scope

Recipe and user bots persist to `strategy_recipes.paper_trades` / `paper_positions`
JSONB and never write `public.trades`, so they are excluded for free. `test_model`
and the eleven archived owners (eight `sys-*` lanes and three superseded agent
books) are filtered out in the trigger.

## Related

- [[entities/database]]
- [[concepts/external-order-attestation]]
- [[concepts/backfilled-trades]]
- [[entities/secondary-minipc-edge]]
