# SPEC — mirror every trade, zero backfilling (v4)

**Status:** implemented on `feat/mirror-every-trade`, uncommitted and not deployed. Three cold audit panels ran (v1–v3) and every finding is in the changelogs; implementation notes are at the end.

## Objective

Make the shipped product sentence true again: *every ledger trade carries its own Alpaca paper order, written at the moment the trade is written, one share, inside the session, retried at most twice, never reconstructed.* Measured today: 534 of 1,007 trades in the last 30 days (53.0%) have no `alpaca_order_id` — 359 `NO_MIRROR`, 64 `ERROR`, 53 `NULL`, 33 `SKIPPED_NO_POSITION`, 14 `BACKFILLED`, 11 `REJECTED`. The mechanism that used to convert them (`recipes/receipt_flatten.py`) was deleted with the recipe engine one session ago. This spec gives every submit one receipt-book entry, backs it with one same-day sweep, restores the close flatten, and alerts the trades bot when a leg cannot be mirrored.

**Copy correction (needs your nod):** a venue *rejection* has no order id, so the honest claim is "every ledger trade carries an Alpaca paper order attempt — an order id, or a recorded rejection you can see and the bot alerts on". `StrategyExplainer.tsx:51` changes accordingly.

## Prior art

- `wiki/concepts/system-portfolios.md:139`; `wiki/entities/sector-trading.md:16`; `wiki/entities/live-agent-trader.md:66`.
- `specs/trade-broadcast/SPEC.md`; skills `strategy-recipe-execution` rules 17–20 and `system-portfolio-execution`.

## Verified facts

Provenance: **P** = PostgREST query against the archive DB (2026-12-12); **C** = code read at the cited line; **V** = venue read; **H** = git history.

**The gap (P, 30 days 2026-11-12 → 2026-12-12, 1,007 trades):**
- 534 have `alpaca_order_id IS NULL` (53.0%): `NO_MIRROR` 359, `ERROR` 64, `NULL` 53, `SKIPPED_NO_POSITION` 33, `BACKFILLED` 14, `REJECTED` 11.
- `sys-picks-*` 204/384; `sys-daily-tlt-close-*` 49/77; `sys-daily-spy-close-*` 38/101; `sys-daily-spy-*` 22/64; `sys-sector-*` 5/71; `lin-renko-agent` 3/3; `live-spy-trader` 7 + 49 `NULL` (2026-11-12…11-25); six renamed portfolio rows 27/53.
- 2026-12-09: 24 `NO_MIRROR` rows stamped `21:00Z` (16:00 ET). 2026-12-10/11: zero gaps (79 and 88 trades; 78 and 89 `FILLED` receipts).
- The mirror bar scores only trades after `ATTESTATION_INCEPTION = "2026-11-20"` (`audit/strategy_trust.py:24,441`).

**Why it broke (H, C):**
- At `f2700179^`, `apps/engine/recipes/receipt_flatten.py` was the sole caller of all three sweeps (`:122` flatten, `:189` unattested, `:190` pending receipts), driven by `recipes/runner.py:483-491` in `recipe-worker`.
- `f2700179` (2026-12-12 03:57Z) deleted `apps/engine/recipes/` and the `recipe-worker` service. No such container runs; the deployed `live-spy-trader` image has no caller.
- `TLT_LANE.mirror=False` (`daily_session_orders.py:125`, `d3be38ac`, **2026-12-04**); `daily_session_ledger.py:352` hardcodes `NO_MIRROR` for COVER; `daily_session_orders.py:305-310` returns before `_submit` for a short exit; `stock_picks_trading.py:223`/`:447` stamp `NO_MIRROR`.

**Mechanics (C/V):**
- `alpaca_broker.py:265` — `attest_qty = 1` for every order; side → account at `:143`/`:247`; the cid is `{agent_id}__{TICKER}__{SIGNAL}__{trade_id}`, identical to `attestation.client_order_id` (`:63-67`). Primary $85,488.98 equity, $309,265.28 buying power, 23 positions (17 SPY); secondary shorting enabled (V).
- **The broker writes `trades` but never `order_attestations`** (`_update_trade`, `:343-362`; no receipt insert in the file). `existing_receipt` (`receipt_book.py:28-58`) therefore cannot see any lane that calls `submit_market_order`/`submit_limit_order` directly — picks longs (`stock_picks_trading.py:637-658`), SPY/TLT (`daily_session_orders.py:200-221`), intraday (`trading/intraday_portfolio.py:202-240`). This is the hole that let 2026-12-10/11 double-order, and it is why v2's "inline attest" alone is insufficient.
- `attestation.py`: `MAX_RECEIPT_ATTEMPTS = 3` (`:44`), `FLATTEN_LEAD_SECONDS = 150` (`:52`), `UNATTESTED_GRACE_SECONDS = 60` (`:60`); `in_flatten_window` `:89`, `session_is_open` `:95` (fail-closed on exception), `flatten_receipts` `:350`, `drain_pending_receipts` `:558` (per-row client `:604-612`), `drain_unattested_trades` `:712`, `_unattested_rows` `:764-791` (`NO_MIRROR` + `NULL` only), `_attempt_count` `:677` (counts rows; 1 forever when retries reuse a cid).
- `claim_receipt(replace=True)` updates the same cid row (`receipt_book.py:76-80`); `write_row` upserts the same cid (`:89-94`).
- **State machine at HEAD already allows `NO_MIRROR → ERROR`**: the live function is `20261202150000_receipt_driven_status_transitions.sql:33-41` (allows `NO_MIRROR` → any receipt status); `20261202140000` is superseded. No migration change is needed, and v2's "add the transition" was a no-op with a wrong rollback target.
- Volume: 79–88 trades per session (P). Loops: `trading/runner.py:127,435,623-686`, `asyncio.gather` `:687` without `return_exceptions`; hooks tick 300 s → 60 s late (`market_calendar.py:445,465-467`).

**Writers (C, complete — five files, ten direct sites):** `stock_picks_trading.py:165,215,437`; `sector_trading.py:258,379`; `daily_trading.py:309,325`; `system_shorts.py:259,319`; `sector_ledger.py:242`.

**RPC writers (C, complete):** `execute_portfolio_trade` from `portfolio.py:417`, `max_pain.py:284` (attests nothing), `trading/intraday_portfolio.py:376` (own `_mirror_to_alpaca` at `:202`); `execute_sector_rebalance` from `system_portfolios.py:263,388` (read-back + attest); `open/close_daily_session_leg` from `daily_session_ledger.py:263,302,340,407`.

**Outbox (C):**
- `trade_broadcasts`: no `kind` (`20261205120000_…:31-71`), `trade_id NOT NULL` (`:34`), `UNIQUE (trade_id, channel)` (`:61-62`), `content_key UNIQUE NULLS NOT DISTINCT (portfolio_id, ticker, signal, executed_at, quantity, price, realized_pnl, channel)` (`:67-70`). **Live `deliver_by` default is `now() + interval '2 minutes'`** (`20261205150000_…:18`), not 6 h.
- `claim_trade_broadcasts` is `RETURNS SETOF public.trade_broadcasts` (`20261205140000_…:187`) and filters `deliver_by > now()`.
- Relay: one Telegram message / 3 s (`relay.py:35`); `_leg_line` renders trade fields, not `body` (`message.py:122-147`); credentials `relay.py:450-451`.
- `trade_watch.py:46,292` still names the deleted recipe-worker (pre-existing red, not caused by this deploy) and never reads `/api/tape/health`.

**Product surface (C):** `StrategyExplainer.tsx:51` is the claim; `TradesTable.tsx:26,139-140`.

**Scheduling (C):** no scheduled job writes trades out of session.

## Decisions (user)

1. One share per trade; the ledger keeps the size.
2. Inline in each writer, plus one same-day sweep.
3. Two retries, sweep-owned; after exhaustion the leg stays unmirrored, counted, visible.
4. Outbox digest to the trades bot, Telegram only, 4-hour expiry, one digest per lane per session (first exhaustion + close summary).
5. Writers run in-session and refuse otherwise; an out-of-session run writes no further legs and exits non-zero.
6. Guard log-only for one session, then enforce.
7. TLT mirrors (`mirror=True`).
8. Flatten restored per account, `[close−150s, close)`, same loop.
9. History untouched; `ATTESTATION_INCEPTION` moves to the deploy date.
10. *(mine, for your nod)* the public claim becomes "an order id **or** a recorded venue rejection", because a rejection genuinely has no id.

## Design

1. **DB (one new migration):**
   - `trade_broadcasts`: `kind text NOT NULL DEFAULT 'trade' CHECK (kind IN ('trade','mirror_alert'))`, `body text`, `meta jsonb`. Alert row: `trade_id = uuid.uuid5(uuid.NAMESPACE_URL, f"{owner}|{session}|{slot}")`, `ticker = 'MIRROR_ALERT_<slot>'` (so `content_key` cannot collide across slots), `executed_at = now()`, `deliver_by = now() + interval '4 hours'`, `channel='telegram'`, `portfolio_id`/`owner_id` of the lane, `quantity = count`. Upsert `ON CONFLICT (trade_id, channel) DO UPDATE SET body, meta` while `status='pending'`; a sent row is immutable and the close slot is its own row.
   - `order_attestations`: `attempts integer NOT NULL DEFAULT 1`.
   - `notifications/message.py`: `render_groups`/`_leg_line` gain a `kind='mirror_alert'` branch that sends `body` verbatim; without it the relay renders the digest as `** None ? @ $—`.
   - No change to the transition function — HEAD already permits `NO_MIRROR → ERROR`.
2. **Receipt book completeness (the load-bearing fix):** `AlpacaBroker._submit_order` writes an `order_attestations` row for every submit (market and limit). Three details are load-bearing: the writer must use `db = self._sb or get_db_client()` because `self._sb` is `None` on four of five production construction paths (`alpaca_broker.py:85`; only `trading/runner.py:124` injects one); it must **claim the row before `client.submit_order`** (`status=SUBMITTING`, as `attest_trade` does at `:244-251`) and update it with the venue's answer after, because `client_order_id` is the lock and a write-after-answer is a log; and the payload must **omit `attempts`** so a re-write cannot reset a retry's counter (the column default supplies 1). The two local refusals before cid construction (`:241` DISABLED, `:253` REJECTED) write a row with status `REJECTED`/`DISABLED` and no account, so the alert sweep can name them.
3. **`attest_trade`:** the cid is built at `:190` **before** the receipt is read at `:211`, so the existing-receipt lookup must move up: `cid = already["client_order_id"] if already else client_order_id(...)`. This is the fix that makes an `-r2` ERROR row retryable; it belongs in `attest_trade`, not in `_unattested_rows`. `existing_receipt` selects `attempts` and **prefers a non-ERROR row** (`.limit(1)` with two spellings can otherwise pick the ERROR one and open a second cid). `claim_receipt(replace=True)` carries `attempts + 1` in its payload (read-modify-write, guarded by `status='ERROR'`; PostgREST cannot compute `col + 1`). At `attempts >= 3` the sweep stops and `enqueue_mirror_alert`. A `SUBMITTING` row older than the grace is alerted, never retried.
4. **Writers:** after each insert, await `attest_trade(...)`; persist `alpaca_status`, `alpaca_order_id`, `alpaca_submitted_at`. TLT flips `mirror=True`; the short exit calls `_submit`; `close_short` takes the status from the caller; `max_pain.py:284` attests; `portfolio.execute_trade` awaits; `daily_trading.py`'s `NO_MIRROR` default becomes explicit. Long entries keep their limit order but now land in the receipt book via §2.
5. **`trading/runner.py`:** `run_receipt_loop(30)`, its own per-tick `try/except`, starts as its own task; the gather gains `return_exceptions=True`. Order: `drain_unattested_trades` → `drain_pending_receipts` → alert sweep → `flatten_receipts` in-window. `record_loop_ok("receipts", 30)` each tick.
   - **Alert sweep runs at close−90 s and at the close**, naming *every* trade of the session with no order id — not only legs that exhausted retries. A leg written after close−150 s is therefore still named.
   - **No new trade receipts after close−150 s** — enforced by gating the trade sweeps inside `in_flatten_window`, not by hoping writers comply. The flatten, per account and symbol: cancel **all** that account's open orders for the symbol, re-read the position once, submit exactly that quantity (the audit's probe showed `position + open qty` counts an order the cancel then kills → −1), and key its attempt budget by the resolved **account number**, not the label (`:392-393` vs `:514-518` currently never increments).
6. **Session guard:** `execution/mirror_guard.py`, run-level (`expected_legs` recorded) plus per-leg where a leg loop exists. Calendar tri-state: open / closed / **unknown**. Unknown → proceed only if the offline ET arithmetic says the nominal session is open, and alert; never refuse a write on a clock blip. Abort = no further legs, non-zero, alert with the basket marker.
7. **Web:** `StrategyExplainer.tsx` carries the corrected claim with the deploy date; `ATTESTATION_INCEPTION` moves to that date.

## Acceptance criteria

- **AC1** WHEN a session closes THE SYSTEM SHALL have an `alpaca_order_id` on every trade of that session, except legs named in a **sent** digest. Check: `select t.id from trades t where t.executed_at >= :session_open_utc and t.executed_at < :session_close_utc and t.alpaca_order_id is null and not exists (select 1 from trade_broadcasts b where b.kind='mirror_alert' and b.status='sent' and jsonb_exists(b.meta->'trade_ids', t.id::text))` → no rows. Bounds come from `session_for(day)`, not `::date` (a UTC cast).
- **AC2** WHEN a TLT leg is written THE SYSTEM SHALL submit an order. Check: `select count(*) from trades where portfolio_id in (select id from portfolios where owner_id like 'sys-daily-tlt-close-%') and executed_at >= :deploy and alpaca_order_id is null` → `0`.
- **AC3** WHEN a leg is retried THE SYSTEM SHALL send at most three attempts, and each retry SHALL claim the receipt's own cid. Check: `select o.trade_id, max(o.attempts) from order_attestations o join trades t on t.id=o.trade_id where o.kind='trade' and t.executed_at >= :deploy group by 1 having max(o.attempts) > 3` → no rows. (No `-rN` assertion: `drain_pending_receipts` legitimately mints suffixed cids for EXPIRED/CANCELED receipts, and an ERROR there is expected; the retry-cid rule is pinned by `test_error_retry_claims_the_receipt_cid`.)
- **AC4** WHEN a writer runs outside the session with `MIRROR_SESSION_GUARD=enforce` THE SYSTEM SHALL write no further legs and exit non-zero. Check: frozen-clock test plus a 16:05 ET manual `picks-trade --action exit` → exit ≠ 0 and the session's trade count unchanged.
- **AC5** WHEN a lane has unmirrored legs THE SYSTEM SHALL have a **sent** digest per (owner, session, slot) naming them. Check: `select owner_id, count(*) filter (where status='sent') as sent, count(*) from trade_broadcasts where kind='mirror_alert' and executed_at::date = :session group by 1` → every row `sent = count`, and `AC1` yields no rows. A lane with unmirrored legs and no sent digest fails AC1, so the pair cannot both pass on a lost alert.
- **AC6** WHEN the flatten window closes THE SYSTEM SHALL leave both accounts with no positions. Check: venue `get_all_positions()` → `[]` for both accounts after 15:59 ET; `select count(*) from order_attestations where kind='flatten' and submitted_at::date = :session` > 0 on any day a position existed at 15:57. (No `ticker` column — the column is `symbol`.)
- **AC7** WHEN the fix runs THE SYSTEM SHALL never submit an order for a trade stamped before the deploy date, and never write `BACKFILLED`. Check: `select count(*) from order_attestations a join trades t on t.id=a.trade_id where a.submitted_at >= :deploy and t.executed_at < :deploy` → `0`; `select count(*) from trades where alpaca_status='BACKFILLED' and executed_at >= :deploy` → `0`.

## Red tests

Behavioural at HEAD (run against HEAD, not assumed):
- `execution/test_picks_mirror.py::test_short_entry_attests_inline` — 3 short legs, 0 orders at HEAD. Also asserts qty 1 and persisted status.
- `execution/test_daily_session_orders.py::test_tlt_exit_submits_receipt` — `NO_MIRROR` at HEAD. The existing `test_tlt_exit_fires_at_1550`, `test_tlt_entry_prices_the_live_quote_and_debits_cash`, `test_tlt_short_is_virtual_and_holds_no_position`, `test_short_leg_is_covered_and_marked_realized`, plus `execution/test_stock_picks_trading.py:119-120,219`, assert the reversed behaviour and change with this commit.
- `execution/test_daily_session_orders.py::test_short_exit_submits_receipt` — early return at HEAD.
- `tests/test_receipt_truth.py::test_sweep_retries_error_row` — 0 claims at HEAD; control with `NO_MIRROR` sends 1.
- `execution/test_mirror_guard.py::test_writer_writes_nothing_out_of_session` — `DID NOT RAISE` at HEAD; second case pins `log` mode.
- `tests/test_broker_receipt_book.py::test_submit_writes_a_receipt_row` — HEAD writes none.

New-feature tests (fail by absence at HEAD — labelled, not counted as behavioural reds): `test_digest_upserts_once_per_lane_session`, `test_error_retry_increments_attempts_and_alert_at_three`, `test_alert_sweep_names_post_cutoff_legs`.

## Non-goals

Full-notional mirroring; per-strategy accounts; broker→ledger drift reconciliation; retro-attestation of the 534 historical rows; `BACKFILLED`; next-open orders; Discord alerts; one alert per leg; retrying outside the session; editing an applied migration; changing the trade trigger, the 2-minute live window, or the pacer.

## Permitted paths

`apps/engine/execution/{attestation,alpaca_broker,receipt_book,daily_session_orders,daily_session_ledger,stock_picks_trading,daily_trading,sector_trading,system_shorts,sector_ledger,system_portfolios,portfolio,max_pain,mirror_guard}.py`; `apps/engine/trading/{runner,intraday_portfolio}.py`; `apps/engine/notifications/{relay,message}.py`; `apps/engine/audit/strategy_trust.py`; `apps/engine/scripts/{trade_watch,picks_close_check}.py`; `db/migrations/*` (new file only); colocated `test_*.py`; `apps/web/src/features/portfolios/components/StrategyExplainer.tsx`; `packages/db/database-types.ts` (regenerated).

## Red-line paths

Applied migrations (append only); `enqueue_trade_broadcasts` body; `apps/engine/tasks/*` entry points; `apps/engine/recipes/**`; `docker/archive/docker-compose.secondary.yml`; `.github/workflows/*` except one `env:` line per step.

## Verification

```
cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 -q
cd apps/engine && ./.venv/bin/python3 -m ruff check . && ./.venv/bin/python3 -m ruff format --check .
cd apps/engine && ./.venv/bin/python3 scripts/wiki_lint.py
pnpm biome check . && pnpm run typecheck && pnpm build:web
bash scripts/check_types_drift.sh
```

## Deploy (from the main checkout after merge)

`deploy_secondary.sh` refuses when `apps/engine/.env` is absent locally and present remotely (`:36-42`); the worktree has none, so deploy from the main checkout. Apply the migration → `docker/archive/deploy_secondary.sh cv-minipc@minipc` (edge PostgREST has `PGRST_DB_CHANNEL_ENABLED=false`; only the script's restart reloads its cache) → probe the **edge** with the service key: `curl -H "apikey: $KEY" "$EDGE/rest/v1/trade_broadcasts?select=kind,body&limit=1"` → 200, no `PGRST205` → rebuild `live-spy-trader` → `docker ps --filter name=market-bench-live-spy-trader --format '{{.Status}} {{.CreatedAt}}'` must move → `docker exec market-bench-live-spy-trader python3 -c "import execution.mirror_guard as g; print(g.require_session)"` imports.

## Rollback

`DELETE FROM trade_broadcasts WHERE kind='mirror_alert' AND status <> 'sent';` → `ALTER TABLE trade_broadcasts DROP COLUMN IF EXISTS kind, DROP COLUMN IF EXISTS body, DROP COLUMN IF EXISTS meta;` → set `MIRROR_SESSION_GUARD=log` (container) / push the workflow env. Leave `order_attestations.attempts` in place (harmless). Do **not** restore any transition function — HEAD's `20261202150000` body is the live one and already permits the writes.

## Rollout

Session 1 (`log`): receipts, retries, flatten, alerts live; review the guard's `would_refuse` lines. Session 2 (`enforce`): rebuild, then run AC1/AC5 after the close. Add the receipts heartbeat check to `trade_watch` (poll `/api/tape/health`, flag `receipts` missing/stale) in the same commit, or the loop can die silently.

## Changelog (v2 → v3)

- **State machine**: v2's premise was false — `20261202150000:33-41` already allows `NO_MIRROR → ERROR`; the migration item, its red test, and the wrong rollback target are removed.
- **Receipt-book completeness**: added the broker-level receipt write. v2 missed that direct `submit_market_order`/`submit_limit_order` callers never appear in `order_attestations`, so the sweep could still double-send for picks longs, SPY/TLT and intraday.
- **Retry cid**: retries now use the existing receipt's cid, so `-rN` ERROR rows are retryable; v2 rebuilt the base cid and would have stalled them.
- **Attempt cap**: `order_attestations.attempts` is incremented on the claim; v2 counted rows, which is always 1.
- **Flatten**: sizes from position + open orders (v2's 120 s exclusion under-counted a fresh receipt) and starts after the last permitted submit.
- **Alerts**: fired by the close sweep for *any* unmirrored leg (v2 only fired on exhaustion, so post-cutoff legs were never named); AC5/AC1 now require `status='sent'`.
- **Digest constraints**: synthetic ticker + `uuid5(NAMESPACE_URL, …)` + explicit `deliver_by` (live default is 2 minutes, not 6 h); content_key collision fixed.
- **AC6**: `symbol`, not `ticker`; the self-tripping 120 s assertion is replaced by position + flatten-row checks.
- **Guard**: run-level with `expected_legs`; tri-state calendar; unknown + nominal window proceeds and alerts.
- **Numbers**: 534/1,007 (53.0%) with no order id, all six statuses named.
- **Ops**: edge probe needs `apikey`; `trade_watch` gets the heartbeat check (v2 claimed it already polled); recipe-worker red is pre-existing.
- **Tests**: the state-machine red test and the fake that could not reproduce the trigger are gone; the picks tests that also assert `NO_MIRROR` are named; new-feature tests are labelled as such.

## Changelog (v3 → v4)

- **Broker receipt write**: `self._sb` is `None` on four of five construction paths, so the spec now mandates `self._sb or get_db_client()`; the row is claimed **before** `submit_order` and updated after (the cid is the lock); the payload omits `attempts`; local `DISABLED`/`REJECTED` refusals write a row so the alert sweep can name them.
- **Cid fix relocated**: the existing-receipt cid must be adopted in `attest_trade` before `:190` builds a new one; `existing_receipt` prefers a non-ERROR row and returns `attempts`; the claim carries `attempts + 1`.
- **AC3**: the `-rN` assertion is impossible while `drain_pending_receipts` mints suffixes; replaced by a per-trade `attempts` bound joined on the trade's deploy date.
- **AC1**: session bounds from `session_for`, not a UTC `::date` cast.
- **Flatten**: cancel-all → single re-read → submit that quantity; budget keyed by account number.
- **Docs**: three audit panels ran (v1, v2, v3); each verdict and every fix is recorded above.

## Implementation (this branch)

Implemented in `feat/mirror-every-trade`, uncommitted. Modules are split to keep the 800-LOC fitness ceiling: `execution/mirror_alerts.py` (digests), `execution/flatten.py` (close flatten), `execution/receipt_loop.py` (the 30 s loop), `execution/picks_mirror.py` (picks seams), `trading/qa_loop.py` (moved QA loop).

- Migration `db/migrations/20261213090000_mirror_alerts_and_attempts.sql` — **written, not applied.**
- Broker: refuses to submit without a receipt book; reads `existing_receipt` by `trade_id` first (two spellings of a portfolio build two cids); claims before submit and writes the answer after on every branch; adopts the venue order on a duplicate-cid 422 instead of burying a live fill under `ERROR`; payload omits `attempts`.
- `attest_trade` adopts the existing receipt's cid and heals a trade row the lane left `ERROR` after the venue accepted; `claim_receipt(replace=True)` carries `attempts + 1`; `_unattested_rows` adds the `ERROR` pass; `SUBMITTING` is never retried; `enqueue_mirror_alert` fires at the cap.
- A parked (`PENDING_OPEN`) receipt is a first attempt, not a retry: it reuses its own cid so the upsert rewrites the row, and any successful retry marks the row it replaces `SUPERSEDED` regardless of prior status.
- Picks: SHORT entries and all exits attest inline; TLT (and every COVER) starts the row bare and the broker writes the verdict; `max_pain` attests; `Portfolio.execute_trade` awaits. `_submit` no longer writes the trade row — that second writer could downgrade `SUBMITTED` to `SUBMITTING` or `ERROR`.
- Guard: run-level in picks, plus per-leg in the daily-session enter/exit paths; `MIRROR_SESSION_GUARD` defaults to `log`.
- Alerts are session-bounded (a pending digest from another session cannot absorb today's legs); relay renders their bodies; `trade_watch` drops the deleted recipe-worker and counts `Receipt loop failed`; `ATTESTATION_INCEPTION` → 2026-12-14; copy updated.
- The daemon gather keeps its original semantics (no `return_exceptions`); each loop owns its per-tick `try/except`, so the receipt loop cannot take its siblings down.
- Engine suite: **3,253 passed, 1 failed** — `tests/test_compile_how_it_works.py::test_actual_pipeline_markdown`, which fails identically on `main` (pre-existing `pipeline.md` icon drift). Ruff check + format clean; biome clean on the changed TSX; `apps/web` `tsc --noEmit` clean; `pnpm build:web` clean (42 assets verified).
- Not run: `check_types_drift.sh` (needs the migration applied; `packages/database/database-types.ts` is stale until then); the AC queries (they need a live session).
- Sector legs still rely on the receipt loop rather than inline attestation; they already re-attest through `sector_ledger.py:162-172`.
- Cold-review deltas after v4: `existing_receipt` lost its `.limit(1)` (the ERROR preference was dead code); broker book refusal, trade-id lookup and duplicate-cid adoption added; parked-receipt cid and supersede fixed; digest session bound; per-leg guard; `_submit` double-write removed; six mutation-proof tests added. Line refs in the sections above were taken at v4 and have since shifted — the code is the truth.

## Open

- Copy wording for the rejection case (decision 10).
- Whether `market_open_check` should hard-fail on zero trades during a session (proposed).
- Historical `ERROR`/`REJECTED`/`SKIPPED_NO_POSITION` rows stay as history.
