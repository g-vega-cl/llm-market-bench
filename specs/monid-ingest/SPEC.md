# SPEC: Monid free-tier ingestion lane (v5 — implemented)

## Objective

Add a fourth news source to the intraday engine that pulls net-new, non-wire coverage — institutional commentary, central-bank and academic research, non-US macro prints, and bot-walled article bodies — from Monid's `$0` endpoints, triggered by the existing 1800s news-synthesis loop so the fresh items land in the same intelligence brief. Each cycle it searches themed queries, atomically reserves the URLs it has not seen, fetches only those, and hands the survivors to the **live** persistence path (`trading/intraday_news_store.py::persist_intraday_news`) for Jev vetting and upsert. Spend is structurally impossible: a literal allowlist of `$0` endpoints, a fail-closed cost assertion, and a halt flag in a dedicated lane-state table.

## Prior Art

- `wiki/sources/data-flow-source.md` — 6-phase lifecycle; idempotency via `source_id` (meta) and `chunk_hash` (content).
- `apps/engine/trading/intraday_news_store.py` — the persistence path the daemon actually runs.
- `apps/engine/analysis/research_ingest.py:287-314` — the repo's proven ignore-duplicates upsert helper.
- `apps/engine/trading/runner.py` — the MiniPC daemon and its seven loops.
- `specs/trade-broadcast/SPEC.md` — format precedent.

## Verified Facts

Checked in this session on `main` @ `177f2161` and re-checked against the worktree after each audit round.

1. **Seven concurrent loops**, `trading/runner.py:588` (`run_loop`), `asyncio.gather` at `:686`. The news-synthesis task is created at `:654`; its interval defaults to `1800` at `runner.py:379` (`:380` is the `broadcaster` parameter).
2. **`synthesize_recent_news` (`runner.py:266`) only reads**: `:283-289` (`MARKET_MOVING`, limit 15, `order event_timestamp desc`) and `:298-303` (research claims, limit 5), one write to `market_feeling.news_summary` (`:367`). It ingests nothing, so the lane must ingest **before** it inside `run_news_synthesis_worker_loop` (`:375`).
3. **Two vetting paths exist, and the daemon's live one is not the `[:10]` one.**
   - **Live:** `live_intraday_agent.py:567` `_collect_and_persist_news` → `aggregate_intraday_news(limit_per_source=5)` → `persist_intraday_news` (`intraday_news_store.py:52`), wrapped in `asyncio.wait_for(..., news_stage_timeout_seconds)` (`:581`). It vets every fresh item (`:101-118`), hash-checks (`:86-87`), Jaccard-dedupes against the last 500 headlines in 24h (`:90-93`), pins scheduled macro releases (`:111-116`), upserts (`:141`). Kill switch `INTRADAY_NEWS_JEV_VETTING` (`:132-134`).
   - **Tool/pipeline:** `analysis/intraday_news.py:308` `sync_intraday_market_news`, 900s cooldown (`:25`, `:318`), `new_candidates[:10]` at `:359`, reached from the LLM tool (`:375`) and `pipeline/runner.py:98-128`.
4. **The 300s agent turn cannot host this lane**: 288 cycles × 10 URLs = 2,880 against a 1,000/day cap. The 1800s loop (48 cycles) is the only site where 10 URLs/cycle fits.
5. **`persist_intraday_news` item contract** (`intraday_news_store.py:66-82`): `headline`, `summary`, `source`, `url`, `tickers`, `published_at`, optional `source_id_hash`. Jev sees `context = summary[:200]` (`:105`). It validates exactly one field — `headline` (`:67-69`); an unparseable date reaches `event_timestamp` and the resulting `22P02` kills the **whole batch**, which `_upsert` swallows (`:143-145`) and reports as `0`.
6. **`generate_source_id_hash`** hashes `headline|source|timestamp` (`analysis/intraday_news_aggregator.py`, re-exported at `intraday_news_store.py:14`; a duplicate definition exists at `analysis/intraday_news.py:49`). Wire sources stamp the **publisher's** time (Alpaca `:157-159`, Polygon `:213-215`), so a re-fetched wire article hashes identically and is blocked at `:86-87`. The re-hash failure is specific to relative/absent dates — i.e. Monid. Note the wire adapters also fall back to `datetime.now(UTC)` when the date is absent (`:150`, `:208`), so the absent-date hazard already exists on that path.
7. **`canonical_url()` exists**: `analysis/research_ingest.py:84-97` — forces `https`, lowercases the host, drops `utm_*/fbclid/gclid/ref/ref_src/igshid` (`:47`), sorts params, drops the fragment, strips a trailing slash. Path case is not folded.
8. **Reserve-before-fetch is supported by the installed client.** `postgrest 2.27.3`: `upsert(..., on_conflict=…, ignore_duplicates=True, returning="representation")` emits `Prefer: return=representation, resolution=ignore-duplicates`, i.e. `INSERT … ON CONFLICT DO NOTHING RETURNING`. The repo already relies on that and documents it at `research_ingest.py:306-308` ("ignore-duplicates upserts only return the rows they actually inserted"), with a live call at `:377` and another at `execution/max_pain_history.py:151`. `.insert()` must **not** be used: it sends no `resolution=` preference, so one duplicate aborts the whole multi-row statement with `23505`.
9. **Bulk upsert sends explicit NULLs.** For list payloads the client adds `?columns=<union of keys>` and PostgREST inserts `NULL` for keys absent from a row, overriding `DEFAULT now()` — so every row in a reserve batch must carry the same keys, or the call must pass `default_to_null=False`.
10. **Trader image cannot run the vendor CLI**: `docker/archive/Dockerfile.trader:1` `FROM python:3.13-slim`, adding only `curl` and `ca-certificates` (`:5-8`); the CLI is a bundled Node binary (`engines.node >= 20`).
11. **No compose edit for the credential**: `live-spy-trader` (`docker/archive/docker-compose.secondary.yml:111`) loads `env_file: - ../../apps/engine/.env` (`:121-122`). `apps/engine/.env.example` exists (3,037 B) with no Monid entries; `apps/engine/.env` is gitignored and absent from worktrees, which is why `deploy_secondary.sh:36-42` refuses to deploy from one.
12. **The repo's key pattern** is a module constant: `core/config.py:167` `FMP_API_KEY = os.getenv("FMP_API_KEY")`, consumed as an import (`ingest/insider_fetchers.py:12`); `conftest.py:13-28` injects dummy keys via env before import.
13. **Table contract**: `supabase/migrations/20261005140000_create_intraday_market_news.sql` — `source_id_hash TEXT UNIQUE NOT NULL` (`:12`), `jev_choice TEXT NOT NULL DEFAULT 'MARKET_MOVING'` (`:10`), `jev_confidence NUMERIC(5,2) NOT NULL` (`:11`), RLS (`:20`), public `SELECT` (`:23-24`), service-role full (`:27-29`), grants (`:31-32`); `summary TEXT` unconstrained (`:5`).
14. **Migration gates**: `apps/engine/tests/test_migration_grants.py` requires the literal `GRANT ` in the file (`:23-40`), `ALTER TABLE … ENABLE ROW LEVEL SECURITY` **in the same file** (`:127-157`), and at least one `CREATE POLICY <name> ON <table>` with the name on the same line as `ON` (`:85-124`, regex `:110-114`), plus no `auth.users` FK (`:160-197`). `notify pgrst, 'reload schema'` is the repo precedent (`20261130200000_research_ingest.sql:71`).
15. **There is no migration runner**: no `supabase` CLI on the host, no `supabase_migrations.schema_migrations` relation in the archive DB, and no script under `scripts/` or `docker/` that applies `supabase/migrations/*.sql`. Applying a migration is a manual `psql` step.
16. **There is no `psql` binary on this workstation and no `SUPABASE_DB_URL` variable anywhere in the repo.** The documented read path is `docker exec market-bench-archive-db psql -U postgres -d market_bench_archive -c "…"` (the idiom already used in `wiki/entities/research-lane.md:103`, `docker/archive/bootstrap_replica.sh:49`, `scripts/backup_dump.sh:163`), with `ssh cv-minipc@minipc` as the remote equivalent.
17. **The public surface**: the Today page's live query is `apps/web/src/features/today/api/fetch-today-data.ts:281-286` — `select('*')`, `.gte('event_timestamp', startOfDay)`, `order desc`, `limit(50)`, **no `jev_choice` predicate**. `IntradayNewsWire.tsx:13-14` then splits it client-side: `!== 'NOISE'` renders under "Catalysts" (the default tab) and `=== 'NOISE'` under a separate "Filtered Noise" tab (`:65`). `fetch-intraday-news.ts:10-16` is an equivalent query with **no consumer** (only a barrel re-export at `features/today/index.ts:11`).
18. **Health surface**: `tape_stream.py:47-52` per-lane dict (`last_ok_at / last_error_at / consecutive_failures / last_error_type`; the type is the exception class name only, `:45-51`). `record_loop_ok` rebuilds the entry with `consecutive_failures: 0` and drops the error type (`:33-42`). `is_loop_stale` is `age > max(2×interval, interval+60)` (`:71`) — 3,600 s for an 1800 s lane. Keys are free-form (`:28`, `:42`) and serialised wholesale at `:309`, so a new key needs no wiring. `has_failures` is a **global OR** over all entries (`:300-303`), and nothing outside `tape_stream.py` and its tests reads `/api/tape/health`.
19. **Budget**: fetches 1,000 URLs/day, 150/min, **max 10 URLs per call**; searches 500/hour (the 30/min figure is a burst limit that does not bind). Per workspace, shared with interactive use.
20. **Cadence arithmetic at 1800s**: 48 cycles × 10 URLs = **480/day** against a 1,000 cap. The cap is a ceiling, not a quota.
21. **Novelty is temporal**: 12 themed queries → 120 items → **117 unique URLs (2.5% within-batch duplication)**, 78 publishers.
22. **Publisher dates arrive in three shapes**: ISO (`2026-12-07T15:39:00Z`), relative (`10 hours ago`), and empty. `event_timestamp` is `NOT NULL` and is the sort key for both synthesis (`runner.py:287`) and the Today query (`fetch-today-data.ts:285`).
23. **Extraction measured**: 9 URLs, one call, 8 bodies — SEC EDGAR 5,649 chars, Yahoo 4,624, MarketBeat 8,016, ING 7,463, BIS 45,722, NBER 2,455, TradingEconomics 1,026, BlackRock PDF 30,007. Failures are per-URL (`errors[]`, e.g. SSRN `bot_blocked`) while the batch returns 200. JS-only pages degrade to navigation text (Kalshi 947 chars).
24. **Logs and balance**: `core/config.py:23` `logging.basicConfig` → **stderr** only, so Docker `json-file` with no `max-size`, and `deploy_secondary.sh:121` recreates the container, discarding its log. Wallet balance `$1.00`; a debit is a guard failure.
25. **Test harness constraints**: neither `respx` nor `pytest-httpx` is installed, and `conftest.py:53-71` blocks every non-loopback socket session-wide — HTTP fakes must use `httpx.MockTransport`. A `MagicMock` Supabase client is insufficient for AC7, because the store chains two different select shapes (`:86-93`).
26. **The request body shape is `input.queryParams` / `input.body`** (probed live against `POST /v1/run`): a bare `input.query` returns `400 VALIDATION_FAILED` whose message names the correct field. `POST /v1/run` takes `{provider, endpoint, input}`; `202` means poll `GET /v1/runs/{runId}` until a terminal status, and any other status is the completed run.
27. **A synchronous `$0` response carries no `cost` key at all** (probed live): the keys are `price.amount.value = 0`, `billing.reportedCost.value = 0` in micro-dollars, `billedUnits`, `providerResponse.httpStatus`, `output`. So the spend guard is price-and-billing based, and a *missing* price is the violation — an absent `cost` is normal and must not halt the lane.

## Decisions

- **D1 — 1800s cadence** (user); justified by fact 4.
- **D2 — Trigger inside `run_news_synthesis_worker_loop`, before `synthesize_recent_news`** (user). No new asyncio task.
- **D3 — Raw HTTP via `httpx`** (user): `POST /v1/run`, `GET /v1/runs/{id}` for async, `GET /v1/wallet/balance` pre-flight. Explicit `timeout=120` per request; poll every 5 s with a hard 180 s deadline; **never retry a POST after a timeout** — mark `spent_unknown` and move on.
- **D4 — Persist through `persist_intraday_news`**, not `sync_intraday_market_news` (fact 3). Items carry `source="Monid (<publisher>)"` and a **guaranteed ISO-8601 `published_at`** (fact 5: the store does not validate it).
- **D5 — Two tables, one migration.**
  - `monid_fetch_ledger`: `canonical_url TEXT PRIMARY KEY, lane TEXT NOT NULL, state TEXT NOT NULL CHECK (state IN ('reserved','spent','failed','spent_unknown')), reserved_at TIMESTAMPTZ, spent_at TIMESTAMPTZ, first_seen TIMESTAMPTZ NOT NULL DEFAULT now(), last_seen TIMESTAMPTZ NOT NULL DEFAULT now()`.
  - `monid_lane_state`: `lane TEXT PRIMARY KEY, halted_at TIMESTAMPTZ, halt_reason TEXT, last_prune_at TIMESTAMPTZ, last_papers_at TIMESTAMPTZ, zero_insert_streak SMALLINT NOT NULL DEFAULT 0, updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`. It holds the halt flag **and** the persisted latches — the papers run, the daily prune and the failure streak have nowhere else to live, and process-local variables reset on every container recreate (fact 24).
  - **Reserve atomically through one RPC**, `monid_reserve(p_lane text, p_urls text[], p_quota int)`, `SECURITY DEFINER`: `pg_advisory_xact_lock` on the lane (precedent `20261116000000_recipe_beta_quotas_and_dual_lane.sql:102`), expire `reserved` rows older than 15 minutes, count today's rows in all four states, `INSERT … SELECT … WHERE count + n <= quota ON CONFLICT DO NOTHING RETURNING canonical_url`. Only returned URLs may be fetched. This is what makes the quota hard; a separate read-then-insert cannot (two processes both read 590 and both insert).
  - **Budget** = `count(*) where lane = $1 and reserved_at >= (now() at time zone 'UTC')::date` over **all four states** — `failed` and `spent_unknown` consumed a real vendor unit and must count.
  - **Retention**: rows with `last_seen < now() - interval '90 days'`, at most once per UTC day, latched in `monid_lane_state.last_prune_at`.
- **D6 — Spend guard, fail-closed.** Literal `MONID_FREE_ENDPOINTS` tuples; a missing/`None` `cost` is a violation, not free. On any `cost.value != 0` the lane sets `halted_at`/`halt_reason` for its lane, writes no rows, and refuses to fetch until a human clears it. The halt row cannot age out: it is not in the pruned table and has no `last_seen`.
- **D7 — Own health key.** `record_loop_ok("news_monid", 1800)` / `record_loop_error("news_monid", …)` with the interval passed explicitly (fact 18: omitting it makes staleness permanently `False`). Only **lane-level** failures are health events; a per-URL `bot_blocked` is data, because `has_failures` is a global OR and one walled publisher would otherwise paint the whole trading endpoint degraded. One structured line per cycle: `searched= unseen= reserved= fetched= skipped_budget= vetted= moving= dropped= halted=`.
- **D8 — Lanes and sub-quotas** (shared 1,000/day): news 600, reddit 200, papers 200, with a client-side stop at 90% of each. Papers run on the first cycle at or after 12:00 UTC, latched per UTC day in `last_papers_at` (the loop drifts: period is 1800 s + cycle time, so "12:00" is never exact). The papers lane scopes by publication year (`pub_year_min`/`pub_year_max`), never by `recency_minutes`: the endpoint rejects the freshness window for `domain_type=research_paper` with a per-domain error, so the two parameter forms are mutually exclusive rather than additive. Papers are a **knowledge corpus, not news** — the provider returns a publication *year* and no date, the corpus is old by nature, and the stated assumption is that all of it predates 2015 — so the lane stamps `published_at` from `KNOWLEDGE_PUBLISHED_AT` (`2015-01-01Z` offset by index seconds), never from the news window, and the 24-hour `MAX_AGE` floor does not apply to it. Survivors persist under `jev_choice=RESEARCH_CLAIM` via `persist_intraday_news(forced_choice=…)`, skipping the market-moving sieve, so a paper can never displace a catalyst in the fifteen-row brief. Reddit rides the 1800s lane.
- **D9 — Timestamps.** Parseable ISO → as-is; relative → resolved against the fetch clock; absent → search-window start (`now - recency_minutes`), never `now`. **`recency_minutes` is capped at 1,200** and items older than 24 h are dropped, so the fallback stamp can never collide with the store's own 24 h floor. Future stamps beyond `now + 5 min` are dropped. Fallback stamps within a batch are offset by index seconds so ten items do not share one tie-broken-arbitrarily timestamp in the limit-15 brief.
- **D10 — Monid rows are persisted with a positive allowlist**: `only_choices=("MARKET_MOVING",)` on `persist_intraday_news` (default `None` = unchanged for existing callers). A `store_noise=False` flag is **not** sufficient: with `INTRADAY_NEWS_JEV_VETTING=false` the store writes `jev_choice='UNVETTED'` (`:97-99`) and the web's catalyst predicate is `!== 'NOISE'` (fact 17), so a NOISE-only flag would publish unfiltered Monid items on the Catalysts tab during any Jev outage. The papers lane is the one exception, and it uses a different mechanism rather than a wider allowlist: `forced_choice=RESEARCH_CLAIM` (D8), which skips Jev and never yields `MARKET_MOVING` or `UNVETTED`.
- **D11 — Bodies truncate to 2,000 chars** into `summary` (Jev only ever reads `[:200]`).
- **D12 — The lane wraps its own persistence call** in `asyncio.wait_for(…, 120)`: this loop has no timeout guard, and ten items at `EVAL_CONCURRENCY = 3` (`intraday_news_store.py:25`) can otherwise stall the synthesis cycle.
- **D13 — `MONID_API_KEY` becomes a module constant** in `core/config.py` beside `FMP_API_KEY` (fact 12), so tests inject it the way every other key is injected. Its presence is also the enable switch.
- **D15 — No enable flag.** The lane runs iff `MONID_API_KEY` is non-empty. A `MONID_INGEST_ENABLED` flag was implemented and removed: it only takes effect on a container recreate (the same cost as reverting the code), and its default is the dangerous direction — a typo would silence the lane with no health entry at all. The runtime stop is `monid_lane_state.halted_at`, one SQL statement, no deploy.
- **D14 — DB inspection uses the documented container form** (fact 16), not a `SUPABASE_DB_URL` that does not exist.

## Non-Goals

- **Not a replacement for the wire feeds.**
- **No paid endpoint and no top-up automation.**
- **No 5-minute cadence** (fact 4).
- **No second summary, table, or synthesis path.**
- **No change to the Jev rubric or prompts.** A ~0% MOVING rate is measured and escalated, not fixed here.
- **No historical backfill.**
- **No X/Twitter via Monid** (`xurl` holds first-party credentials).
- **No log sink and no health poller** — the lane logs to stderr like every other loop.
- **No web change**: Monid rows are kept off the Catalysts tab by D10, and the "Filtered Noise" tab keeps its existing meaning.

## Acceptance Criteria

- **AC1** WHEN a cycle has N unledgered candidate URLs and quota remains, THE SYSTEM SHALL reserve at most the remaining quota and issue `ceil(k/10)` fetch calls of at most 10 URLs each for the `k` URLs the reservation returned.
- **AC2** WHEN a URL is `reserved` (younger than 15 min), `spent`, `failed` or `spent_unknown` today, THE SYSTEM SHALL NOT reserve or fetch it; WHEN a `reserved` row is older than 15 min or a `failed` row is older than 6 h, the RPC SHALL make it re-eligible.
- **AC3** WHEN the lane's UTC-day count over all four states reaches its sub-quota, THE SYSTEM SHALL reserve nothing, log `skipped_budget=n`, and still run `synthesize_recent_news`. Check: seeded ledger, zero HTTP calls, synthesis awaited.
- **AC4** WHEN a response's declared price is missing or non-zero, **or** any billed amount is non-zero, THE SYSTEM SHALL set `halted_at`/`halt_reason`, write no news rows, and skip fetching on every later cycle until a human clears it — including after a 90-day prune passes. An absent `cost` key is normal and SHALL NOT halt. Check: non-zero price fixture, missing-price fixture, non-zero billing fixture, and a prune run that leaves the halt intact.
- **AC5** WHEN the `(provider, endpoint)` pair is absent from `MONID_FREE_ENDPOINTS`, THE SYSTEM SHALL raise before the request. Check: parametrised over three paid pairs.
- **AC6** WHEN a date is relative it SHALL resolve against the fetch clock; WHEN absent SHALL use `now - recency_minutes` with `recency_minutes <= 1200`; WHEN older than 24 h or later than `now + 5 min` SHALL drop the item; in all cases `published_at` SHALL be a string the store can insert, and a malformed one SHALL be rejected by the lane before the batch write.
- **AC7** WHEN ≥1 Monid candidate passes vetting, THE SYSTEM SHALL insert it via `persist_intraday_news` with `source` beginning `Monid (`, and it SHALL be returned by the same cycle's synthesis query. Check: stateful fake client (fact 25).
- **AC8** WHEN the Monid stage raises, THE SYSTEM SHALL still run `synthesize_recent_news`, record the failure under `news_monid` only, and NOT record `news` as ok on its behalf.
- **AC9** WHEN `MONID_API_KEY` is empty, THE SYSTEM SHALL issue no Monid HTTP call and record no `news_monid` health at all — an unconfigured lane is invisible, not a false green. Check: module attribute patch.
- **AC10** WHEN ledger rows older than 90 days exist, THE SYSTEM SHALL prune them at most once per UTC day, latched in `last_prune_at` (surviving restarts).
- **AC11** WHEN a fetched body exceeds 2,000 characters, THE SYSTEM SHALL store exactly 2,000 in `summary`. Check: 45k-char fixture.
- **AC12** WHEN `INTRADAY_NEWS_JEV_VETTING=false`, THE SYSTEM SHALL still persist only `MARKET_MOVING` Monid rows. Check: the `UNVETTED` branch fixture.
- **AC13** WHEN the persistence call exceeds 120 s, THE SYSTEM SHALL abandon it, record the failure under `news_monid`, and still synthesize.

## Red Tests (fail today)

1. `test_monid_stage_failure_does_not_mark_synthesis_healthy` — ingest inside the synthesis `try` would either kill synthesis or report `news` ok.
2. `test_paid_endpoint_is_refused` — no such guard exists.
3. `test_relative_and_absent_dates_normalise` — no parser exists.
4. `test_reserve_is_atomic_under_concurrency` — no ledger exists; two processes can both pass a read-then-insert.
5. `test_zero_cost_required_when_field_absent` — no cost check exists.
6. `test_unvetted_rows_are_not_persisted_by_the_lane` — a NOISE-only filter fails this (fact 3 + D10).
7. `test_malformed_date_is_rejected_before_batch_write` — the store would `22P02` the whole batch (fact 5).
8. `test_halt_survives_the_retention_prune` — no halt exists to test.

## Permitted Paths

- `apps/engine/ingest/monid_news.py` (new — search, ledger, fetch, adapt)
- `apps/engine/trading/intraday_news_store.py` (`only_choices` parameter only)
- `apps/engine/trading/runner.py` (`run_news_synthesis_worker_loop` and imports only)
- `apps/engine/core/config.py` (the `MONID_API_KEY` constant only)
- `supabase/migrations/<timestamp>_create_monid_ingest_tables.sql` (new: both tables, RLS, service-role policies, the `monid_reserve` RPC, grants, `notify pgrst, 'reload schema'`)
- `apps/engine/tests/test_monid_ingest.py` (new)
- `apps/engine/tests/test_trade_broadcast_scope.py` (one line: this migration joins the expected-newest list)
- `apps/engine/.env.example` (`MONID_API_KEY` — the lane's only setting)
- `packages/database/supabase-types.ts` (regenerated types)
- `specs/monid-ingest/SPEC.md`

## Forbidden Red-Line Paths

- `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`
- `apps/engine/execution/**`
- `apps/engine/trading/runner.py` outside `run_news_synthesis_worker_loop` — in particular `run_daily_spy_session_loop`, `_run_agent_loop`, `run_market_data_loop`
- `apps/engine/trading/live_intraday_agent.py`, `apps/engine/analysis/intraday_news.py`
- `apps/engine/core/llm/**`, `packages/config/models.json`
- `apps/web/**` (D10 keeps Monid rows off the Catalysts tab without touching the page)

## Verification Commands

```sh
# from apps/engine
./.venv/bin/python3 -m pytest tests/test_monid_ingest.py -q
./.venv/bin/python3 -m pytest trading/test_intraday_news_store.py analysis/test_intraday_news.py -q
./.venv/bin/python3 -m pytest tests/test_migration_grants.py -q
./.venv/bin/python3 -m ruff check ingest/monid_news.py trading/intraday_news_store.py trading/runner.py

# apply the migration (fact 15: no runner exists) and inspect state (fact 16: no psql host binary)
docker exec -i market-bench-archive-db psql -U postgres -d market_bench_archive < supabase/migrations/<timestamp>_create_monid_ingest_tables.sql
docker exec market-bench-archive-db psql -U postgres -d market_bench_archive \
  -c "select lane, state, count(*) from monid_fetch_ledger where reserved_at >= (now() at time zone 'UTC')::date group by 1,2;"
docker exec market-bench-archive-db psql -U postgres -d market_bench_archive \
  -c "select lane, halted_at, halt_reason, last_prune_at from monid_lane_state;"
```

Manual, one cycle at `$0`, before enabling in the daemon:

```sh
MONID_API_KEY=... MONID_INGEST_ENABLED=1 ./.venv/bin/python3 -m ingest.monid_news --once
monid balance   # unchanged
```

## Rollback

Stop it now, without a deploy: `update monid_lane_state set halted_at = now(), halt_reason = 'manual' where lane = 'news';` — the lane logs `halted=1` every cycle instead of fetching, and clearing `halted_at` resumes it.

Remove it entirely: delete `MONID_API_KEY` from `apps/engine/.env` **on the workstation** and run `./docker/archive/deploy_secondary.sh cv-minipc@minipc` — `docker restart` does not re-read `env_file`. The migration is additive; `drop function monid_reserve(text,text[],int); drop table monid_fetch_ledger, monid_lane_state;` reverts it and touches nothing else.

## Changelog

### v1 → v2 (facts / design / ops panel)
Fourteen entries; the load-bearing one is that v1 named the `[:10]`-capped `sync_intraday_market_news` as the only path when the daemon's live path is `persist_intraday_news`. Details preserved in the v2 commit message; every row below supersedes v2 where they differ.

### v2 → v3 (user decision)
Halt state moved out of the URL-keyed ledger into its own table, so the prune can never delete the kill switch and no reader has to special-case a non-URL row.

### v3 → v4 (second panel: correction accuracy / new mechanisms / implementability)

| # | Finding | Fix |
|---|---------|-----|
| 1 | Fact 12 was wrong twice: `fetchIntradayNews` has no consumer, and the web **does** separate `NOISE` — into a "Filtered Noise" tab; `!== 'NOISE'` means `UNVETTED` renders as a catalyst. | Fact 17 rewritten; D10 replaced by a positive `only_choices` allowlist; AC12 + red test 6 added. |
| 2 | `store_noise=False` fails open during a Jev outage (`:97-99` writes `UNVETTED`). | D10 allowlist; AC12. |
| 3 | Budget counted only `reserved`+`spent`, so `failed`/`spent_unknown` (real spend) were invisible. | D5 counts all four states; AC2/AC3 restated. |
| 4 | `reserved` had no lease: a container recreate mid-cycle left URLs permanently unfetched yet permanently charged. | 15-minute lease expiry inside the RPC (AC2). |
| 5 | Read-then-insert could not enforce the quota under concurrency. | `monid_reserve` RPC with an advisory lock; fact 8 records that the client's `ignore_duplicates` upsert is the underlying primitive. |
| 6 | The spec said "insert … returning"; `.insert()` has no `resolution=` preference and one duplicate aborts the batch. | Fact 8 names `upsert(..., ignore_duplicates=True, returning="representation")`; fact 9 adds the bulk-NULL trap. |
| 7 | AC2 said `failed` rows were re-eligible in 6 h, but the reserve insert would block them forever (a rejected review probe proved the returned-row count was 0). | Re-eligibility moved into the RPC's lease/`failed` predicate. |
| 8 | Ten items shared one fallback timestamp, giving arbitrary winners in a `limit 15` brief; `recency_minutes` was unspecified and at 1440 the fallback stamp self-drops at the 24 h floor. | D9: recency capped at 1,200, per-index offsets, future clamp. |
| 9 | The store validates only `headline`; one bad date `22P02`s the whole batch and reports 0. | Fact 5 + AC6 + red test 7: the lane guarantees ISO. |
| 10 | The synthesis loop has no timeout guard; ten items at concurrency 3 can stall it. | D12 `wait_for(…, 120)`; AC13. |
| 11 | `news_monid` was inert and `has_failures` is a global OR. | D7 records lane-level failures only, with the interval passed explicitly; the inertness is recorded as an accepted risk. |
| 12 | `SUPABASE_DB_URL` does not exist and `psql` is not installed; the verification block could not run. | D14 + facts 15/16: `docker exec … psql` and an explicit migration-apply step. |
| 13 | `MONID_API_KEY` had no permitted home (repo pattern is a `core/config.py` constant). | D13 + Permitted Paths. |
| 14 | Papers/prune latches and the zero-insert streak had nowhere to persist across container recreates. | `monid_lane_state` extended with `last_prune_at`, `last_papers_at`, `zero_insert_streak`. |
| 15 | Fact 10 said `summary` was `:7`; fact 13's staleness formula and dict range were wrong; fact 19 said stdout; fact 9 omitted the `docker/archive/` prefix; fact 6's re-export citation was ambiguous. | Facts 6, 10→13, 18, 24 corrected. |
| 16 | Test harness: no `respx`/`pytest-httpx`, sockets blocked, `MagicMock` insufficient for AC7. | Fact 25; AC7 names a stateful fake client. |

### v4 → v5 (implementation)

Two facts were settled by probing the live API rather than by reading: the request body needs `input.queryParams` / `input.body` (a bare `input.query` is rejected with `400 VALIDATION_FAILED`), and a successful sync `$0` run has **no `cost` key** — `price.amount.value` and `billing.reportedCost.value` are the spend evidence, so AC4's guard became price-and-billing based with a *missing* price as the violation.

Shipped (branch `feat/monid-ingest`, worktree `.worktrees/monid-ingest`):

- `supabase/migrations/20261207235716_create_monid_ingest_tables.sql` — both tables, RLS + service-role policies, `monid_reserve` (advisory lock, 15-min lease, quota across all four states, `ON CONFLICT DO NOTHING`), grants, `notify pgrst`.
- `apps/engine/ingest/monid_news.py` — allowlist, fail-closed price guard, `POST /v1/run` + poll, date normaliser, ledger ops, three lanes (`news`, `reddit`, `papers`), prune, halt.
- `apps/engine/trading/intraday_news_store.py` — `only_choices` allowlist, applied to the `UNVETTED` branch too.
- `apps/engine/trading/runner.py` — `_ingest_monid_stage` called before synthesis, outside its `try`, reporting `news_monid`.
- `apps/engine/core/config.py` — `MONID_API_KEY`, `MONID_NEWS_RECENCY_MINUTES`.
- `apps/engine/tests/test_monid_ingest.py` — 17 tests.
- `apps/engine/.env.example` — the three variables.

Verification run: `17 passed` (lane), `39 passed` (lane + news store + news aggregator + migration grants), `29 passed` (tape stream + runner), `ruff check` clean on all five touched Python files.

Applied and verified (same session, after explicit go-ahead):

- Migration applied to `market_bench_archive`. `monid_reserve` proven atomic inside a rolled-back transaction: two URLs reserved, a second call returned only the still-unseen one, and the rollback left zero rows.
- `MONID_API_KEY` added to `apps/engine/.env` (mode 600). (The `MONID_INGEST_ENABLED` flag it shipped with has since been removed — see v5 → v6.)
- One live bounded cycle (single query, one lane): 1 search → 10 candidates → 10 reserved → 10 fetched (8 bodies, 2 fetch failures marked `failed`) → 9 Jev calls → 8 `MARKET_MOVING` rows persisted as `Monid (<publisher>)` with sane timestamps; 1 `NOISE` dropped by the allowlist. Balance unchanged at $1.00.

**Replica caveat:** the migration needed `docker restart market-bench-archive-postgrest-replica` on the MiniPC. The replica runs with `PGRST_DB_CHANNEL_ENABLED=false`, so `notify pgrst` never reaches it and the first read after the migration failed with `PGRST205`. Every future migration owes that restart.

### v5 → v6 (no enable flag; one setting)

`MONID_INGEST_ENABLED` removed (user decision). A flag's only real effect was to make "not deployed" and "silently disabled" indistinguishable: it applies at container create, so flipping it costs the same deploy as reverting a commit, and its default-off direction hides a typo behind zero health records. Key presence is now the switch; `monid_lane_state.halted_at` is the stop that needs no deploy.

The other two Monid env names went with it: `MONID_NEWS_RECENCY_MINUTES` (whose `core/config.py` constant was never read — the lane parsed the variable itself, so the constant was dead) and the undocumented `MONID_API_BASE_URL`. Both are module constants now (`DEFAULT_RECENCY_MINUTES`, `MONID_API_BASE`), which leaves **one** environment variable for the whole lane: `MONID_API_KEY`. Touched: `lane_configured()` in `ingest/monid_news.py`, the guard in `_ingest_monid_stage`, `core/config.py`, `.env.example`, and the three tests that asserted the flag. `17 passed`, ruff clean.

### v6 → v7 (cold review, round 1)

Three blocking findings, all fixed with a regression test each:

1. **A non-2xx or non-`COMPLETED` response halted the lane permanently.** `assert_free` ran before the status check, so a 429/401/`FAILED` body — which carries no price — read as a cost violation, wrote `halted_at`, and the next cycle reported `news_monid` green because a halted lane returns cleanly. `_post` now returns any body with a `runId` (a sync provider mirrors its own HTTP status but still returns a run), raises a plain `MonidLaneError` for a gateway error, and `run_endpoint` checks status **before** the price guard. Tests: `test_http_error_does_not_halt_the_lane`, `test_failed_run_does_not_halt_the_lane`.
2. **A redirect silently discarded the body.** `fetch_bodies` keyed the text by `final_url` while the ledger, the candidate map and the spent-mark were keyed by the requested URL, so a `e.com → www.e.com` hop stored the body under a key nothing looked up, marked the requested URL `failed`, and dropped the article — invisibly, every 6 hours. Now keyed by the requested URL. Test: `test_redirect_keeps_body_under_the_requested_url`.
3. **The 15-minute lease blocked for six hours.** The RPC rewrote a stale reservation to `failed`, and eligibility requires `failed` older than 6h, so a mid-cycle deploy stranded those URLs for a day-part. Stale reservations are now **deleted**, which releases them immediately and matches the wiki's claim. Verified against the live DB in a rolled-back transaction: an inserted 20-minute-old `reserved` row is returned by the next `monid_reserve`.

Non-blocking findings fixed in the same round:

- The reddit lane called `tinyfish /free/search` with `domain_type="web"` and never touched the `sft /free/reddit/search` endpoint it allowlisted, so 180/day of budget bought duplicate web searches. `search()` is now lane-aware; test `test_reddit_lane_calls_the_sft_endpoint`.
- A present-but-unparseable date was treated as absent and re-stamped at the window start, publishing a week-old article as twelve hours old. Present-but-unreadable now **drops** the item; RFC 2822 is parsed (`email.utils.parsedate_to_datetime`); tests `test_unparseable_date_drops_the_item`, `test_rfc2822_date_is_parsed`.

Also in this round: `_ingest_monid_stage` moved out of `trading/runner.py` into `ingest/monid_news.py` as `run_monid_stage` (the 800-LOC ceiling had room for exactly one line), and `tests/test_trade_broadcast_scope.py` gained this migration in its expected-newest list.

Deferred, recorded rather than fixed: `spent_unknown` is a documented state with no writer yet (`_post` never retries, so a timed-out POST is currently only a lane error), `zero_insert_streak` is a column with no writer, and the non-blocking "Mark spent before persist" and "2,000-char body renders on the Today card" items remain.

## Open

- **Accepted risk — log retention**: a 02:00 cap exhaustion is unrecoverable after the next deploy (fact 24). Mitigation is the per-cycle line plus `/api/tape/health`; nothing polls that endpoint (fact 18), so the lane's health is for a human who looks.
- **Accepted risk — UTC quota day** resets at 19:00/20:00 ET, not at the vendor's reset instant; the lane also stops at 90% of its sub-quota.
- **Measured, not decided — MOVING rate.** If institutional commentary reads as `NOISE`, D10 stores nothing and the 12-cycle streak declares the lane failed. A "research commentary" choice is out of scope.
- **Publisher allowlist** for the fetch stage stays unimplemented; every unseen URL is fetched until quota binds, then narrowed with a week of ledger data.
- **Papers lane** ingests abstracts from search results only (SSRN answers `bot_blocked` for bodies).
- **Post-deploy probe**: `deploy_secondary.sh` does not probe `live-spy-trader`; adding one is out of scope here.
