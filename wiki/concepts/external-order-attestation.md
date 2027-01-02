---
tags: [alpaca, audit, attestation, proof, trading]
category: concept
---

# External Order Attestation

Why every live ledger trade sends a one-share order to Alpaca, and how strong that evidence actually is.

## The point of Alpaca

The Supabase ledger is ours. We can edit it, backfill it, or rewrite history in it, so on its own it proves nothing about whether an order ever reached a venue. Alpaca is the outside party: an account we do not control the books of, where an order can be **cancelled but not edited**. When the ledger says "BUY 2 SPY at 11:28" and Alpaca holds a matching order tagged with the same `client_order_id`, a third party can verify the order was really sent at that time.

That is the whole job of the receipt book. It is not bookkeeping, not risk management, and not a second source of truth.

## Receipt book, not a mirror

The venue is a **receipt book**. Every live ledger trade submits exactly one market order of **one share**, in the trade's direction, on one of **two paper accounts — the side of the order picks the account**: buys (`BUY`/`LONG`/`COVER`) go to the primary, sells (`SELL`/`SHORT`/`EXIT`) to the secondary. One exception: a long exit (`SELL`/`EXIT`) on an asset the venue will not short (`shortable=false`, refused `42210000` "cannot be sold short" on the secondary) goes to the **primary**, the only account holding the long that sale closes:

```text
[LLM decision] ─▶ ledger commit (real qty, cash, positions, P&L)  ← SOURCE OF TRUTH
                        │
                        └─▶ Alpaca paper order, qty = 1            ← ATTESTATION ONLY
                              account = buy ? primary : secondary  (two accounts, split by side)
                              client_order_id = <lane>__<TICKER>__<SIGNAL>__<trade_id>
                              order id → trades.alpaca_order_id (or recipe JSON)
                              order_attestations row → order id + fill activity id + account
```

- Sizing, cash, positions and leaderboard equity come from the ledger, never from Alpaca.
- **The venue never carries the book's size.** One share per trade keeps the paper account from being drained by forty lanes and makes the receipt independent of trade volume; the traded size lives only in `public.trades` (and the recipe JSON).
- A failed receipt never rolls back a ledger trade and is never replayed: replaying a market order minutes later would fabricate a fill the book never recorded. The row keeps `REJECTED`/`ERROR` plus the venue's reason.
- Because receipts are direction-only **and the direction picks the account**, two lanes may trade the same ticker without capping, cancelling or shorting each other — and a long and a short decision in the same tick cannot meet, because a buy and a sell are never open on one account at once (the exception is a long exit on a non-shortable asset, which closes on the primary — the account that holds the long — instead of opening a refused short on the secondary). That matters because Alpaca refuses the second order when an opposite-side order for the symbol is still live on the same account (`40310000`, "potential wash trade detected"); market orders stay live for a couple of seconds, so a burst of receipts always overlaps. Each account's net position drifts during the session and is **flattened inside `[close − 150 s, close)`** — from 15:57:30, after the intraday family's 15:57 exits, so the flatten never races them — tagged `flatten__<TICKER>__<YYYYMMDD>__<A|B>__<seq>`. The flatten never cancels an open order: a resting order for the symbol (a lane's receipt or its own previous flatten order) makes it skip that symbol for the pass. Both accounts run in parallel and the per-symbol loop stops five seconds before the bell: a market order that arrives after it is accepted and fills at the next open, so it is refused locally (2026-12-14: one serial pass took 3m54s and its secondary half crossed the bell). A symbol whose trade receipt is still transient (`SUBMITTING`, `PENDING_OPEN`, `ERROR`, `UNKNOWN`) or whose ledger leg has no receipt yet is skipped (the latter on both accounts: a leg's receipt can land on either one); from 15:57 ET a `sys-picks-*` entry still open on a trading session on or before today (a `BUY`/`SHORT` row with `realized_pnl` NULL, the set `execute_picks_exits` closes; a phantom stamp on a non-trading session is excluded) skips its ticker on both accounts too, because the picks close writes its exit legs inside this window, after the flatten's ledger read (2026-12-17: the flatten sold KRE at 15:57:44, the exit legs landed at 15:57:52, and the routed SELL hit a flat account); a `SUBMITTED` receipt is settled by the venue's open-orders read, because the book's copy lags the fill until the next sync tick. Rounds repeat while something was submitted, so a position that lands mid-pass is closed in the same call. The flatten leaves **one receipt share per open long leg in a ticker the venue will not short** on the primary (`execution/flatten.py::keep_targets` reads the active `portfolio_positions`: a later long-exit receipt is routed there and can only fill if a share survived the close — 2026-12-18: XBI's exit hit a flat primary four days after the entry's receipt share was flattened at 15:59 on 12-14), buys a missing share back (the close pass and the on-demand `apps/engine/scripts/top_up_receipt_shares.py`, buys only), and aborts the pass when the open-leg read fails. A second SELL receipt for the same leg before the next close (a multi-trim inside one session) can still find no share; the next close's top-up re-seeds it. The close check nets that keep set (`scripts/trade_watch.py::residual_positions`) against both accounts' venue positions before its verdict, so a kept receipt share is not reported as a position the flatten missed; it also skips spot-crypto positions, because the equity close flatten never touches them (a crypto receipt share left on an account is not an unflattened position).
- Audit flags behave the same way. `NON_TRADING_DAY` and `PRICE_OUTSIDE_DAY_RANGE` annotate evidence on a trade row; they never reverse its cash, position, or P/L effect.

## Evidence chain

```text
trade row (real qty) → client_order_id → venue order (qty 1) → venue fill activity (FILL id)
```

The venue's *orders* endpoint is the intent record and `/v2/account/activities?activity_types=FILL` is the execution record. Activities carry no `client_order_id`, so the join is `activity.order_id → order.client_order_id`. Both are mirrored into `public.order_attestations` by the reconciler (300 s in the worker, 15 min as a GitHub backstop) and published as two `security_invoker` PostgREST views: `/rest/v1/attestation_feed` and `/rest/v1/attestation_coverage_daily`, both granted to `anon`. An outsider filters them by `day=gte.<from>&day=lte.<to>` — no key of ours, nothing to host.

## A public feed narrates the ledger, not the venue

The Telegram/Discord trade feed ([[concepts/trade-broadcast-feed]]) reads `trades` and never gates on
`alpaca_status`. A row whose receipt is still `PENDING_OPEN`, `NO_MIRROR`, or even `ERROR` is published because
the ledger committed the trade; the receipt book is evidence attached afterwards, not a precondition. The feed
also makes no venue claim in its copy: it says what the portfolio did, never "filled at" or "executed on Alpaca".
Sending only rows that already had a `FILLED` receipt would drop the 09:31 burst for minutes and silently lose
every structurally non-mirrored lane.

## The invariant

Once `alpaca_order_id` / `alpaca_status` / `alpaca_submitted_at` are written on a trade row, application code does not rewrite them. The one exception is `alpaca_status` following the broker's own state, enforced by `trg_enforce_trades_alpaca_status_transition`:

```
PENDING_OPEN → SUBMITTED | REJECTED | EXPIRED | ERROR
NO_MIRROR    → PENDING_OPEN | SUBMITTED | REJECTED
SUBMITTED    → FILLED | REJECTED | CANCELED | EXPIRED
ERROR        → SUBMITTED | FILLED | CANCELED | EXPIRED | REJECTED
```

`BACKFILLED` stays terminal. `NO_MIRROR` is no longer a dead end for benchmark books: every benchmark/production lane attests, and the worker's in-session sweep converts a benchmark leg written as `NO_MIRROR` into a receipt of its own (a short is a sell of one share, a cover a buy of one). Internal `cohort='swarm'` research books intentionally execute with `skip_alpaca_mirror=True` and are excluded by `drain_unattested_trades`. `PENDING_OPEN` means the receipt exists but the order has not been sent — the drain submits it once the session opens, because a market order sent before the bell is treated as at-the-open and expires unfilled.

## One order per trade: the receipt row is claimed before the order

Alpaca has no idempotency on our behalf, and a one-share receipt sent twice fills twice. `attest_trade` (`apps/engine/execution/attestation.py`, primitives in `apps/engine/execution/receipt_book.py`) therefore writes the row *first*, as `SUBMITTING`, and treats the insert as the lock: `client_order_id` is UNIQUE and the write is `resolution=ignore-duplicates`, so exactly one caller gets a row back and the loser returns `skipped="already_claimed"` without sending anything. The row is overwritten with the venue's answer after the submit; a `SUBMITTING` row that outlives its process is a visible gap (no order id, counted by the close check after ten minutes), which is the failure this design prefers to an invisible second fill.

Both callers must spell the lane the same way or the lock has nothing to collide with: the owning lane attests under `portfolios.owner_id`, and the in-session sweep resolves that same name instead of the portfolio uuid, skipping a leg whose owner cannot be read. A retry over an `ERROR` row is a conditional `UPDATE … WHERE status = 'ERROR'`, so two callers that both read the same errored receipt cannot both send.

## The trade row copies the receipt book

The receipt book is the truth and `trades.alpaca_status` is a copy of it, stamped every 300 s from the newest receipt that is neither `SUPERSEDED` (the row a retry replaced) nor `DUPLICATE` (a second fill for the same trade — both are real orders, only one may count as the trade's evidence). Stamping writes the venue order id, `alpaca_filled_at`, and the fill price with its activity id into `alpaca_note`; it never rewrites the ledger's own `price`, which is the strategy's number. Before this, a trade could read `EXPIRED` while Alpaca held its fill.

## What this does not prove

- The account is **paper**. No clearing, no settlement, no counterparty — it evidences an API call, not a real execution.
- **We hold the API keys** — for **both** paper accounts — so we could cancel an order; "un-editable" is a property of the order record, not of our conduct.
- **Size is not attested.** A one-share fill proves an order was sent for that ticker, side and time; it says nothing about how many shares the ledger moved. Size fidelity would need one account per lane, which is a documented non-goal.
- **The two accounts are a venue constraint, not extra evidence.** They exist because Alpaca refuses an opposite-side order for a symbol that is still live on one account; a buy and its matching sell therefore sit on different accounts, and no single account shows the pair.
- A **short** is attested as a *sell order* at the venue, not as a held short position: the account may have been long that ticker when the receipt went out.
- It says nothing about whether the *decision* was sound, only that it was placed.

So: corroboration strong enough to settle "did the bot actually send this order?", not a compliance or legal record.

## Shipped Cryptographic Ledger

Alongside Alpaca receipts, Benchify ships an independent on-chain anchoring layer (see [[entities/onchain-ledger]], `db/migrations/20261214000000_onchain_ledger_anchors.sql`). Live trade digests are anchored in Base UTF-8 calldata via `ledger_anchor_outbox`, `ledger_anchor_batches`, and `ledger_anchor_items`; end-of-day Merkle roots are sealed with Bitcoin OpenTimestamps in `daily_ledger_seals` and mirrored via `/sync-ledger`.

An outside verifier can check a trade's `reasoning_sha256` and ledger digest against Base calldata and Bitcoin OpenTimestamps proofs without trusting Benchify or Alpaca.

## Known debt

- **Atomic ledger writes.** `execute_intraday_portfolio_turn` (`apps/engine/trading/intraday_portfolio.py`) executes trades atomically via `execute_portfolio_trade` (`db/migrations/20261219140000_trade_reasoning_snapshot.sql`, 12 arguments including `p_reasoning_source`) with a deterministic UUIDv5 `p_idempotency_key` before `_mirror_to_alpaca`.
- **Short storage.** Active `sys-*` lanes keep shorts as `trades` rows with `signal='SHORT'` and FIFO matching because `portfolio_positions` enforces `quantity >= 0`. (The former Recipes negative-share storage model was removed in December 2026.)

## Related

- [[entities/alpaca-audit]] — reconciliation pipeline, `client_order_id` matching, discrepancy reporting
- [[entities/onchain-ledger]] — Base calldata trade anchoring and Bitcoin OpenTimestamps daily seals
- [[entities/live-agent-trader]] — the ledger-first execution turn that emits the receipt
- [[concepts/alpaca-order-sync]] — the 15-minute status reconciler
