# SPEC — attestation-shorts

## Objective

Stop reconstructing missed trades, make short legs first-class, and turn the Alpaca paper
account into a **receipt book**: one 1-share order per live ledger trade, so an outside
party can verify each trade by venue order id without ever trusting our database for
position size.

## Locked decisions

- **No backfilling.** `portfolio_auditor` keeps detection, loses every mutating path.
  `BACKFILLED` becomes historical-only; no new row may carry it.
- **All trades live.** A missed leg retries at market (session close, max 3 attempts),
  never at a reconstructed bar price. Daily-SPY / weekly-sector / daily-picks move off
  GitHub cron into the worker's slot loop.
- **Per-trade evidence, not per-sign.** Every ledger trade submits exactly one 1-share
  order; the venue's net position drifts within a session and is flattened at **15:50 ET**,
  ten minutes before the bell, so the flatten orders fill in the same session instead of
  queueing overnight.
  Consequence accepted: a short is a *sell order* at the venue, not a held position.
- **Recipes may short.** Negative shares in `paper_positions`; `SHORT_NOT_ALLOWED` retired.
  Sys-* keep the `trades`-row model (two models, unification deferred).
- **Evidence chain:** `trade row (real qty) → client_order_id → venue order (qty 1) →
  venue fill activity`. Size is never attested; the copy must not imply it is.

## Slices and mechanical acceptance criteria

### A. Migration `20261202100000_order_attestations.sql`
- WHEN applied, `public.order_attestations` SHALL exist with: `id`, `trade_id` (nullable,
  FK `trades(id)` ON DELETE SET NULL), `client_order_id` UNIQUE NOT NULL, `venue`
  DEFAULT `'alpaca'`, `venue_account`, `order_id`, `activity_id` UNIQUE, `symbol`, `side`,
  `ledger_signal`, `attest_qty`, `filled_qty`, `filled_price`, `status`, `kind`
  CHECK IN (`trade`,`flatten`), `submitted_at`, `filled_at`, `refreshed_at`, `raw` JSONB.
- WHEN anon reads `order_attestations` the request SHALL succeed; WHEN anon writes it
  SHALL 401/403 (service_role only).
- WHEN applied, `recipe_execution_queue` SHALL gain `slot_key TEXT` and
  `attempt SMALLINT DEFAULT 1`, plus unique partial index on `(recipe_id, slot_key)`
  WHERE `mode='live_turn' AND slot_key IS NOT NULL`.
- WHEN a flatten row exists its `trade_id` SHALL be NULL and `kind='flatten'`.

### B. Attestation writer — `apps/engine/execution/attestation.py`
- WHEN any live trade commits, THE SYSTEM SHALL submit exactly one market order of
  `qty=1` on the trade's side and write `alpaca_status`, `alpaca_order_id`,
  `alpaca_submitted_at` onto the trade row (recipes: onto the `paper_positions` /
  `paper_trades` entry) and upsert an `order_attestations` row.
- `client_order_id` SHALL be `{lane}__{ticker}__{signal}__{trade_id}` and SHALL be
  asserted `<= 128` chars before submit (verified: the venue accepts 128, and live ids
  already run to 81 characters — `sys-daily-spy-MiniMax-M3.1-Flash__SPY__SELL__<uuid>`).
- WHEN the broker rejects, status SHALL be `REJECTED` and `alpaca_note` SHALL carry the
  reason; WHEN it errors/times out, `ERROR` + reason. The ledger write SHALL NOT be rolled
  back in either case.
- WHEN `ALPACA_ENABLED` is false, status SHALL be `DISABLED` and no `TradingClient` SHALL
  be constructed.
- WHEN two lanes trade the same ticker in one session, each SHALL get its own order
  (no ticket-level dedupe). The old `guard_sells` / `_alpaca_held` cap SHALL be gone.

### C. Flatten (15:50 ET)
- WHEN the loop observes `15:50 <= now < close` and today's flatten rows do not exist,
  THE SYSTEM SHALL submit one opposing market order per non-zero venue position, tag it
  `flatten__{ticker}__{YYYYMMDD}`, `kind='flatten'`, and record it.
- WHEN positions remain at 15:58 ET, it SHALL submit one more attempt for the residuals.
- WHEN the loop ticks again in the same session, it SHALL NOT submit a second flatten.
- Flatten orders submitted after the close SHALL be refused locally, because a DAY market
  order there is accepted by the venue and fills at the next open (silent overnight drift).
- The first run after deploy SHALL be the cutover: the 60 full-size longs go to zero.

### D. Reconciler + endpoint
- WHEN the 300 s maintenance loop runs, it SHALL refresh `order_attestations` from
  `GET /v2/orders` and `GET /v2/account/activities?activity_types=FILL`, joining on
  `order_id` (activities carry no `client_order_id`).
- The public surface SHALL be two PostgREST views, because this TanStack Router version
  cannot type a raw `server.handlers` route (`tsc` rejects `server` on a file route):
  `GET /rest/v1/attestation_feed?day=gte.<from>&day=lte.<to>` (venue receipts) and
  `GET /rest/v1/attestation_coverage_daily?day=gte.<from>&day=lte.<to>`
  (`{day, trades, verified, not_sent, unattested, verified_pct}`). Both are
  `security_invoker` views granted to `anon`, so the caller brings no key of ours and
  hosts nothing. Neither reads Alpaca live.
- The 15-min `sync-alpaca.yml` cron SHALL remain as backstop.

### E. Live retries, no reconstruction
- `portfolio_auditor` SHALL report anomalies and SHALL NOT delete, insert, or update any
  row; `--fix` SHALL be removed from the CLI and from `audit.yml`.
- WHEN a `live_turn` job fails, the worker SHALL requeue it with `attempt+1` while
  `attempt < 3` and the session is open; WHEN it succeeds on a later attempt the ledger
  entry SHALL record `attempt > 1`.
- WHEN the daemon restarts inside a slot window, the `(recipe_id, slot_key)` index SHALL
  prevent a second turn for that slot.
- WHEN the session closes with a leg unexecuted, its `status` SHALL stay `pending`/`failed`
  — never a synthetic trade.

### F. Recipe shorts
- WHEN a recipe emits `SHORT` (or `SELL` on a flat ticker), `paper_engine` SHALL open a
  negative-share position, credit proceeds to `paper_cash`, and record no
  `SHORT_NOT_ALLOWED` skip; WHEN `COVER` arrives it SHALL close that leg.
- Equity, drawdown and `paper_equity_curve` SHALL be computed from signed market value.
- `_process_exits` SHALL run before entries (unchanged) so freed cash stays reusable.

### G. Web
- WHEN a trade has `alpaca_order_id`, `TradesTable` SHALL render the status badge as a
  link to that order and the three states VERIFIED / NOT-SENT / UNATTESTED SHALL be
  distinguishable; `BACKFILLED` SHALL keep its non-link badge.
- `StrategyExplainer.tsx` audit pillar SHALL read: every trade carries a venue order id;
  shorts are sell orders at the venue.

## Permitted paths
- `supabase/migrations/20261202100000_order_attestations.sql` (new)
- `apps/engine/execution/attestation.py` (new), `alpaca_broker.py`, `portfolio.py`,
  `daily_trading.py`, `daily_live_trading.py`, `daily_bond_trading.py`, `sector_trading.py`,
  `stock_picks_trading.py`, `system_portfolios.py`
- `apps/engine/recipes/alpaca_mirror.py`, `portfolio_engine.py`, `push_runner.py`,
  `runner.py`, `worker.py`, plus colocated `test_*.py`
- `apps/engine/audit/portfolio_auditor.py`, `apps/engine/scripts/sync_alpaca_orders.py`,
  `apps/engine/main.py`, `apps/engine/cli/*`
- `apps/web/src/routes/api/attestation.ts` (new),
  `apps/web/src/features/portfolios/components/{TradesTable,StrategyExplainer}.tsx`,
  `apps/web/src/features/portfolios/api/fetch-portfolios.ts`
- `.github/workflows/audit.yml`, `sector-trade.yml`; `apps/engine/tests/test_workflow_schedule.py`

## Red lines (do NOT touch here)
- No second broker/venue, no read-only key handover, no hash chain / Merkle anchoring.
- No per-strategy or per-lane Alpaca accounts; no paper-account reset or re-key.
- No change to `trades` money math (`quantity`/`price`/`total_cost`), Decimal paths, or
  the `alpaca_status` CHECK/trigger semantics.
- No price-audit (`audit_trade_prices.py`) changes; no `market_data_cache` schema work.
- No new Python or npm dependency.

## Verification
- `./apps/engine/.venv/bin/ruff check apps/engine/`
- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 -q`
- `pnpm biome check && pnpm --filter web typecheck && pnpm test --filter web`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
- Live: `curl -s 'https://benchify.dev/rest/v1/order_attestations?select=id,kind,status&limit=3'`
- Live: `curl -s 'https://benchify.dev/api/attestation?from=2026-12-02&to=2026-12-02' | jq .coverage`
- Container: copy a `.scratch/verify_attestation.py` probe into `market-bench-recipe-worker` and run it (never inline `-c`, see `.agents/rules/python-execution.md`); it should import `execution.attestation` and print the client_order_id length assertion.

## Implementation notes (decisions taken while building)

- **Sector rebalance legs attest by read-back, not by changing the RPC.**
  `execute_sector_rebalance` inserts its legs with `NO_MIRROR` inside SQL and returns
  them without ids; the caller reads the still-`NO_MIRROR` rows for that portfolio and
  session back and attests each by its own trade id (`_attest_rebalance_legs`). That is
  idempotent by construction and avoids a migration on an already-applied function.
- **Retry lives in `worker._record_job_failure`.** `slot_key` is stamped at enqueue;
  a failed `live_turn` whose slot is set, whose session is open and whose `attempt < 3`
  is reset to `pending` with `attempt + 1` and `started_at`/`completed_at` cleared.
  Turbo turns carry no slot key and are never retried (nothing would make them idempotent).
- **`alpaca_audit.py` no longer reconciles positions.** It reports ledger equity/cash,
  trade matching and slippage; `alpaca_reconstructed_*`/`equity_delta` return `None` and
  the report prints "venue comparison retired (receipt book)".
- **Public surface is PostgREST views** (`attestation_feed`,
  `attestation_coverage_daily`), because this TanStack Router version cannot type a raw
  `server.handlers` route.

## Deploy order
1. Migration on primary → 2. `./docker/archive/deploy_secondary.sh cv-minipc@minipc` →
3. probe `GET /rest/v1/order_attestations?limit=1` for 200/no `PGRST205` →
4. rebuild `recipe-worker` + `live-spy-trader` → 5. web deploy → 6. first 15:50 ET flatten,
then verify 60 positions → 0 and one `flatten` row per ticker.

## Non-goals (recorded, do not reopen)
Second venue (IBKR/Tradier/TradeStation), hash-chain attestation, CSV bundles, read-only
keys, per-lane accounts, position-size attestation, broker→ledger drift reconciliation,
retro-attesting the 439 `NO_MIRROR` / 28 `BACKFILLED` rows (DB trigger makes them terminal),
unifying the two short-storage models.
