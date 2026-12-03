# SPEC — max-pain-history

## Objective

Persist what the `sys-max-pain` strategy actually computed on every tick: the strike, the
spot, the discount, the guard that fired, the Jev verdict, and the open-interest chain the
strike was derived from — so "why didn't it trade on Nov 30" and "what was the 0DTE strike
at 09:39" are one query, not an inference.

Motivating case (already lost): on 2026-11-27 QQQ entered at 641.644 and exited at
643.9356 = 644.00 × (1 − 1bp). The pin that morning was **$644**, not the $650 the report
claimed — 650 is the 2026-12-04 expiry's value in `options_data_cache`. Nothing in the
database could settle that; the only surviving evidence was a container log that has since
been recreated.

## Locked decisions

- **Append-only, no backfill.** History starts at the first tick after deploy. Expired
  expiries cannot be reconstructed (Alpaca no longer serves their OI), and retro-fitting
  numbers is not audit-grade.
- **Two tables, two jobs.** `max_pain_snapshots` is the per-tick decision log (small rows,
  high volume); `max_pain_chains` is the immutable per-expiry input (one row per ticker
  per expiry, holding the OI-by-strike map the strike came from).
- **The chain must re-derive the strike.** Feeding the stored `oi_by_strike` back through
  `calculate_max_pain` (rebuilt as `{"details": {"strike_price", "contract_type"},
  "open_interest"}` rows) has to reproduce the stored `strike` exactly; a test asserts it
  on a captured fixture.
- **History never blocks trading.** Every write is best-effort: exceptions are logged with
  `logger.exception` and swallowed, exactly like the existing `portfolio_performance`
  upsert. No history row and no trade is ever rolled back because the other failed.
- **No schema change to any existing table.** `portfolio_performance`, `trades`,
  `options_data_cache` are untouched.
- **ET session date, second key.** `session_date` and `tick_key` are derived from
  `America/New_York`, never from UTC `now()`. `tick_key` is second-resolution so an
  immediate retry of the same tick is deduped while two genuine runs in one minute both
  survive.

## Slices and mechanical acceptance criteria

### A. Migration `supabase/migrations/20261203120000_max_pain_history.sql`

```sql
CREATE TABLE IF NOT EXISTS public.max_pain_chains (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticker             TEXT NOT NULL,
    expiration         DATE NOT NULL,
    strike             NUMERIC(12,4) NOT NULL,
    open_interest_date DATE,
    n_strikes          SMALLINT NOT NULL,
    n_contracts        SMALLINT NOT NULL,
    source             TEXT NOT NULL DEFAULT 'alpaca_open_interest',
    oi_by_strike       JSONB NOT NULL,   -- {"644.0": {"c": 1234, "p": 5678}, ...}
    captured_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (ticker, expiration)
);

CREATE TABLE IF NOT EXISTS public.max_pain_snapshots (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    portfolio_id     UUID NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
    session_date     DATE NOT NULL,
    tick_key         TEXT NOT NULL,      -- 'YYYY-MM-DDTHH:MM:SS' in ET
    captured_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    ticker           TEXT NOT NULL,
    phase            TEXT NOT NULL CHECK (phase IN ('screen','hold')),
    outcome          TEXT NOT NULL CHECK (outcome IN (
        'entered','entry_failed','skip_no_order','skip_discount','skip_not_0dte',
        'skip_no_chain','skip_no_strike','skip_no_spot','skip_already_entered','skip_jev',
        'holding_keep','holding_exit')),
    skip_reason      TEXT,
    expiration       DATE,
    strike           NUMERIC(12,4),
    spot             NUMERIC(12,4),
    discount_pct     NUMERIC(7,4),
    oi_date          DATE,
    oi_age_days      SMALLINT,
    n_strikes        SMALLINT,
    n_contracts      SMALLINT,
    put_call_oi_ratio NUMERIC(10,4),
    source           TEXT,
    jev_choice       TEXT,
    jev_confidence   NUMERIC(5,2),
    should_exit      BOOLEAN,
    exit_reason      TEXT,
    entry_price      NUMERIC(12,4),
    trade_id         UUID REFERENCES public.trades(id) ON DELETE SET NULL,
    UNIQUE (portfolio_id, ticker, phase, tick_key)
);
```

- WHEN applied, both tables SHALL exist with RLS enabled and a `SELECT`-only policy for
  `anon`/`authenticated`; no INSERT/UPDATE/DELETE policy (service role writes).
- Both SHALL carry explicit `GRANT SELECT ... TO anon, authenticated` (satisfies
  `apps/engine/tests/test_migration_grants.py`).
- Both SHALL grant `SELECT, INSERT, UPDATE` to `service_role` — the engine connects
  through PostgREST as `service_role`, and a fresh table grants it nothing (the exact
  42501 failure that made `order_attestations` read-only until
  `20261202120000_grant_order_attestations_service_role.sql`). The writer upserts with
  `return=representation`, so SELECT is required for the write too.
- The migration SHALL end with `NOTIFY pgrst, 'reload schema'` so the primary's PostgREST
  cache sees the tables on the first tick.
- Indexes: `(portfolio_id, session_date, captured_at DESC)` and `(ticker, session_date)`
  on `max_pain_snapshots`.

### B. Chain capture — `apps/engine/execution/providers/alpaca_max_pain.py`

- WHEN `get_verified_max_pain` succeeds, its return dict SHALL additionally carry
  `oi_by_strike`: `{str(strike): {"c": <call_oi>, "p": <put_oi>}}`, only strikes with
  OI > 0, call and put summed separately.
- WHEN the chain is thin, stale, unavailable, or credentials are missing, it SHALL keep
  returning `None` (unchanged contract) — no partial row.
- Existing keys and callers SHALL be unchanged.

### C. Writer — `apps/engine/execution/max_pain_history.py` (new)

- `record_max_pain_history(client, *, portfolio_id, session_date, captured_at, attempts) -> int`
  SHALL write the tick in one call: one `max_pain_chains` upsert on
  `(ticker, expiration)` with `ON CONFLICT DO NOTHING` (first capture of an expiry wins),
  then one bulk `max_pain_snapshots` upsert on
  `(portfolio_id, ticker, phase, tick_key)` with `ON CONFLICT DO NOTHING`. A duplicate
  tick SHALL NOT raise and SHALL NOT create a second row. It returns the snapshot row
  count written.
- `build_attempt(ticker, phase, outcome, metrics, *, skip_reason, spot, discount_pct, **extra) -> dict`
  SHALL build one attempt from the verified-snapshot dict, so the caller never renames
  provider fields (`max_pain` → `strike`, `open_interest_date` → `oi_date`).
- `tick_key(now_et) -> str` SHALL return `%Y-%m-%dT%H:%M:%S` in `America/New_York`.
- Each snapshot row SHALL carry an explicit `captured_at` (the tick start, ISO-8601), so
  the column never disagrees with `tick_key` when the insert lands in a later second.
- WHEN the Supabase client is `None`, the writer SHALL return 0 silently.
- WHEN the insert fails, the error SHALL be logged with `logger.exception` and SHALL NOT
  propagate.

### D. Wiring — `apps/engine/tasks/max_pain_task.py`

- `_screen_single_candidate` SHALL append exactly one attempt dict for every ticker it
  examines, on every exit path, with the matching `outcome`: `skip_no_chain`,
  `skip_no_strike`, `skip_not_0dte`, `skip_no_spot`, `skip_discount`, `skip_jev`,
  `entered`.
- The `has_entered_today` branch SHALL append `skip_already_entered`.
- `_evaluate_max_pain_holdings` SHALL append one `phase='hold'` attempt per open position
  with `should_exit`, `exit_reason`, `entry_price`, and the same strike/spot fields.
- Attempts SHALL carry: ticker, phase, outcome, skip_reason, expiration, strike, spot,
  discount_pct, oi_date, oi_age_days, n_strikes, n_contracts, put_call_oi_ratio, source,
  jev_choice, jev_confidence, should_exit, exit_reason, entry_price.
- `evaluate_candidate_with_jev`'s `choice` SHALL reach the attempt (today only
  `confidence` is kept on `cand_data`).
- WHEN `dry_run` is true, no row SHALL be written.
- WHEN a qualified candidate is not allocated by
  `compute_max_pain_rebalance_orders` (no open slot, no deployable cash, or a sub-one-share
  sizing), its attempt SHALL be recorded as `skip_no_order`, never as `entered`.
- WHEN a BUY/SELL executes, its `execute_trade` return UUID SHALL be stamped onto the
  matching `entered`/`holding_exit` attempt as `trade_id` before the insert.
- WHEN a qualified entry's `execute_trade` returns no id, the attempt SHALL be recorded as
  `entry_failed` (a `holding_exit` keeps its outcome; the failed exit is visible as a
  NULL `trade_id`).
- The single insert SHALL happen at the end of the tick, before the
  `portfolio_performance` upsert, wrapped so it cannot abort the task.

### E. Tests (hermetic, zero sockets, zero sleeps)

`apps/engine/tests/test_max_pain_history.py` (new):

- `tick_key` is ET-derived: `2026-12-03 14:33:11Z` → `2026-12-03T09:33:11`.
- One payload per tick and one chain row per `(ticker, expiration)`, deduped across attempts.
- The insert kwargs carry the conflict target and `ignore_duplicates`.
- A client that raises is logged and swallowed (no exception escapes).
- A `None` client is a silent no-op.
- `oi_by_strike` compacted from a fixture re-derives the stored strike via
  `calculate_max_pain`.

`apps/engine/tests/test_max_pain_task.py` (extend):

- every screen outcome is exercised: `skip_no_chain`, `skip_no_strike`, `skip_no_spot`,
  `skip_not_0dte`, `skip_discount`, `skip_jev`, `skip_already_entered`, `entered`,
  `skip_no_order` (qualified but unallocated) and `entry_failed` (no ledger trade).
- a held position emits `phase='hold'` with the exit reason; a pin touch emits
  `holding_exit` and a healthy hold emits `holding_keep`.
- `dry_run=True` writes nothing.
- the history writer raising does not change the task's return value.

## Permitted paths

- `supabase/migrations/20261203120000_max_pain_history.sql` (new)
- `apps/engine/execution/max_pain_history.py` (new)
- `apps/engine/execution/providers/alpaca_max_pain.py`
- `apps/engine/tasks/max_pain_task.py`
- `apps/engine/tests/test_max_pain_history.py` (new), `apps/engine/tests/test_max_pain_task.py`
- `wiki/entities/max-pain-pinning.md`, `wiki/concepts/max-pain-data-sources.md`

## Red lines (do NOT touch here)

- No change to the entry gate, discount formula, target proximity, stop loss, sizing,
  Jev thresholds, or `has_entered_today` semantics.
- No backfill, no reconstruction of past strikes, no mutation of `trades` or
  `portfolio_performance`.
- No web surface, no new view, no new dependency.
- No retention job, partitioning, or `options_data_cache` changes.

## Verification

- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
- `./.agents/skills/verify/scripts/verify.sh --engine`
- Live: `curl -s 'https://benchify-archive-db.clvg.uk/rest/v1/max_pain_snapshots?select=ticker,outcome,captured_at&limit=3'` → 200, no `PGRST205`
- Live: `curl -s 'https://benchify-archive-db.clvg.uk/rest/v1/max_pain_chains?select=ticker,expiration,strike&limit=3'` → 200, strikes non-null
- After the first tick: `select ticker, outcome, strike, spot, discount_pct from max_pain_snapshots where session_date = current_date order by captured_at desc` → 2 rows per tick, values matching the `Max Pain skip ...` log line for the same minute.

## Deploy order

1. Migration on primary (RLS + grants in the same file).
2. `./docker/archive/deploy_secondary.sh cv-minipc@192.168.88.7` — the replica does not
   forward `NOTIFY pgrst`, so PostgREST must be restarted or every read 500s with PGRST205.
3. Probe both endpoints for 200 / zero `PGRST205`.
4. Rebuild the daemon — **the trader image bakes the source** (no bind mounts):
   `docker compose -f docker-compose.secondary.yml up -d --build live-spy-trader` on the MiniPC.
5. Verify on the next 09:3x tick that both tables have today's rows.

Rollback: `DROP TABLE public.max_pain_snapshots, public.max_pain_chains;`. The writer logs
and swallows the resulting error, so trading is unaffected.

## Non-goals (recorded, do not reopen)

Web page or API for the history, per-strike OI for every tick (only per expiry), alerts on
strike drift, backfill, `options_data_cache` consolidation, retention policy.
