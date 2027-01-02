---
tags: [triage, verification, debt, workflow]
category: entity
---

# Triage Inbox

Quarantine queue for unverified `OUT-OF-SCOPE` observations surfaced by Tier 7 cold reviews during unrelated feature branches (`.agents/skills/verify/SKILL.md`, `.agents/skills/ship/SKILL.md`).

This page is **not** `ROADMAP.md`. `ROADMAP.md` stays product-focused, while this inbox catches pre-existing code or doc suspicions without polluting feature diffs or turning unverified reviewer guesses into roadmap work.

## Rules

1. **Sanity-checked before entry**: Before `/ship` appends an item here, the agent checks the cited `file:line` and QMD once to drop obvious false positives.
2. **Cap 3 per branch**: Keep entries one line each using the format below.
3. **Dispose cleanly**: When a future branch touches the area (or during periodic review), either delete the line as a false alarm, fix it in a dedicated bugfix branch, or promote it to a real spec. Completed or refuted items are deleted rather than struck through.

Format:
`- [ ] [UNVERIFIED] path:line — <1-sentence claim> (noticed <YYYY-MM-DD> during <branch>; <how it was checked or where the fix lives>)`

Drop the `[UNVERIFIED]` tag once the claim has been reproduced or checked at the cited `file:line`. A refuted item is deleted; an entry whose fix is in flight on a named branch keeps its line until that branch lands.

## Pending observations (verified)

- [ ] `apps/engine/execution/system_portfolios.py`:232 — `execute_system_sector_rebalance` has no production caller outside tests (`test_system_portfolios_idempotency.py`); fixed `T13:30:00Z`/`T20:00:00Z` literals remain absent (verified 2027-01-01).
- [ ] `apps/engine/ingest/monid_news.py`:669 — early return on `halted_at` skips the 90-day `monid_fetch_ledger` `prune()` at `:716`; side effect is undocumented in docstring (verified 2027-01-01).
- [ ] `apps/engine/scripts/generate_schema_docs.py`:36 — decisions-status list omits `REJECTED_STALE_QUOTE`/`REJECTED_POSITION_CAP`/`EXECUTED_DRY_RUN` and lists deprecated `REJECTED_PRICE_DEVIATION`/`REJECTED_LIMIT_PRICE` unqualified vs `raw/docs/database-schema.md` (verified 2027-01-01).
- [ ] `apps/web/src/config/how-it-works.json`:22 — still cites `16 key assets` while `MACRO_TICKERS` (`apps/engine/core/macro_tracker.py`:14-44) holds 24 tickers (`Contrarian Agent`/`Skeptical Audit` already removed; verified 2027-01-01).
- [ ] `apps/engine/local_autoresearch/runner.py`:57 — `DEFAULT_ARTIFACT_PATH` hardcodes a `/home/cv/` path (verified 2027-01-01).
- [ ] `apps/engine/tasks/sector_predictor.py`:320 — non-instructor branch upserts `UNKNOWN`/`75.0` defaults without validating `required_keys` against `SectorPredictionResponse` (verified 2027-01-01).
- [ ] `apps/engine/tasks/backtest_autoresearch.py`:647 — offline SQLite backtest constructs `Portfolio(owner_id=d.model_name)` instead of the version-free portfolio slot (verified 2027-01-01).
- [ ] `apps/engine/execution/mtm_loop.py`:123 — 5-minute loop calls `get_quotes(tickers, force_refresh=True)` with no FMP quota budget or 402 alerting (verified 2027-01-01).
- [ ] `apps/engine/trading/live_intraday_agent.py`:93 — reads only in-process `_LATEST_NEWS_SYNTHESIS` with no DB fallback after a fresh process restart (verified 2027-01-01).
- [ ] `apps/engine/trading/live_intraday_agent.py`:147 — calls `persist_intraday_news` (also `apps/engine/trading/live_btc_agent.py`:283) without `only_choices`, storing `NOISE` rows beside `MARKET_MOVING` (verified 2027-01-01).
- [ ] `apps/engine/trading/runner.py`:303 — `run_news_synthesis_worker_loop` never accepts or forwards `limit` to `synthesize_recent_news` (verified 2027-01-01).
- [ ] `apps/engine/scripts/update_prices.py`:113 — `_run_picks_portfolio_hook` docstring still claims `alpaca_status='NO_MIRROR'` / `drain_unattested_trades`-only while close legs attest inline via `_attest_legs` (verified 2027-01-01).
- [ ] `apps/engine/requirements.txt`:10 — leaves `openai`, `google-genai`, and `httpx` unpinned vs `apps/engine/requirements.lock` (verified 2027-01-01).
- [ ] `apps/web/src/features/leaderboard/lib/significance-summary.ts`:168 — `formatSignificanceLines` is test-only dead code rendering `${liveDays}/${daysNeeded} sessions` (verified 2027-01-01).
- [ ] `specs/daily-spy-session/verify_close.py`:92 — filters trades by UTC date prefix (`str(t["executed_at"])[:10] == DAY`) rather than ET session date (verified 2027-01-01).
- [ ] `apps/web/src/features/autoresearch/components/ExperimentList.tsx`:86 — renders routine `colorScheme="accent"` soft badges on `Pull` and `formatTrackLabel(exp.track_id)` (verified 2027-01-01).
- [ ] `apps/web/src/features/daily-predictions/pages/DailyPredictionsBacktestPage.tsx`:212 — nests a `.paper-card` inside an outer `<Card>` (verified 2027-01-01).
- [ ] `apps/web/src/features/daily-predictions/components/MarketContextViewer.tsx`:82 — `<Button size="sm">` `py-1.5` overrides `p-3` vertically due to plain `clsx` `cn()` (`font-bold` half resolved; verified 2027-01-01).
- [ ] `apps/web/src/features/leaderboard/lib/arena-timeline.ts`:29 — palette slot 5 (`#6b3fa0`) sets `swatchClass: 'bg-ink'` (`#1e1b2e`) instead of a matching swatch color (verified 2027-01-01).
- [ ] `apps/web/src/features/leaderboard/components/ArenaReceiptsTape.tsx`:171 — copy still reads `Latest Top 5 fills up to ...` and `All Top 5` though chart payload includes all active portfolios (verified 2027-01-01).
- [ ] `apps/web/src/features/leaderboard/pages/LeaderboardPage.tsx`:138 — `computeSwapSessionIndices` compares full `dailyTop5[sessionDate]` sets rather than top-5 rotation (verified 2027-01-01).
- [ ] `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.tsx`:366 — `AuditGateFilter`/`gateOptions` omit `DECAYING` while rows can render a `DECAYING` Badge (verified 2027-01-01).
- [ ] `apps/engine/execution/market_cache.py`:173 — `get_history` requires `len(res.data) >= days * 0.7`, missing multi-month US trading-day histories (~252/365 = 0.6904) (verified 2027-01-01).
- [ ] `apps/web/src/routes/__root.tsx`:366 — uses `sm:` breakpoint classes (`sm:px-1`, `sm:text-sm`, `sm:gap-4`, `sm:px-6`, `sm:px-3`) against `.agents/rules/design-spec.md` §3 (verified 2027-01-01).
- [ ] `apps/web/src/features/reasoning/components/DataCard.tsx`:26 — lines 26 and 49 carry `uppercase tracking-wider` on `<h6>` labels (verified 2027-01-01).
- [ ] `apps/web/src/features/autoresearch/components/daily-score/DailyAuditLedger.tsx`:51 — nine `<div>` subheadings still carry `uppercase tracking-wider` (verified 2027-01-01).
- [ ] `apps/web/src/features/market-overview/pages/MarketOverviewPage.tsx`:219 — `<h1>` text is hardcoded uppercase `MARKET OVERVIEW` (verified 2027-01-01).
- [ ] `packages/database/database-types.ts` — missing `etoro_orders` table from `db/migrations/20261224103000_etoro_orders.sql` (sync via `scripts/check_types_drift.sh --write`; verified 2027-01-01).
- [ ] `apps/web/src/features/home/components/spy-candlestick-d3.ts`:192 — `drawVolumeBars` uses pale `#bbf7d0`/`#fecaca` at `opacity: 0.6` on the cream background (verified 2027-01-01).
- [ ] `apps/web/src/features/portfolios/components/TradesTable.tsx`:315 — wraps routine realized P&L % in `<Badge>` against `.agents/rules/design-spec.md` §5 (verified 2027-01-01).
- [ ] `apps/engine/trading/runner.py`:203 — live BTC `agent_turn` payload omits ISO timestamp fields (web anchors from SSE envelope `updated_at`; verified 2027-01-01).
- [ ] `apps/engine/autoresearch/live_trader_context.py`:225 — `fetch_track_window_data` `trades` query is unbounded ascending and can hit PostgREST's 1,000-row cap (`price_history` half resolved; verified 2027-01-01).
- [ ] `apps/engine/cli/audit.py`:74 — `open_model_epoch` queries `portfolios` without `cohort = 'benchmark'`, so `endswith(f"-{normalized}")` matches `swarm-mirror-<slot>` (verified 2027-01-01).
- [ ] `apps/engine/cli/recap.py`:206 — `build_daily_recap` reads all `portfolios` without filtering `cohort = 'benchmark'` (verified 2027-01-01).
- [ ] `apps/engine/autoresearch/live_trader_metrics.py`:34 — `exposure_cap=0.20` trails live `TARGET_ALLOCATION_PCT = 0.25` (verified 2027-01-01).
- [ ] `apps/web/src/features/leaderboard/components/ArenaReceiptsTape.tsx`:202 — `SHORT` falls into `else sellCount += 1`, styles as `danger`, and lacks a `SHORT` side filter (verified 2027-01-01).
- [ ] `apps/web/src/features/leaderboard/components/CohortDistributionPlot.tsx`:229 — hit `<circle>` remains `r={14}`, and `apps/web/src/features/leaderboard/pages/LeaderboardPage.tsx`:247 16s replay rAF does not branch on `prefers-reduced-motion: reduce` (verified 2027-01-01).
- [ ] `apps/engine/memory/store.py`:286 — `retrieve_for_decision` maps `"POST_MORTEM": "POST_MORTEM"` instead of `"POST MORTEM"` and `retrieve_context_batch` (`:393`) renders every non-`TAIL_RISK` type as `MARKET EVENT` (verified 2027-01-01).
- [ ] `apps/engine/tasks/max_pain_task.py`:68 — direct FMP HTTP callers (also `apps/engine/tasks/pead_drift_task.py`:63, `apps/engine/tasks/future_forces_task.py`:40, `apps/engine/tasks/smid_compounder_task.py`:46, `apps/engine/local_autoresearch/historical_downloader.py`:184) do not normalize slash crypto pairs (verified 2027-01-01).
- [ ] `apps/web/src/features/leaderboard/components/ArenaReceiptsTape.tsx`:258 — fixed `h-128` scroll viewport clips the third receipt card mid-line (verified 2027-01-01).
- [ ] [UNVERIFIED] `apps/web/src/features/home/hooks/useLiveTapeStream.ts`:180 — pre-existing uncancelled async `requestTape()` on empty-bars mount can apply stale results if `ticker` changes while in flight (noticed 2027-01-01 during `feat/retro-best-practice-fixes`; cold review finding, not reproduced).
- [ ] `apps/engine/core/prompt_safety.py`:44 — `sanitize_prompt_source` falls back to `"community"` when `source` is empty or starts with a disallowed char, which mislabels wire news sources (noticed 2027-01-01 during `feat/live-news-enrichment`; verified at `:44`).
- [ ] `apps/engine/ingest/firecrawl_bodies.py`:130 — caches `""` for `EMPTY_CACHE_TTL_SECONDS` (30m) on transient Firecrawl failures/timeouts without backfilling from URL #3+ when #1-#2 are cached empty (noticed 2027-01-01 during `feat/live-news-enrichment`; verified at `:130-156`).
- [ ] `apps/engine/analysis/intraday_news.py`:241 — `get_recent_vetted_news` performs synchronous Supabase `.execute()` inside `async def` and lacks an `if not sb:` guard (noticed 2027-01-01 during `feat/live-news-enrichment`; verified at `:241-258`).

## Parked (money, SQL migration, Red-Line, or architecture spec required)

- [ ] `apps/engine/ingest/monid_news.py`:249 — `run_endpoint` raises on non-`COMPLETED` before `assert_free`, leaving an unmeasured billed-failure gap if an error body carries a price (spend-guard design choice; verified 2027-01-01).
- [ ] `apps/engine/tests/test_no_local_supabase_drift.py`:52 — drift scan covers `apps/engine/` and `tests/` only, skipping `specs/` (policy previously declined; verified 2027-01-01).
- [ ] `apps/engine/ingest/monid_news.py`:73 — `ZERO_YIELD_HOURS` omits `papers` (1 query/day) and `zero_insert_streak` has no Python writer (deferred in `specs/monid-ingest/SPEC.md`:237; verified 2027-01-01).
- [ ] `db/migrations/20260120000000_create_portfolio_performance_table.sql`:4 — live DB FK cascade mismatch left 348 child `portfolio_performance` rows on delete (`orphan_portfolio_performance` audit check now exists in `apps/engine/core/audit/checks.py`:47; live `pg_constraint` inspection/migration needed; verified 2027-01-01).
- [ ] `apps/engine/execution/portfolio.py`:354 — `Portfolio.execute_trade` sends `p_reason`/`p_reasoning_source` without `p_reasoning_trace` (execution path; coupled with `trades.reasoning_trace` retention; verified 2027-01-01).
- [ ] `db/migrations/20261117140000_add_trades_reasoning_trace.sql`:8 — `public.trades.reasoning_trace` is unconstrained `TEXT` with no length cap or retention policy (verified 2027-01-01).
- [ ] `apps/engine/tools/portfolio.py`:29 — `execute_buy_quantity_tool` enforces only 10% floor and `buying_power` cap with no per-position weight ceiling (engine clamps on execution; order-sizing path; verified 2027-01-01).
- [ ] `apps/engine/execution/stock_picks_trading.py`:280 — `execute_picks_exits` dedupe queries `.eq("executed_at", exit_ts)` against per-second wall-clock `exit_stamp_time`, so dedupe rests on `realized_pnl` (order/money path; verified 2027-01-01).
- [ ] `apps/engine/execution/picks_settlement.py`:33 — `STUCK_LANE_TITLE` writes to `system_audits` only on stranded legs with no positive heartbeat row (observability design choice; verified 2027-01-01).
- [ ] `apps/engine/scripts/update_prices.py`:110 — `_run_picks_portfolio_hook` logs only to stdout with no persistent run-receipt table (`16:00:00` ET stamp fixed via `exit_stamp_time`; verified 2027-01-01).
- [ ] `apps/engine/autoresearch/evaluator.py`:33 — weekly report still labels rejections `"Trade Rejection & Verifier Analysis"` / `"Verifier Reason"` after verifier removal (Red-Line file, requires explicit user sign-off; verified 2027-01-01).
- [ ] `scripts/restore_drill.sh`:150 — drill compares against static `docker/archive/backup/expected_objects.json` rather than dump-time counts recorded in `state.json` (backup contract change; verified 2027-01-01).
- [ ] `docker/archive/nginx.secondary.conf`:85 — server-scope `error_page 502 504 = @upstream_failure` returns one hop-neutral JSON body for read and write failures (`/api/tape/` `proxy_intercept_errors on` is now set; verified 2027-01-01).
- [ ] `db/migrations/20261219140000_trade_reasoning_snapshot.sql`:630 — unused legacy `execute_sector_rebalance` RPC retains 100% single-side fallback (SQL migration on money RPC; verified 2027-01-01).
- [ ] `apps/engine/execution/sector_horizon_trading.py`:54 — horizon state inferred from `portfolio_positions` + `trades` + `session_day_of(executed_at)` (tracked as P1 FSM in `wiki/concepts/state-machines.md`; verified 2027-01-01).
- [ ] `.github/workflows/sector-trade.yml`:4 — still rides GitHub `schedule:` cron with ET window guard turning late fires into `status` no-ops (trading cron migration needed; verified 2027-01-01).
- [ ] `.github/workflows/daily-predictor.yml` (14 scheduled `.github/workflows/` files) — unmeasured for missed GitHub Actions `schedule:` fires after `sync-alpaca.yml` silently skipped (ops/CI audit scope; verified 2027-01-01).
- [ ] `daily-spy-minimax-flash` / `daily-spy-close-minimax-flash` — four older live/archive DB BUY rows each retain `realized_pnl IS NULL` despite matching SELL/COVER rows (live DB money records; verified 2027-01-01).
- [ ] `docker/archive/deploy_secondary.sh`:46 — deployer rsyncs working tree behind dirty-tree gate rather than deploying a pinned commit (`git archive HEAD`) (edge deploy architecture; verified 2027-01-01).
- [ ] `apps/engine/execution/picks_entry.py`:217 — writes trades, positions, and `portfolios` cash/equity in separate PostgREST calls instead of one atomic SQL RPC (money/balance path; verified 2027-01-01).
- [ ] `db/migrations/20261227120000_auto_go_research_swarm.sql`:716 — `get_llm_leaderboard_metrics` falls back to fabricated `10000.00` starting equity when a book lacks an anchor mark (SQL migration/metric spec; verified 2027-01-01).
- [ ] `db/migrations/20261226020000_homepage_header_stats_32_cohort.sql`:56 — `get_homepage_header_stats()` compares live `portfolios.total_equity` against EOD `price_history` SPY bars during open sessions (SQL RPC design; verified 2027-01-01).
- [ ] `sys-pead-drift` `portfolio_performance` row dated 2026-12-17 — historical UTC-date snapshot residue (engine UTC→ET date stamping fixed in `c3e03e56`; live DB cleanup pending; verified 2027-01-01).
- [ ] `packages/config/models.json`:44 — archived-owner list omits `claude-haiku-4-5` present in SQL archive lists (locked by exact-equality migration guards; verified 2027-01-01).
- [ ] `db/migrations/20260416000001_create_market_feeling.sql`:49 — dormant `cleanup_old_market_feelings()` uses a 30-day retention cutoff (SQL migration needed to change; verified 2027-01-01).
- [ ] `db/migrations/20261219140000_trade_reasoning_snapshot.sql`:9 — header comment names `p_reasoning` while signature takes `p_reason` (already-applied Red-Line SQL migration; verified 2027-01-01).
- [ ] `apps/engine/execution/mtm_loop.py`:100 — `_open_short_rows` queries open SHORT trades without pagination (1,000-row cap on balance/MTM path; verified 2027-01-01).
- [ ] `apps/engine/trading/intraday_portfolio.py`:422 — `_auto_flatten_opposite_leg` rounds fractional dust `< 5e-9` to `sell_qty = 0.0` before calling `execute_long_rpc_leg` on `SHORT` auto-flatten (order/balance path; verified 2027-01-01).
- [ ] `apps/engine/execution/alpaca_broker.py`:627 — `submit_limit_order` does not accept `reference_price` (equity-only caller today; order-submission path; verified 2027-01-01).
- [ ] `specs/treg-lane/SPEC.md`:15 — `treg` has no seeded row in `monid_lane_state` (relies on lazy upsert; seeding requires SQL migration; verified 2027-01-01).
- [ ] `specs/treg-lane/SPEC.md`:22 — `treg` lane has no dead-lane zero-yield breaker or daily free-quota accounting (v1 non-goal; needs spec; verified 2027-01-01).
- [ ] `db/migrations/20261202100000_order_attestations.sql`:105 — `attestation_coverage_daily` maps swarm `NO_MIRROR` legs to `not_sent` (SQL view change needs migration; verified 2027-01-01).
- [ ] `apps/engine/scripts/update_prices.py`:33 — `BENCHMARK_TICKERS` stores `BTCUSD` while live portfolios hold `BTC/USD`, splitting cache keys across DB/web/engine (verified 2027-01-01).
- [ ] `apps/free_llm_proxy/discovery.py`:117 — ignores per-model `context_length`/`max_output_tokens` from `/models` (proxy architecture change; verified 2027-01-01).

## Related

- [[entities/verify-skill]]
- [[entities/open-operations-followups]]
- [[concepts/agentic-worktree-spine]]
