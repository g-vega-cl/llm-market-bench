---
tags: [engine, news, intraday, jev, ingestion, catalysts]
category: entity
---

# Intraday News

The intraday news subsystem (`apps/engine/analysis/intraday_news.py`) aggregates live market-moving catalysts during the trading day, screens them through the TypeSafe Jev relevance sieve, persists the survivors, and exposes them to analysis agents via the `get_market_moving_news` tool. It is the real-time counterpart to the scheduled newsletter ingestion — capturing breaking macro prints, Fed remarks, and wire headlines as they happen.

## Event Aggregation

`fetch_raw_intraday_events()` pulls from three sources and normalizes them into a common event shape (`headline`, `summary`, `source`, `url`, `tickers`, `event_timestamp`, `source_id_hash`, `context`):

- **FMP Macro Calendar** — today's economic releases with `High`/`Medium` impact or `RELEASED` status, formatted with actual/estimate/previous/surprise values. Tagged with `SPY`, `QQQ`, `TLT`.
- **Alpaca Benzinga Wire** — real-time news via `NewsClient` (last 24h, requires `ALPACA_API_KEY`/`ALPACA_SECRET_KEY`). A symbol-filtered request that returns nothing is retried once without the filter, because a single-ETF filter (e.g. `SPY`) can legitimately match no wire items and would otherwise starve the trader silently.
- **Polygon Wire** — recent reference news via the Polygon `/v2/reference/news` endpoint (requires `MASSIVE_API_KEY`).

## Multi-Source Aggregator (`intraday_news_aggregator.py`)

`apps/engine/analysis/intraday_news_aggregator.py` provides the shared aggregation primitives used by both the scheduled ingest path and the continuous edge daemon:

- **`generate_source_id_hash(headline, source, event_timestamp)`** — deterministic SHA-256 hash of `headline|source|event_timestamp[:19]` (lowercased, stripped). Every provider attaches this hash to each item so downstream upserts are idempotent.
- **`normalize_headline(headline)`** — lowercases, strips punctuation, drops stopwords and tokens of length ≤ 2.
- **`deduplicate_news(items, similarity_threshold=0.5)`** — drops any article whose Jaccard word overlap with an already-seen headline is ≥ the threshold.
- **`fetch_alpaca_news(alpaca_news_client=None, limit=10, symbols="SPY", api_key=None, secret_key=None)`** — fetches the Alpaca Benzinga wire. When no client is passed (or it lacks `get_news`), it lazily constructs a `NewsClient` from the supplied keys or the ambient `ALPACA_API_KEY`/`ALPACA_SECRET_KEY`. The symbol-filtered request is followed by one unfiltered retry when it returns zero articles — the 2026-11-30 audit found the trader had received nothing from this wire for 14 days because `symbols="SPY"` matches no Benzinga tags (live probe: unfiltered 10 rows, `AAPL` 9, `SPY` 0). Each article carries `url`, `tickers` (from `item.symbols`), and `source_id_hash`.
- **`fetch_polygon_news(http_client, api_key, limit)`** — Polygon reference news; each article carries `url` (`article_url`), `tickers`, and `source_id_hash`.
- **`fetch_fmp_news(http_client, api_key, symbols, limit)`** — FMP stable stock news; normalizes `publishedDate` (space-separated → ISO `T…Z`), and attaches `url`, `tickers`, and `source_id_hash`.
- **`aggregate_intraday_news(..., alpaca_api_key="", alpaca_secret_key="", ...)`** — fans the three providers out with `asyncio.gather(..., return_exceptions=True)`, keeps only list results, deduplicates, and backfills `source_id_hash` on any item missing one. Each provider fails soft on missing keys, non-200 responses, or exceptions.

### FMP Ticker Attribution (Per-Article Resolution)

`fetch_fmp_news` queries FMP with a comma-separated multi-symbol universe (typically `SPY,QQQ,NVDA,TSLA,…`), but a single response article is usually about exactly one company. Attributing the whole queried universe to every headline polluted downstream ticker-scoped retrieval (memory matching, Recipe Studio `news` blocks, and per-ticker analysis agents all saw unrelated symbols). Tickers are therefore resolved per article, in priority order:

1. **Provider symbol** — if the response row carries a `symbol` field, that single uppercased symbol is used verbatim.
2. **Single-symbol query** — when the caller queried exactly one symbol, that symbol is used (FMP returned it by construction).
3. **Whole-word text match** — otherwise only queried symbols that appear as a whole word (`\b<SYMBOL>\b`, case-insensitive) in `"<title> <summary[:250]>"` are kept. A headline that never names a queried ticker yields an empty `tickers` list rather than a false-positive broadcast.

`source_id_hash` is unaffected (it hashes `headline|source|timestamp` only), so re-attribution never creates duplicate rows.

## Deduplication

Every event gets a deterministic SHA-256 `source_id_hash` derived from `headline|source|event_timestamp[:19]` (lowercased, stripped). `fetch_raw_intraday_events()` collapses duplicates within a batch, and `sync_intraday_market_news()` queries existing hashes in Supabase to skip already-stored items. The hash is the table's unique key, so upserts are idempotent.

## Jev Relevance Sieve

Each new candidate is evaluated by `evaluate_news_with_jev()` against the OpenRouter Decisions API (`https://openrouter.ai/api/alpha/decisions`) using the `JEV_MODEL`. The single `market_relevance` question classifies the headline as `MARKET_MOVING` or `NOISE` with a confidence score. See [[concepts/jev-news-sieve]] for the classification criteria and threshold logic.

Evaluation runs concurrently under an `asyncio.Semaphore(3)` and only the first 10 new candidates per sync are screened. All successfully evaluated items (`confidence > 0`) are persisted to the `intraday_market_news` table with `jev_choice` set to `MARKET_MOVING` (when choice is `MARKET_MOVING` and confidence ≥ 70) or `NOISE` (see [[entities/database]]). Storing `NOISE` records prevents re-evaluating the same rejected headlines on subsequent 5-minute polling cycles.

## Edge Persistence, Noise Filter & Jev Cost

- **Noise filter**: `is_noise_headline()` in `apps/engine/analysis/intraday_news_aggregator.py` drops law-firm class-action solicitations and "Market Size, Share … Forecast" press releases from every provider before deduplication.
- **Vetted persistence**: `persist_intraday_news()` in `apps/engine/trading/intraday_news_store.py` (colocated test: `apps/engine/trading/test_intraday_news_store.py`) runs every 5-minute cycle. It skips hashes already stored, drops headlines Jaccard-similar to any stored in the last 24h, pins released `FMP Macro Calendar` prints (`is_scheduled_macro_release`: source is the macro calendar and the headline carries an `Actual`), then calls Jev once per remaining item (`Semaphore(3)`). Both `MARKET_MOVING` (≥ 70 confidence) and `NOISE` evaluations are stored with their real confidence so rejected headlines are never re-evaluated on future cycles; AI agent readers (`get_recent_vetted_news`, 30m news synthesis, and conversational Q&A grounding) filter strictly to `jev_choice = "MARKET_MOVING"`.
- **Macro releases bypass the sieve**: a released macro print is stored as `MARKET_MOVING` with confidence `100` without an LLM call. The 2026-11-30 audit found the 70-confidence cutoff misjudging real prints (Dallas Fed miss at 69 → `NOISE`, 3-month bill surprise at 57 → `NOISE`, Chicago PMI beat at 79 → `MARKET_MOVING`), and the trader had been left with 1–2 vetted headlines per session for five straight days.
- **Cost tracking**: each cycle logs `Intraday news Jev calls: N, market-moving kept: M, noise stored: K, macro releases pinned: P`. Summing `N` over the logs gives the OpenRouter call count for a period; `P` is free.
- **Kill switch**: `INTRADAY_NEWS_JEV_VETTING=false` stops all Jev calls from this path; items are then stored with `jev_choice="UNVETTED"` and `jev_confidence=0`.

## Sync & Caching

`sync_intraday_market_news(force=False)` is the entry point. It enforces a 15-minute freshness guard (`DEFAULT_SYNC_COOLDOWN_SECONDS = 900`): if the newest stored record is younger than the cooldown, it returns the cached rows without re-fetching. `force=True` bypasses the guard. If no `OPENROUTER_API_KEY` is configured, evaluation defaults to `NOISE` and nothing is stored.

## Agent Tool

`execute_get_market_moving_news_tool(limit=8, force_refresh=False)` formats the vetted records into a markdown briefing (timestamp in ET, impact choice + confidence, source, tickers, context). The limit is clamped to 1–20. It is registered as the `get_market_moving_news` tool in the canonical registry and dispatched through `TOOL_DISPATCH_TABLE`; the thin wrapper lives in `tools/news_memories.py`. See [[entities/tool-registry]].

The web `/chat` gateway exposes the same vetted rows to users through its `get_recent_market_news` tool (last-24h `MARKET_MOVING` headlines plus `market_feeling.news_summary`) and allowlists `intraday_market_news` in `query_database_table`; see [[entities/investment-chat-gateway]].

## Pipeline Integration & Continuous Edge Ingestion

- **Scheduled Ingest Runs**: `run_ingest()` in `apps/engine/pipeline/runner.py` calls `sync_intraday_market_news(force=False)` after dust cleanup and before the ingest/snapshot stage. Failures are logged as warnings and do not abort the pipeline. See [[entities/pipeline]].
- **Continuous 5-Minute Edge Ingestion**: The 24/7 `live-spy-trader` daemon calls `aggregate_intraday_news()` every 5 minutes across Alpaca Benzinga wire, Polygon reference news, and FMP stable stock news, plus `aggregate_crypto_news()` for `BTC/USD` across FMP `/stable/news/crypto` (`BTCUSD`) and Polygon `/v2/reference/news?ticker=BTC`. Deduplicated items are persisted to `intraday_market_news` with `source_id_hash` conflict guards via `persist_intraday_news()` (see [[entities/live-agent-trader]]). Monid (`NEWS_QUERIES` + `REDDIT_QUERIES`) and Firecrawl (`FIRECRAWL_NEWS_QUERIES`) also include Bitcoin catalyst queries.
- **30-Minute AI News Synthesis**: `run_news_synthesis_worker_loop()` in `apps/engine/trading/runner.py` periodically gathers recent breaking news and prompts the local Strata / free proxy cascade (`query_multi_tier_llm`) to generate a 2-3 sentence institutional market summary, saving it into `market_feeling.news_summary` to feed `/chat` (`get_recent_market_news`) and `/live-trader` market synthesis. Each wire bullet carries a detail suffix: `ingest/firecrawl_bodies.py::fetch_body_excerpts` scrapes up to 3 article bodies through the self-hosted Firecrawl (400-char excerpt anchored on the article heading/title, 6h in-memory cache, no-op when `FIRECRAWL_BASE_URL` is unset, fail-soft), and rows without a scraped excerpt fall back to their stored 240-char wire `summary`.

## Research Lane (last30days)

The wire above answers "what happened"; the research lane answers "what the crowd believes". Four runs per session day (08:00, 11:00, 14:00, 16:30 ET, plus one Saturday) execute the `last30days` skill on this workstation over standing lanes (index positioning, 0DTE/options flow, Fed and rates expectations, sector rotation) with the day's real movers and released macro prints appended as a dynamic tail. `apps/engine/scripts/ingest_research.py` stores the run through `apps/engine/analysis/research_ingest.py`.

- **Three row shapes in one corpus**: `RESEARCH_BRIEF` (prose, one per run, full text in `summary`), `RESEARCH_CLAIM` (3-6 standalone claims, `jev_confidence` = relevance 0-100, `metadata.support_urls` and `metadata.support_hashes` naming the receipts), and the wire's own `MARKET_MOVING`/`NOISE`.
- **Real receipts**: `public.intraday_news_raw` keeps source text one row per item, unique on `(source_id_hash, content_hash)`, so an edited thread lands a new version instead of overwriting what a claim cited. The item identity includes the source, so two outlets republishing the same link keep separate attributions. Service-role only — it carries scraped usernames.
- **Run receipts**: `public.research_runs` stores slot, topic, engine plan, per-lane `source_status` and counts, so a silently dead lane is visible instead of inferred.
- **Redundancy**: claim text hash, 7-day Jaccard at 0.6, and a URL-subset check — a claim whose supporting URLs are all already cited by a stored claim is the same evidence reworded and is suppressed.
- **Consumers**: the 30-minute synthesis reads both wire and claims (claims labelled unverified), and the trader prompt carries up to three claims in a `COMMUNITY SIGNAL (unverified retail opinion, not fact)` section, cached for five minutes. Claims expire from the prompt after 24 hours but stay in the table.
- **Untrusted text**: claim text, source labels and wire headlines are attacker-influenced. `core/prompt_safety.py` flattens them to one line, strips control/zero-width characters and `#`/backtick markers, truncates source labels at the first disallowed character, and caps fields at 200 chars before they become prompt bullets — scraped text cannot forge a `###` section. The writer applies the same flattening plus per-run caps (25 claims, 200 receipts, 64 KB per body, 2 MB per payload) and chunks upserts, marking a run `partial` when a batch fails instead of reporting `ok`.
- **Prompt slot capture**: the reader returns at most one claim per run, so a single flood run cannot fill all three slots.
- **Watchdog**: a slot checker alerts after two consecutive missed slots (silent for the lane's first day); a 17:05 ET line reports runs, new claims and suppressions.

## Monid Free-Tier Lane

`apps/engine/ingest/monid_news.py` (colocated tests: `apps/engine/tests/test_monid_ingest.py`) adds a fourth, non-wire source: long-tail institutional commentary, central-bank and academic research, non-US macro prints, and bot-walled article bodies, reached through Monid's `$0` gateway endpoints. It rides the existing thirty-minute synthesis loop — `_ingest_monid_stage()` runs inside `run_news_synthesis_worker_loop()` **before** `synthesize_recent_news()`, so new items land in the same brief.

- **$0 by construction.** Every request targets a literal `(provider, endpoint)` tuple in `MONID_FREE_ENDPOINTS` (`tinyfish /free/search`, `tinyfish /free/fetch`, `sft /free/reddit/search`); a pair outside the set raises before the request is made. Every response's `price.amount.value` and billed amounts must be exactly zero, and a *missing* price is a violation, not an assumption of free. A violation writes `halted_at` to `monid_lane_state` and stops the lane until a human clears it.
- **Ledger before fetch.** `public.monid_fetch_ledger` records a candidate URL before the article is paid for (`canonical_url` primary key, `lane`, `state` in `reserved`/`spent`/`failed`/`spent_unknown`, `reserved_at`, `spent_at`). `public.monid_lane_state` holds the halt flag plus the persisted daily latches (`last_prune_at`, `last_papers_at`, `zero_insert_streak`), which must survive a container recreate.
- **Atomic quota.** `monid_reserve(p_lane, p_urls, p_quota)` takes a per-lane advisory lock, expires `reserved` rows older than fifteen minutes (a lease, so a mid-cycle restart cannot strand a URL as permanently reserved), counts today's rows across all four states, and inserts only up to the remaining quota. Only the URLs it returns may be fetched, so two processes cannot both pass the cap.
- **Budget.** 1,000 URL fetches/day per workspace, ten per call; sub-quotas `news` 750 / `reddit` 50 / `papers` 200, each stopped client-side at 90% (675 / 45 / 180). The news allocation absorbed the reddit lane's, which spent 32 reservations to store one row.
- **Vetting unchanged.** Survivors go through `persist_intraday_news(..., only_choices=("MARKET_MOVING",))`, so they pass the same Jev sieve, 24-hour Jaccard dedupe and hash pre-check as the wire. The allowlist also covers the `UNVETTED` branch: with `INTRADAY_NEWS_JEV_VETTING=false` the web renders anything that is not `NOISE` as a catalyst, so a Monid `NOISE` row must never be stored. Papers are the exception and use `forced_choice=RESEARCH_CLAIM` instead (see Lanes), which skips Jev and cannot produce `MARKET_MOVING` or `UNVETTED` at all.
- **Timestamps.** ISO, RFC 2822 and relative publisher dates are normalised to UTC; an *absent* date falls back to the search-window start (never `now`), while a present-but-unreadable one drops the item; items older than 24 hours or dated in the future are dropped; batch fallbacks are offset by index, so ten items cannot share one arbitrarily tie-broken timestamp in the fifteen-row brief.
- **Lanes.** `news` and `papers` use `tinyfish /free/search` (`domain_type` `news` / `research_paper`); `reddit` uses `sft /free/reddit/search` and is attributed as `Monid (r/<subreddit>)`. The query parameters are mutually exclusive per corpus: `news` sends a freshness window (`recency_minutes`), `papers` sends publication-year bounds (`pub_year_min`/`pub_year_max`), because the endpoint answers the freshness window for `domain_type=research_paper` with a per-domain rejection. Papers are a **knowledge corpus, not news**: the provider returns a publication *year* and no date, so the lane stamps them from `KNOWLEDGE_PUBLISHED_AT` (`2015-01-01Z`, offset by index — the stated assumption that all papers predate 2015), the 24-hour `MAX_AGE` floor does not apply to them, and they are attributed `Monid paper (<venue>)`. They persist under `jev_choice=RESEARCH_CLAIM` (`persist_intraday_news(forced_choice=…)`), skipping the market-moving sieve, so a paper cannot displace a catalyst in the fifteen-row brief; that is the same choice the research lane writes and the same block `synthesize_recent_news()` reads.
- **Queries.** Nine news themes per cycle: four US macro (`stock market today`, Fed decision, CPI, Treasury yields) and five non-US (ECB, BoJ, PBoC stimulus, UK CPI/BoE, India RBI). Every `tinyfish` search also sends `purpose`, the endpoint's documented ranking signal.
- **Junk filter before the ledger.** `url_junk_reason()` rejects a URL by shape — host suffix (Facebook, Instagram, pure-calendar hosts), exact path segment (`economic-calendar`, `quote`, `topic`, `mpmsche_minu`), a two-segment listing (`/central-banks`), or one of three central-bank release prefixes — *before* `monid_reserve` is called, so junk costs no quota. It deliberately has no path-depth or opaque-ID rule: 7 of the 36 stored rows are single-segment slugs. Rejections log as `filtered_shape`, separately from `dropped_candidate` (missing title, stale or future date).
- **Failure isolation.** One failed search costs that query (`searches_failed`), not the cycle; a batch fetch failure costs that batch. Both `_post` and `_poll` turn a non-JSON gateway body into a `MonidLaneError` naming the status and the first 200 chars — `response.json()` on an HTML error page used to kill a cycle after the fetches were already spent.
- **Dead-lane breaker.** `last_store_at` is read from `intraday_market_news` (not from the persist return value, which is also 0 for a hash/Jaccard duplicate), per lane: reddit rows are identified by their `Monid (r/` source prefix. Six hours without a store pauses the lane for an hour, doubling to 16 h while it stays dead; any store resets it. Reddit's threshold is 168 h and `papers` has none. `last_attempt_at` records the attempt, so a paused lane is distinguishable from a dead daemon.
- **Health.** Reported under its own `news_monid` key, so a lane failure cannot mark the `news` synthesis healthy; a per-URL `bot_blocked` is data, not a loop failure. The entry reads `LanePaused:<lanes>`, `LaneHalted` (the spend guard firing — previously indistinguishable from green), `LaneProviderDown` (every query failed), or `ok`.
- **Configuration.** One environment variable, `MONID_API_KEY` — the lane runs whenever it is non-empty. See [[concepts/env-vars-for-secrets-only]].
- **Treg X Catalyst Lane (`apps/engine/ingest/treg_news.py`).** Pulls free-tier X/Twitter macro and market catalyst posts through Monid alongside the `news`/`reddit`/`papers` lanes, sanitizing and persisting Jev-vetted `MARKET_MOVING` items via `persist_intraday_news(..., only_choices=("MARKET_MOVING",))`.

## Workstation Firecrawl & Agent-Reach Lanes

- **Self-hosted Firecrawl (`docker/firecrawl/`)**: Runs `api`, `playwright-service`, `redis`, `rabbitmq`, `nuq-postgres`, and `searxng` (JSON enabled) on the primary workstation (`127.0.0.1:3002`), gated by `FIRECRAWL_BASE_URL` in `core/config.py`. `execute_web_search_tool` (`tools/news_memories.py`) tries Firecrawl `/v2/search` first and falls back to DuckDuckGo HTML / FMP. `apps/engine/ingest/firecrawl_news.py` (`--once`) filters junk/stale URLs and persists `MARKET_MOVING` items via `persist_intraday_news`; `apps/engine/ingest/firecrawl_bodies.py` provides the excerpt scraper used by the 30-minute synthesis loop.
- **Agent-Reach (`apps/engine/ingest/agent_reach_ingest.py`)**: Wraps the workstation `agent-reach` CLI (`rss.feed`, `youtube.transcript`) with zero-cookie channels and persists structured `RESEARCH_CLAIM` + `intraday_news_raw` receipts through `analysis/research_ingest.py`.

## Related

- [[concepts/jev-news-sieve]]
- [[concepts/env-vars-for-secrets-only]]
- [[entities/live-agent-trader]]
- [[entities/research-lane]]
- [[entities/database]]
- [[entities/tool-registry]]
- [[entities/pipeline]]
- [[entities/economic-releases]]
