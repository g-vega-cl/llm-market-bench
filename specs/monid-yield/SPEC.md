# SPEC: Monid lane yield recovery (v4 — third review round folded in)

## Objective

The Monid free-tier lane runs, never halts and spends quota, but its yield is collapsing: 36 rows in the 4h47m the lane has existed, and the four generic US queries now return 60% URLs already in `monid_fetch_ledger`, with the marginal new result being an economic-calendar page, quote page or evergreen explainer that Jev correctly calls noise. This spec raises yield per fetch instead of loosening the filter: a query set that keeps US macro and adds non-US macro, a measured pre-reserve junk filter, per-query failure isolation, guards on both HTTP call sites, counters that survive a lane-shape change, and a **dead-lane** breaker that is honest about what it can and cannot catch. The reddit lane is kept (user decision) at a reduced quota.

**What this spec does not claim:** the breaker will not catch today's incident. The lane stored a row at 04:51Z and its longest gap is 101 minutes; it is *producing junk*, not silence. The query rewrite and the prefilter are what fix that. The breaker exists for the total-dead case, which today a human can only notice by counting rows.

## Prior Art

- `specs/monid-ingest/SPEC.md` — the lane's own spec; `## Open` (line 240) records the MOVING-rate question, and the v5 deferred paragraph (line 237) records `zero_insert_streak` having no writer.
- `wiki/entities/intraday-news.md` § Monid Free-Tier Lane.
- `wiki/concepts/jev-news-sieve.md` — the 70-confidence gate and the NOISE rubric.
- `supabase/migrations/20261202170000_receipt_duplicate_column.sql` — the repo's column-add pattern (`ADD COLUMN IF NOT EXISTS` + `NOTIFY pgrst, 'reload schema'`).
- `apps/engine/ingest/monid_news.py` — the module under change.

## Verified Facts

Measured on the workstation's `market-bench-archive-db` and the live `$0` endpoints on 2026-12-08 between 04:00Z and 05:30Z. Times are UTC.

1. **The lane is young and its yield is decaying.** `intraday_market_news` Monid rows: **36** (35 news, 1 reddit), all `MARKET_MOVING`, `jev_confidence` **70–100**, created `00:04:34Z`–`04:51:28Z`; hour buckets 00: 8, 01: 17, 02: 8, 03: 2, 04: 1. Store gaps: 64, 2, 31, 34, 32, 23, **101** minutes. The newest row is `Monid (elfolio.es)`, a Spanish copy of the Fed story.
2. **The pool is saturated.** Replaying the four `NEWS_QUERIES` against `tinyfish /free/search` (`domain_type=news`, `recency_minutes=720`) at 04:35Z returned 40 results, **24 (60%) already in the ledger**. Of the 16 new URLs, **6** carry a date after `now + 5 min` and are dropped by `parse_published` before fetch; the rest are calendar/quote/explainer pages, a Facebook video and foreign-language copies of the same two stories.
3. **A measured cycle, verbatim:** `{'searched': 6, 'unseen': 41, 'reserved': 10, 'fetched': 10, 'skipped_budget': 0, 'moving': 0, 'dropped': 10, 'halted': 0}` at `04:17:37Z`. Its two `persist_intraday_news` calls logged 6 and 3 Jev evaluations, 0 kept; the tenth item died in the hash/Jaccard pre-check and no counter names it.
4. **`unseen` counts candidates, not unseen ones** (`monid_news.py:384`, before `reserve` at `:286-291`).
5. **The reddit lane is structurally near-zero.** 32 reservations → 1 row (`Monid (r/StockMarket)`, 79). `ingest_lane` passes `only_choices=("MARKET_MOVING",)` for every lane (`:424`), while the NOISE rubric names "generic technical analysis commentary" and "recycled opinion pieces" (`analysis/intraday_news.py:41-45`). `sft /free/reddit/search` accepts **only** `query` and `limit` — one cycle bought `r/AskMenOver30`.
6. **Jev is not the anomaly.** Wire rows in the last 30h: Alpaca 164 NOISE / 0 MOVING; Polygon 111 NOISE / 2 MOVING; FMP 21 NOISE / 4 MOVING. The two rows at confidence 64 were *chosen* `NOISE` by the model; the gate (`analysis/intraday_news.py:116`) requires `MARKET_MOVING` **and** ≥ 70.
7. **`zero_insert_streak` has no writer** (`migration:27`; `grep -rn zero_insert_streak --include=*.py apps/` empty). A zero-insert cycle returns normally, so `run_monid_stage` calls `record_loop_ok` (`:504`).
8. **A cost halt reads green forever.** After the halt cycle, `ingest_monid_news` returns `halted=1` and `run_monid_stage` still records `record_loop_ok` (`:464-467`, `:504`).
9. **Counters are built once with eight int keys** (`:442-451`) and returned on three early paths (`:454`, `:461`, `:466-467`). Any new key read with `counters["…"]` on those paths raises `KeyError`, which `run_monid_stage` records as a health error — i.e. it would re-create the invisible-halt bug.
10. **The halt row is hardcoded to the news lane** (`halt(sb, LANE_NEWS, …)` at `:482`), and that row is the only one the cycle-global check reads (`:464-467`).
11. **The counters dict is cycle-global**: one dict feeds all three `ingest_lane` calls (`:472-478`); `fetched`/`moving` accumulate into it (`:408`, `:427`).
12. **Latency is serial and unbounded.** The stage is awaited before synthesis (`runner.py:387`); searches run one at a time at 20.5 s typical / 38.2 s tail, with `REQUEST_TIMEOUT_S=120` and `POLL_DEADLINE_S=180` — a pathological cycle can reach 2,700 s before a single fetch. Nothing wraps the stage.
13. **The search call uses three of nine declared parameters** (`:248-251`). `purpose` alone changed **3 of 10** URLs in a probe — hygiene, not the mechanism.
14. **A targeted query beats a generic one**: `"strategists react Fed decision bond market outlook"`, 240-min window, `purpose` set → 5 of 10 URLs new and article-shaped.
15. **Both `response.json()` calls are unguarded**: `_post` (`:145`, killed the 03:44:13Z cycle after 10 fetches were spent) and `_poll` (`:162`).
16. **7 of the 36 stored URLs have a single path segment** (`tickernews.co/u-s-federal-reserve-to-decide-on-interest-rates-amid-global-impact`, `que.com/the-feds-hardest-call-of-2026-a-rate-hike-into-a-shrinking-job-market`, `elfolio.es/la-fed-prepara-otra-subida-de-tipos-en-diciembre`, `swikblog.com/next-fed-interest-rate-decision-december-2026`, `econotimes.com/U-S-Financial-Conditions-Tighten…`, two `investopedia.com/…`). Any depth rule rejects 19% of what the lane has stored.
17. **The prefilter rule was probed on both corpora.** Final rule: host suffix match (`facebook.com`, `instagram.com`, `threads.com`, `forexfundamentals.com`, `helious.io`, `macrobullseye.com`, `exalytics.ai`); exact lowercased segments (`economic-calendar`, `calendar`, `calendars`, `schedule`, `schedules`, `quote`, `quotes`, `indices`, `topics`, `topic`, `mpmsche`, `mpmsche_minu`; `advisor` only on `forbes.com`); shallow listing (≤2 non-empty segments whose last is `banks`, `central-banks` or `indices`); three host-scoped path prefixes (BoE `upcoming-mpc-dates`, RBI `BS_PressReleaseDisplay.aspx` / `BS_ViewBulletin.aspx`); PBoC `/en/<digits>/index.html`; empty path. **Replay: keeps 34 of 36 stored rows** (the two rejects are `uk.investing.com/economic-calendar/…` and `au.investing.com/economic-calendar/…`) and **rejects 10 of 50 US results**. The earlier segment-only rule rejected only **1 of 50 non-US results** and admitted 8 index/listing pages the extended rule now catches; one residual (`fxmacrodata.com/.../releases/<date>`) is left in Open rather than adding a rule that would bite article paths.
18. **`select max(created_at)` is not expressible.** PostgREST 16.2 has no db-aggregates; `select("max(created_at)")` returns `PGRST200`. The working form is `.select("source, created_at").like("source","Monid (%").order("created_at", desc=True).limit(10)`, which returns `[]` before the first row. The read is a **sequential scan** (5,147 rows, 1.5 ms; no index on `source`/`created_at`).
19. **Reddit rows are distinguishable in `source`** (`Monid (r/<sub>)`); papers rows are not (`Monid (<publisher>)`, built at `:346-352`).
20. **A new migration breaks a test that needs two edits.** `tests/test_trade_broadcast_scope.py:26-32` lists five filenames and `:36` asserts `migrations[-len(expected):] == expected` — the oldest entry must drop and the new one append.
21. **The test harness cannot express per-lane state.** `FakeSb.table("monid_lane_state")` returns the same `lane_rows` for every lane (`test_monid_ingest.py:66-82`), `_Query.eq()`/`.limit()` ignore their arguments, there is no `.order()`/`.like()`, and `upsert()` only appends to a sink. `NOW = 2026-12-07 18:00Z` (`:22`), so a full cycle at `NOW` also runs the **papers** lane — 10 tinyfish searches, not 9.
22. **Test surface and state rows.** `pytest tests/test_monid_ingest.py -q` → **22 passed** (20 functions, one parametrised). `monid_lane_state` holds exactly **one** row (`news`); reddit and papers have none. Quota today counts all four states: news 116 (`106 spent + 10 failed`), reddit 32, against stops of 540 and 180.
23. **`_candidate` has three direct call sites in the test file** (`:207`, `:218`, `:230`), plus `test_candidate_truncates_summary`.

## Decisions

- **D1 — Keep US macro, add non-US macro (user).** Four US queries stay.
- **D2 — Nine news queries per cycle.** US: `stock market today`, `Federal Reserve interest rate decision`, `inflation CPI report`, `Treasury yields bond market`. Non-US: `ECB interest rate decision`, `Bank of Japan interest rate decision`, `China stimulus PBoC policy`, `UK inflation Bank of England`, `India RBI inflation rate`. The user's shape was "8 with UK/RBI combined"; splitting costs ~25 s and serves both markets. Strike the India line here if that trade is wrong.
- **D3 — Reddit is kept (user), at 50 fetches/day**, still `MARKET_MOVING`-only. Accepted risk: ~3% yield.
- **D4 — Sub-quotas: news 750 / reddit 50 / papers 200**, with the existing 90% client stop per lane (675 / 45 / 180).
- **D5 — Pre-reserve junk filter in `_candidate`, with the pinned rule and semantics of fact 17.** Host match is **suffix** (`host == h or host.endswith("." + h)`); segment match is **exact, lowercased**, on `urlsplit(url).path.split("/")`; `advisor` requires `host.endswith("forbes.com")`. Rejections count in `filtered_shape`; title/date drops count in `dropped_candidate`. `_candidate` gains a second return value (`reason` ∈ {`shape`, `title`, `date`}), so its three test call sites and `test_candidate_truncates_summary` unpack a tuple — an expected failure, not a surprise. The `enumerate()` stays over **raw** rows so `parse_published`'s index offsets do not shift.
- **D6 — Per-query failure isolation with the cost guard ordered first.** `except MonidCostViolation: raise` must precede `except MonidLaneError` (the former subclasses the latter, `:92`). A failed query increments `searches_failed`; the cycle continues. A cycle where **every** query failed records `record_loop_error("news_monid", "LaneProviderDown")` and does not advance the breaker.
- **D7 — Both `response.json()` calls guarded.** A non-JSON body becomes `MonidLaneError(f"{provider}{endpoint} HTTP {status}: {text[:200]}")` in `_post`; `_poll` raises `MonidLaneError(f"run {run_id} HTTP {status}: {text[:200]}")`. A JSON body that is not an object keeps the existing `isinstance(body, dict)` guard.
- **D8 — The breaker detects a dead **news** lane, and its clock is read from the database.**
  - One read per cycle (fact 18): `.select("source, created_at").like("source", "Monid (%").order("created_at", desc=True).limit(10)`; `last_store_at` is the newest `created_at` whose `source` does **not** start with `Monid (r/` (fact 19). An empty result means "start the clock now" and persists `last_store_at = moment`.
  - State lives on `monid_lane_state`: `last_store_at`, `last_attempt_at`, `paused_until`, `pause_streak`.
  - Per cycle: `last_attempt_at = moment` at stage entry (so a 900 s timeout still shows an attempt); if `moment < paused_until`, skip every lane and set `paused=1`.
  - After the news lane runs and the clock read is fresh: if `last_store_at > previous`, `pause_streak = 0`; else if `moment - last_store_at >= ZERO_YIELD_HOURS` (news **6 h**), `pause_streak += 1` and `paused_until = moment + min(16 h, 2 ** (pause_streak - 1) hours)` — 1, 2, 4, 8, 16 h.
  - **6 h ≈ 10 cycles at the measured ~35-minute cadence** (the user's "12 cycles" assumed a 1800 s period, i.e. 6–7 h), and 3.6× today's longest gap.
  - **Reddit is excluded from this clock on purpose** (its 3% yield would keep a dead news lane alive). Reddit keeps a 168 h threshold evaluated on its own store count. **Papers has no threshold** (`ZERO_YIELD_HOURS.get("papers") is None` → skip). Papers are attributed `Monid paper (` and match neither the news nor the reddit store prefix, so a papers store cannot reset the news clock.
  - The breaker compares against `moment`, never `datetime.now(UTC)` (the module's `mark`/`halt`/`clear_latches` use the wall clock; the breaker must not).
- **D9 — Per-lane counters.** `ingest_lane` builds a local dict, merges into the cycle dict with `.get(k, 0) + v`, and returns it. Fields: `searched`, `unseen`, `reserved`, `fetched`, `skipped_budget`, `moving`, `dropped`, `filtered_shape`, `dropped_candidate`, `searches_failed`, `paused`, `ran`. **`ran = 1` is set on entry to `ingest_lane`, before any early return**, so a no-candidate or no-body papers run still latches the day. `counters` gains `paused_lanes: list[str]`, initialised to `[]` in the cycle dict (fact 9) and read with `.get`; the return annotation becomes `dict[str, Any]`.
- **D10 — No caller-side candidate cap.** v2's 30-URL cap is withdrawn: 60% of candidates are already ledgered, so a cap discards ~18 new URLs per cycle while quota remains, and the RPC's `SELECT DISTINCT … LIMIT` scrambles any interleave anyway (verified: 30 interleaved → `{q5b,q3b,q4c,q2e,q2a}`). Fair truncation belongs in SQL (`p_max` + `ORDER BY ord`, Open).
- **D11 — `purpose` is sent on every tinyfish search** (non-empty module constant); no other new parameter this round.
- **D12 — Health reports the state, per lane.** `run_monid_stage`: if `counters.get("paused_lanes")` → `record_loop_error("news_monid", "LanePaused:" + ",".join(sorted(...)))`; `elif counters.get("halted")` → `record_loop_error("news_monid", "LaneHalted")` (fact 8); `elif counters.get("searches_failed") == len(queries)` → `"LaneProviderDown"` (D6); else `record_loop_ok`. Every read is `.get` (fact 9).
- **D13 — `last_papers_at` is written only when the papers lane actually ran** (`ran=1`, D9), not when it was skipped by the breaker or the hour gate.
- **D14 — Log fields, keeping every existing key:** `unseen` keeps its name but is **redefined** as candidates after the prefilter, plus `filtered_shape`, `dropped_candidate`, `paused`, `cycle_seconds`. No `cand`/`known` arithmetic (v2's was false whenever anything truncated).
- **D15 — The stage is bounded:** `asyncio.wait_for(ingest_monid_news(...), MONID_STAGE_TIMEOUT_S=900)` in `run_monid_stage`; a timeout records its own health entry (`TimeoutError` today; a named `StageTimeout` is preferred). A timeout advances no store, so the 6 h ladder still fires after six hours of them (D8's clock is read from the DB, not from the cycle).
- **D16 — A price violation anywhere halts the lane set, and the reason names the lane:** `halt(sb, LANE_NEWS, f"{lane}: {exc}")`. Cycle-global on purpose.
- **D17 — The migration is idempotent and reloads the schema:** four `ADD COLUMN IF NOT EXISTS` on `monid_lane_state`, `INSERT … ('news'),('reddit'),('papers') ON CONFLICT (lane) DO NOTHING`, `UPDATE … SET last_store_at = now(), last_attempt_at = now() WHERE last_store_at IS NULL`, and a trailing `NOTIFY pgrst, 'reload schema';` (fact 17's precedent). Applied with `psql -v ON_ERROR_STOP=1`.

## Acceptance Criteria

- **AC1** WHEN a candidate URL matches the prefilter, THE SYSTEM SHALL not reserve or fetch it and SHALL increment `filtered_shape`. Check: 2 rejects + 2 keeps → `p_urls` is exactly the 2 kept URLs, `filtered_shape == 2`; one future-dated + one shape reject → `filtered_shape == 1 and dropped_candidate == 1`; `https://notfacebook.com/markets/fed` is kept.
- **AC2** WHEN a URL is single-segment but article-shaped, THE SYSTEM SHALL keep it. Check: the seven literal URLs in fact 16 plus `tokenpost.com/news/investing/70815`, `mtimes.net/article/1848`, `bis.org/publ/qtrpdf/r_qt2612a.htm`, `nber.org/papers/w33501` all survive with `filtered_shape == 0`.
- **AC3** WHEN the URL is a calendar, listing or index page, THE SYSTEM SHALL reject it. Check: `ecb.europa.eu/press/calendars/mgcgc/html/index.en.html`, `boj.or.jp/en/mopo/mpmsche_minu/index.htm`, `bankofengland.co.uk/monetary-policy/upcoming-mpc-dates`, `rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx`, `traderinput.com/terminal/central-banks`, `macroindex.org/banks`, `instagram.com/p/DgqCHvPjb40/` rejected; `forbes.com/advisor/…` rejected while `example.com/advisor/rates` kept; `bankofengland.co.uk/-/media/boe/files/markets/...` kept.
- **AC4** WHEN one query raises `MonidLaneError` and a later one returns a non-zero price, THE SYSTEM SHALL record `searches_failed=1` and still halt. Check: four queries — q2 plain error, q3 `price.amount.value = 0.0033` → `pytest.raises(MonidCostViolation)`, `halt_reason` contains `price=0.0033`, q4 never issued.
- **AC5** WHEN a gateway body is not JSON, THE SYSTEM SHALL raise `MonidLaneError` naming the status and the first 200 characters — from `_post` **and** `_poll`. Check: `type(exc) is MonidLaneError`, `"502" in str(exc)`, a marker at char 300 absent; status 200 with no `runId`; a poll GET returning HTML (`POLL_INTERVAL_S` patched to 0); a JSON array body still raising `MonidLaneError`.
- **AC6** WHEN the database shows a new Monid row, THE SYSTEM SHALL advance `last_store_at` **even if `persist_intraday_news` returned 0**. Check: persist returns 0 while the fake's newest row is `moment` → `last_store_at == moment`, `pause_streak == 0`.
- **AC7** WHEN `last_store_at` is older than 6 h, THE SYSTEM SHALL set `paused_until = moment + 1 h`; on repeated fire with no store, 2/4/8/16/16 h; on any store, `pause_streak = 0`. Check: 5h59m → no pause; 6h01m → 1 h; six expiries → 1,2,4,8,16,16.
- **AC8** WHEN the news lane is paused and reddit is not, THE SYSTEM SHALL still search and reserve for reddit. Check: 07:00Z cycle with candidates seeded per lane; none of the nine news query strings hit the transport, both reddit queries do, rpc lanes are `['reddit']`; `last_attempt_at` unchanged for the paused lane.
- **AC9** WHEN the papers lane is skipped (hour gate or pause), THE SYSTEM SHALL NOT write `last_papers_at`; WHEN it runs, it SHALL write it even with zero stores. Check: 07:00Z cycle → no papers search, `last_papers_at` unchanged; 18:00Z cycle with zero stores → `last_papers_at` written.
- **AC10** WHEN a cycle runs at 07:00Z, THE SYSTEM SHALL issue nine `/free/search` calls each carrying a non-empty `queryParams.purpose` and `domain_type='news'`, and two `/free/reddit/search` calls carrying exactly `query` and `limit`. Check: recorded requests, the nine query strings asserted verbatim.
- **AC11** WHEN the news quota is spent at 18:00Z, THE SYSTEM SHALL still reserve for reddit and papers. Check: rpc calls are exactly `[('news',675), ('reddit',45), ('papers',180)]`; with the news call returning `[]`, the reddit and papers fetches are still issued.
- **AC12** WHEN any lane is paused, THE SYSTEM SHALL record `record_loop_error("news_monid", "LanePaused:<lanes>", 1800)` with the lanes sorted, and no `record_loop_ok`; WHEN the lane set is halted, `"LaneHalted"`; WHEN every query failed, `"LaneProviderDown"`. Check: exact tuples, `ok == []`, no traceback.
- **AC13** WHEN `MONID_API_KEY` is empty, THE SYSTEM SHALL touch no HTTP and no database. Check: a fake whose `table()` and `rpc()` raise `AssertionError`; zeroed counters returned.
- **AC14** WHEN a cycle completes, THE SYSTEM SHALL log `unseen`, `filtered_shape`, `dropped_candidate`, `paused`, `cycle_seconds`, and every numeric cycle field SHALL equal the key-by-key sum of the lane dicts. Check: `caplog` plus direct comparison of both lane dicts; `cycle_seconds > 0`.

## Red Tests (fail today — each verified against HEAD by a probe)

1. `test_denylisted_urls_are_not_reserved` — no prefilter; also `filtered_shape` is absent today.
2. `test_one_failing_query_does_not_abort_the_cycle` — a raised `MonidLaneError` propagates at `:154`.
3. `test_cost_violation_survives_a_sibling_lane_error` — q2 aborts the cycle before q3's price is seen.
4. `test_non_json_gateway_body_raises_lane_error` — `JSONDecodeError` from `_post` and from `_poll`.
5. `test_dead_lane_pauses_and_escalates` — no writer exists.
6. `test_pause_is_per_lane` — needs the lane-keyed fake (fact 21) and per-lane candidate seeding.
7. `test_papers_skip_does_not_write_last_papers_at` — `clear_latches` runs unconditionally today (`:479`).
8. `test_halted_cycle_reports_lane_halted` — `record_loop_ok` fires today (fact 8).
9. `test_stage_is_bounded_by_wait_for` — no `MONID_STAGE_TIMEOUT_S`, no `wait_for`; written with `raising=False`.
10. `test_all_queries_failing_reports_provider_down` — no per-query handler exists.
11. `test_single_segment_slugs_survive_the_prefilter` — pinned with the literal URLs of fact 16.

"Red by absence only" tests are not counted: `test_papers_lane_has_no_threshold` proved only that a symbol is missing.

## Fixture requirements (test file, permitted path)

- `table("monid_lane_state").select("*").eq("lane", v)` returns `[state[v]]` or `[]`; `eq()` narrows.
- `upsert(payload, on_conflict="lane")` merges into `state[payload["lane"]]`, so a prune write and a pause write do not wipe each other and `halted_at` survives.
- `table("intraday_market_news")` supports `.select(...).like(...).order("created_at", desc=True).limit(n)` over a controllable row list; the breaker must use the **injected** `moment`, and a test seeds rows dated relative to `NOW`.
- `rpc("monid_reserve", params)` appends `(name, params)` and returns `reserved_by_lane[params["p_lane"]]`.
- Search results are seedable **per lane** (news vs reddit vs papers), or AC8/AC11 cannot reach `reserve`.
- `_zero_counters()` (`test_monid_ingest.py:419-429`) grows the new keys, or the merge uses `.get(k, 0)`.
- `_candidate` returns a tuple: three call sites (`:207`, `:218`, `:230`) plus `test_candidate_truncates_summary` are updated in the same commit.

## Non-Goals

- No loosening of the Jev allowlist; no change to the rubric, model or 70-confidence gate.
- No web change (`IntradayNewsWire.tsx:13-14` already routes NOISE to its own tab).
- No `include_domains` allowlist, no `after_date` tuning, no concurrent searches — all Open.
- No per-lane halt for spend violations (D16).
- No caller-side candidate cap (D10).
- No backfill, no re-fetch of ledgered URLs, no rename of `unseen`'s key, no lane marker in `source`.

## Permitted Paths

- `apps/engine/ingest/monid_news.py`
- `apps/engine/ingest/monid_url_shape.py` (new — added during implementation, see v5)
- `apps/engine/tests/test_monid_ingest.py`
- `apps/engine/tests/test_monid_yield.py` (new — added during implementation, see v5)
- `apps/engine/tests/test_trade_broadcast_scope.py` (**two edits** — fact 20)
- `supabase/migrations/20261208050000_monid_lane_health.sql` (new: four columns, three-row backfill, `NOTIFY pgrst`)
- `specs/monid-yield/SPEC.md`
- `wiki/entities/intraday-news.md`

## Forbidden Red-Line Paths

- `apps/engine/trading/intraday_news_store.py`
- `apps/engine/trading/runner.py`
- `apps/engine/analysis/**`, `apps/engine/execution/**`, `apps/engine/core/**`
- `packages/config/models.json`, `apps/engine/core/llm/**`
- `apps/web/**`

## Verification Commands

Run with the main checkout's interpreter (the worktree has no `apps/engine/.venv`), and apply the migration from the repo root.

```sh
ENGINE=/home/cv/Documents/Code/llm-market-bench/apps/engine
cd "$ENGINE"
./.venv/bin/python3 -m pytest tests/test_monid_ingest.py -q
./.venv/bin/python3 -m pytest tests/test_trade_broadcast_scope.py -q
./.venv/bin/python3 -m pytest tests/test_migration_grants.py -q
./.venv/bin/python3 -m ruff check ingest/monid_news.py

cd /home/cv/Documents/Code/llm-market-bench
docker exec -i market-bench-archive-db psql -v ON_ERROR_STOP=1 -U postgres -d market_bench_archive \
  < supabase/migrations/<timestamp>_monid_lane_health.sql
ssh cv-minipc@minipc docker restart market-bench-archive-postgrest-replica

docker exec market-bench-archive-db psql -U postgres -d market_bench_archive -c "
select lane, last_store_at, last_attempt_at, paused_until, pause_streak, halted_at
  from monid_lane_state order by lane;"
```

Manual one cycle at $0 (a `paused` outcome is legitimate, not a failed deploy):

```sh
cd /home/cv/Documents/Code/llm-market-bench/apps/engine
MONID_API_KEY=… ./.venv/bin/python3 -m ingest.monid_news --once
monid balance   # must stay $1.00
```

## Rollback

- **Order matters:** revert the code before dropping the columns. Reads go through `select("*")` and `.get`, so they tolerate a missing column, but the first `clear_latches` write of the cycle raises `PGRST204` and the cycle aborts **before any search** — the lane fails closed with zero HTTP spend, and the breaker can never advance while the write fails. The reverse order (column dropped under live code) is therefore safe for the wallet but silently stops ingestion until the code is reverted.
- Clear a pause without a deploy: `update monid_lane_state set paused_until = null, pause_streak = 0, last_store_at = now() where lane = 'news';`
- Disable the breaker: `ZERO_YIELD_HOURS = {}` (the lookup is `.get`, so papers and reddit are unaffected).
- The replica restart is required for the web read path only; the lane reaches the primary, whose schema cache is refreshed by the migration's `NOTIFY`.

## Open

- **Accepted risk — reddit yield.** ~3% (1 row in 32 reservations), kept by user decision at 50 fetches/day.
- **Accepted risk — synthesis cadence.** Nine sequential searches add 185–344 s per cycle; D15 bounds the stage at 900 s. Concurrent searches (semaphore of 3) are the next lever.
- **Accepted limitation — the news clock includes papers rows** (fact 19): a papers store can reset it at most once a day. A lane marker in `source` would fix it and change what the page displays; not this round.
- **Deferred — `p_max` + `ORDER BY ord` in `monid_reserve`.** Needed before any fairness scheme is worth implementing.
- **Deferred — a partial index** `(created_at) WHERE source LIKE 'Monid (%'`; the clock read is a 1.5 ms seq scan at 5k rows.
- **Deferred — hash/Jaccard drops are invisible** (`dropped` mixes them with Jev rejections; separating them needs `persist_intraday_news`, a red-line file).
- **Deferred — `fxmacrodata.com/.../releases/<date>`** style release pages are not caught by the rule; adding a `releases` token risks article paths.
- **Deferred — `include_domains` publisher allowlist.**
- **Unmodelled — "one junk row per hour" decay.** The breaker cannot see it (fact 1). If the query rewrite does not lift the store rate, the next change is a relevance signal, not another breaker.

## Changelog

### v3 → v4 (third review round: breaker/design, prefilter corpus, test plan)

| # | Finding | Fix |
|---|---------|-----|
| 1 | D8 named a table that does not exist (`intraday_news`), which would raise every cycle and fail open | `intraday_market_news` (fact 18) |
| 2 | `select max(created_at)` is not expressible (PGRST200, no db-aggregates) | The `.like().order().limit(10)` read, with the empty-result case defined (fact 18) |
| 3 | The clock was not per-lane: reddit and papers rows match the same predicate, so a sibling store resets the ladder and AC6 was unsatisfiable | Reddit excluded by its `Monid (r/` prefix; papers contamination stated and accepted (D8, Open) |
| 4 | `paused_lanes` would `KeyError` on the halted/unconfigured/no-DB early returns, re-creating the invisible halt | Initialised in the cycle dict; every read is `.get` (D9, D12) |
| 5 | The breaker's clock was not pinned to the injected `moment` while every other writer uses the wall clock | D8 states `moment`, and AC6/AC7 assert against `NOW` |
| 6 | The migration had no `IF NOT EXISTS`, no `NOTIFY pgrst`, and an unguarded backfill that would reset a paused lane on re-apply | D17: idempotent DDL, `WHERE last_store_at IS NULL`, `ON_ERROR_STOP` |
| 7 | `ran` had no defined set point, so a zero-store papers run would re-run every cycle | `ran=1` on entry to `ingest_lane` (D9); AC9 asserts both halves |
| 8 | A 900 s stage timeout advanced nothing, hiding the spend | `last_attempt_at` at stage entry; the 6 h ladder still fires because the clock is read from the DB (D8, D15) |
| 9 | Three contradictory statements about the threshold lookup (`None` vs missing vs `{}`) | `.get(lane)`; absent = no breaker; papers simply has no entry |
| 10 | "One indexed read" was false — it is a seq scan | Claim dropped; partial index in Open (fact 18) |
| 11 | "6 h is the user's 12 cycles" contradicted the 35-minute cadence | Restated: 6 h ≈ 10 cycles; the user's 12 cycles assumed 1800 s |
| 12 | The prefilter was inert on non-US results: 1 of 50 rejected, 8 index/listing pages admitted | Extended rule: instagram/threads, `schedules`, `topic`, shallow listings, BoE/RBI/PBoC host-scoped prefixes; replay keeps 34/36 stored, rejects 10/50 US (fact 17) |
| 13 | AC2's fixture had no single-segment URL, so the depth rule it exists to reject could not fail it | The seven literal URLs are in the fact and in the check (fact 16) |
| 14 | AC9 passed at HEAD — nothing measured the `clear_latches` bug | Replaced by the papers-skip check (red test 7) |
| 15 | No AC exercised the database clock, so the counter-based mutation would pass | AC6: persist returns 0 while the DB advanced |
| 16 | AC14 was presence-only | Sums and `cycle_seconds > 0` |
| 17 | `test_trade_broadcast_scope.py` needs two edits, not one | Fact 20, Permitted Paths |
| 18 | The `_candidate` call sites are three, not four | Fact 23, fixture list |
| 19 | `_zero_counters()` would `KeyError` on the merge | Fixture list; merge uses `.get(k, 0)` |
| 20 | `LaneProviderDown`, the 16 h cap, counter interchange, `advisor` scoping and non-object JSON bodies had no tests | Red test 10 plus AC1/AC3/AC5/AC7 checks |

### v4 → v5 (implementation)

Implemented and verified. Four deviations, all forced by a gate the spec did not model:

| # | What happened | Resolution |
|---|---------------|------------|
| 1 | `test_engine_800_loc_hard_ceiling` rejected an 841-LOC `monid_news.py` | The prefilter (constants + `url_junk_reason`) moved to `ingest/monid_url_shape.py` (93 LOC); `monid_news.py` is 774 |
| 2 | The same ceiling rejected a 942-LOC test file | The prefilter, isolation, breaker and health tests moved to `tests/test_monid_yield.py` (407 LOC), importing the fakes from `test_monid_ingest.py` (559) |
| 3 | `test_zero_new_sleep_calls_in_tests` rejected `asyncio.sleep(5)` in the stage-timeout test | Replaced with `asyncio.Event().wait()` — `wait_for` cancels it, so the test still proves the bound without a real sleep |
| 4 | PostgREST `like` wildcard was assumed, not proven | Probed against the live primary from the engine container: both `Monid (*` and `Monid (%` return the 20 newest Monid rows, so `lane_store_clock`'s read is real |
| 5 | The migration was applied to the workstation archive DB | `INSERT 0 2` / `UPDATE 3` on first apply, `INSERT 0 0` / `UPDATE 0` on the second — idempotent, and all three lanes now carry a clock. The MiniPC primary is untouched until deploy |

Verification: `apps/engine` full suite **2 459 passed**; `ruff check` clean on every touched file; `wiki_lint.py` clean (323 pages).

### v5 → v6 (ship gate: two cold reviewers)

Both reviewers returned DO_NOT_SHIP. Every finding below is fixed, and each blocking one is now pinned by a test that was proven red under its mutation.

| # | Finding | Fix |
|---|---------|-----|
| 1 | **BLOCKING** — a cost violation in the **papers** lane never latched `halted_at` (it bypassed `_one`), so a priced papers call retried every cycle for the rest of the day. A regression against HEAD. | The halt moved to the cycle-level `except`, with `active_lane` set before each call; `halt_reason` is `papers: …`. `test_cost_violation_in_papers_halts` fails if the lane name is dropped. |
| 2 | **BLOCKING** — deleting `except MonidCostViolation: raise` from `_search_all` or `_fetch_batches` passed the suite: the one invariant the lane exists for had no test. | `test_cost_violation_in_search_halts_and_skips_siblings` and `test_cost_violation_in_fetch_halts`; both fail under the mutation. |
| 3 | **BLOCKING** — AC9's positive half was untested: `if papers["ran"]` → `pass` passed. | `test_papers_run_writes_last_papers_at`. |
| 4 | `paused` counter was never set; a paused cycle logged `paused=0` | `_update_breaker` returns whether it paused; both pause branches set `paused=1` and append the lane. |
| 5 | `LanePaused` health wiring untested | `test_report_health_names_the_paused_lane`. |
| 6 | The reddit clock shared the news window, so a busy news day could hide a dead reddit lane — and a stale read could pause a live one | Reddit is queried on its own `Monid (r/` pattern; a `None` clock now means "nothing newer than the last known store" and still ages. |
| 7 | `provider_down` was set by a reddit-only outage and missed a papers outage | Only the **news** lane sets it. |
| 8 | RBI release URLs (`…BS_PressReleaseDisplay.aspx?prid=…`) and long PBoC article paths were rejected — exactly the publishers the two new queries target | A host-path rule now requires an empty query string; the PBoC rule is a full path match. Two kept URLs added to the test table. |
| 9 | `MonidEndpointNotAllowed` was swallowed as a provider failure | Re-raised alongside the cost violation. |
| 10 | `fetched` could exceed `moving + dropped` when a body arrived keyed by its redirect target | `dropped` counts against the fetch, not the item list. |
| 11 | A paused papers lane was skipped silently and health said ok | Papers joins `paused_lanes`. |
| 12 | Rollback note claimed a missing column fails *open*; it fails **closed** (the first `clear_latches` write raises PGRST204 before any search) | Corrected in Rollback. |
| 13 | AC10/AC11 had no data assertions — dropping a query or restoring reddit to 200/day passed | `test_query_set_and_lane_quotas_are_pinned` asserts nine themes and the 675/45/180 rpc tuples. |

Out of scope, unchanged: a lane producing junk stays green (the breaker measures staleness, not relevance — SPEC Open); the halt also skips the ledger prune; nothing polls `/api/tape/health`.

Final: full suite **2 466 passed**, ruff clean, five mutations verified red.
