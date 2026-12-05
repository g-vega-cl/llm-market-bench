# SPEC — stop the wash-trade rejection

**Worktree:** `.worktrees/receipt-two-accounts` · **Branch:** `feat/receipt-two-accounts`
**Status:** aligned after one grill round; awaiting the go-ahead to build
**Companions:** `GOAL.md` (end state) · `specs/receipt-truth-gaps/RESEARCH.md` (book defects, separate)

## The fault

One account receives the receipt for every ledger trade. When a symbol has a long and a short
decision in the same tick, the venue refuses the later arrival:

```
403 {"code":40310000,"message":"potential wash trade detected. use complex orders",
     "reject_reason":"opposite side market/stop order exists"}
```

2026-12-04: a COVER (BUY, from the drain) and long-lane exits (SELL) met on SPY at 15:50. The rule
keys on **open orders for one symbol on one account** — not positions, not fills — and it applies to
paper. Market orders stay live ~2 s, so a burst of receipts always overlaps.

## Decisions (settled in the grill round)

1. **Side picks the account.** `BUY`/`COVER`/`LONG` → primary; `SELL`/`SHORT`/`EXIT` → secondary.
2. **CI gets the second pair.** All ten workflows that declare `ALPACA_API_KEY` also declare
   `ALPACA_API_KEY_ACC0002` / `ALPACA_SECRET_KEY_ACC0002`, so CI routes exactly like production and
   the fail-closed rule below cannot turn CI into a receipt black hole.
3. **Deploy now**, unattended over the weekend; Monday 09:31 is the first live run.
4. **No shortability pre-check.** A non-shortable ticker is submitted and its refusal is recorded as
   evidence — the venue is the authority, and a pre-check would be a second opinion that can drift.
5. **`venue_account` stores the account number** (`PA3MSJD9LU7W`, `PA3ZNNWUG`), resolved from
   `get_account()` at startup — never hardcoded, never a label.
6. **The flatten stays**, gated to `[15:58, 16:00)` — after the 15:57 `sys-daily-spy-*` exits —
   cancelling that account's open orders for the symbol and confirming before submitting, with a
   15:59 retry pass. It writes only `kind='flatten'` receipt rows; no ledger, no portfolio, no PnL.

## Corrections the audits forced (verified, not taken on report)

1. **`drain_pending_receipts` is a second submit path.** `attestation.py:461-462` picks one client
   *before* the row loop; `:473` submits every parked/EXPIRED row through it, whatever its side.
2. **Deleting `direction != "UP"` alone would submit a BUY for a short.** `daily_session_orders.py:592`
   hardcodes `signal="BUY"`; the gate is the only thing hiding it.
3. **The flatten reintroduces the collision by construction**, and its window was `[close−10, close)`
   (`attestation.py:39,76-79`) — the same minutes as the exits.
4. **Flatten ids collide across accounts.** `flatten_client_order_id` (`:68-73`) has no account
   segment, `client_order_id` is `UNIQUE`, and `_write_attestation_row` upserts on it;
   `_flatten_attempts` (`:352-373`) budgets per symbol, so one account starves the other.
5. **Both acceptance queries were unrunnable.** No `created_at` on `order_attestations` (columns:
   `submitted_at`, `filled_at`, `refreshed_at`, `raw`), no `note` (it is `raw->>'note'`), and the
   side query counted `kind='flatten'`, whose side is opposite by design.

Also true and recorded: `attestation_coverage_daily` counts `SUBMITTED` as `verified`, so the public
coverage number over-claims; and on 2026-12-04 the primary held `SPY −2` while the ledger read flat.

## Phase 1 — routing

**One mapper, in a neutral module.** `attestation.py` already imports `alpaca_broker`, so the mapper
cannot live there. New `execution/venue_side.py` exporting `venue_side(signal) -> "buy" | "sell"`
(raising on unknown) and `account_for(signal) -> "primary" | "secondary"`; `attestation.venue_side`
and `alpaca_broker._resolve_order_side` both delegate, so account choice and order side cannot
diverge.

1. **`core/config.py`** — `ALPACA_API_KEY_ACC0002`, `ALPACA_SECRET_KEY_ACC0002`,
   `SECONDARY_ACCOUNT_ENABLED = bool(both)`.
2. **`execution/alpaca_broker.py`** — `_clients` built at construction; an injected client is the
   primary and does not stop the secondary being built (`:58-70`); `_submit_order` (`:127-174`)
   selects by `account_for` — the single choke point for market and limit orders; log the account.
3. **Same file** — `cancel_open_orders_for_agent` (`:270-292`) and the position readers span both
   accounts.
4. **`execution/attestation.py`** — `attest_trade` routes by the mapper and **loses its `client=`
   parameter**, so no caller can smuggle a raw primary client in; `_row` stamps `venue_account` from
   the account the order actually went to.
5. **Same file, `drain_pending_receipts`** — client selection moves **inside** the row loop, keyed by
   `row["side"]`, and stamps `venue_account`.
6. **Same file, `flatten_receipts`** — iterate accounts; read positions per account; submit on the
   account holding the position; cid `flatten__{TICKER}__{YYYYMMDD}__{A|B}__{seq}`; budget keyed
   `(venue_account, symbol)`; cancel that account's open orders for the symbol and confirm before
   submitting; window narrows to `[close−2min, close)` and skips a symbol with a receipt in the last
   60 s; second pass at 15:59.
7. **`recipes/alpaca_mirror.py`** — delete `_build_client` (`:30-41`), pass the broker; the three test
   hooks that monkeypatch it (`recipes/conftest.py:18`, `recipes/test_push_runner.py:634`,
   `recipes/test_alpaca_mirror.py:159`) move with it.
8. **Read side, three entry points** — `refresh_attestations` takes per-account clients;
   `fetch_venue_records` (`audit/attestation_reconciler.py:229-241`) must use the account's
   credentials for activities instead of the module-level primary pair; `recipes/receipt_flatten.py`
   loops accounts; `scripts/sync_alpaca_orders.py` merges per-account lists, makes `batch_complete`
   per account, and routes both `get_order_by_id` fallbacks.
9. **Fail closed** — no secondary configured ⇒ `SELL`/`SHORT` receipts are written `REJECTED` with
   note `no secondary configured`; nothing is placed on the primary. With decision 2 landed, no
   production or CI lane hits this path.
10. **Account stamping** — write `venue_account` at submit time (broker, drain and flatten paths), and
    in the reconciler. Backfill the 717 pre-split rows to `PA3MSJD9LU7W` so `NULL` keeps meaning "a
    code path failed to route".
11. **Startup check** — resolve both accounts from `get_account()`; require distinct `account_number`,
    `ACTIVE`, `account_blocked=false`, and `shorting_enabled` on the secondary. Abort before the first
    entry, not on the first submit.
12. **CI wiring** — add the two env lines to `sync-alpaca.yml`, `sector-trade.yml`, `future-forces.yml`,
    `smid-compounder.yml`, `daily-predictor.yml`, `post-analysis.yml`, `update-earnings-alpha.yml`,
    `autoresearch.yml`, `frontier-tech.yml`, `weekend-ingest.yml` (red-line: `ALLOW_REDLINE_EDIT=1`).

## Phase 2 — DOWN entries at the open (second commit, same branch)

13. `daily_session_orders.py:592` — send `SHORT` for a DOWN leg instead of the hardcoded `"BUY"`.
14. Delete the early return at `:588-590`. Flip `:278` **and** `:280`; leave `:494` (cover) and
    `:587-588`/`:619`/`:659` (TLT, `mirror=False`) untouched.

Phase 2's commit lands after Phase 1's acceptance query has been clean through one live session; the
branch merges once, when both are green.

## Tests

`apps/engine/tests/test_receipt_routing.py` (new)
1. `test_a_mixed_tick_never_puts_both_sides_on_one_account` — the real 15:50 sequence: a lane SELL, a
   drained COVER, **and one `drain_pending_receipts` batch holding a parked buy and a parked sell**.
   Assert per fake client: no request list holds both sides for the symbol.
2. `test_drain_batch_routes_each_row_by_side` — the batch of (1) lands buy on primary, sell on
   secondary. The test whose absence let the first draft look green.
3. `test_limit_orders_route_through_the_same_choke_point` — a sector SELL limit arrives on the
   secondary.
4. `test_recipe_receipt_uses_the_shared_route` — and asserts no client is constructed locally.
5. `test_injected_client_still_builds_the_secondary` — constructed exactly as `trading/runner.py` does.
6. `test_flatten_submits_on_the_account_holding_the_position` — primary +2, secondary −3 ⇒ SELL
   `…__A__1`, BUY `…__B__1`, both stamped.
7. `test_flatten_cancels_that_accounts_open_orders_first` — cancel confirmed before the order is sent.
8. `test_flatten_budget_is_per_account` — three `…__A__n` rows exhaust the primary only.
9. `test_flatten_waits_for_the_exit_family` — a tick at 15:52 does nothing; 15:58 submits.
10. `test_no_secondary_refuses_sell_receipts` — SELL rows `REJECTED` with the note, BUY on the primary,
    one WARNING, no exception.
11. `test_signal_to_side_map_is_single_and_total` — every spelling, plus unknown raising.
12. `test_venue_account_is_stamped_at_write` — broker, drain and flatten paths.

`apps/engine/tests/test_sync_orders.py`
13. `test_sync_and_reconciler_read_both_accounts` — a cid known only to the secondary reaches
    `FILLED`; a truncated secondary list flips nothing on the primary.

`apps/engine/execution/test_daily_session_orders.py` (Phase 2)
14. `test_down_entry_submits_a_short_receipt` — asserts `OrderSide.SELL` and the secondary.

`apps/engine/tests/test_ci_env_parity.py` (new, 20 lines)
15. `test_every_workflow_declaring_the_primary_key_declares_the_secondary` — parses
    `.github/workflows/*.yml`; fails if a workflow has `ALPACA_API_KEY` without
    `ALPACA_API_KEY_ACC0002`. This is the drift that silently returns CI to one account.

## Acceptance

- [ ] 15 tests RED first, then green; `verify.sh --engine`, `wiki_lint`, Biome clean.
- [ ] Zero `REJECTED` receipts whose note contains `40310000` after the deploy.
- [ ] Both accounts flat after the close, or an ERROR naming the residue.
- [ ] Every receipt written after the deploy carries an account number:

```sql
select count(*) from order_attestations
where submitted_at > :deploy_at and venue_account is null;   -- 0
```

- [ ] No account holds both sides of a symbol in one day, flattens excluded:

```sql
select venue_account, symbol, count(distinct side)
from order_attestations
where kind = 'trade' and submitted_at::date = current_date
group by 1, 2 having count(distinct side) > 1;   -- 0 rows
```

- [ ] Every trade from the session has one receipt in `SUBMITTED`/`FILLED` — a session that wrote no
      receipts fails this rather than passing silently.

## Rollout

1. Build in `.worktrees/receipt-two-accounts`; ff-merge; push.
2. `./docker/archive/deploy_secondary.sh cv-minipc@192.168.88.7` (rsyncs `apps/engine/.env` from the
   main checkout, which already holds both pairs).
3. Startup log must print both account numbers and the routing map; the process refuses to start if
   they are equal, inactive or not shorting-enabled.
4. Weekend is idle: nothing fires until Monday's 09:30 open, where the queued 2-share SPY buy
   (`99f46716`) also fills.
5. Monday: check the acceptance queries at 09:35 and again after 16:00.

## Out of scope (recorded, not forgotten)

The 500-order fetch cap and the 443 linkless receipts (`specs/receipt-truth-gaps/RESEARCH.md`); the
coverage view counting `SUBMITTED` as `verified`; bracket/OCO orders; a general kill switch; retrying a
refused receipt.
