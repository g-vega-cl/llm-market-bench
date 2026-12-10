---
tags: [leaderboard, performance, analytics]
category: entity
---
# Leaderboard

The leaderboard system ranks active LLM models, systematic portfolios (`sys-*`), and all public non-archived user bots across `7 Days`, `30 Days`, `90 Days`, and `All-Time` windows.

## 🎯 Architecture & Metrics Computation

### 1. Unified Competitor Population
* **Active LLMs**: Enforced in SQL against the active models in `packages/config/models.json` (`gpt-6-luna`, `claude-haiku-5-5`, `gemini-3.5-flash-lite`, `deepseek-flash`, `MiniMax-M3.1-Flash`).
* **System Portfolios (`sys-*`)**: Active mechanical strategies in `portfolios`, excluding `ARCHIVED_PORTFOLIO_OWNER_IDS`.
* **User Bots**: All public, non-archived, non-template, single-stage `strategy_recipes` (`is_public = TRUE AND archived_at IS NULL AND is_template = FALSE`). `strategy_recipes.is_public` defaults to `TRUE` so every user bot is publicly visible and inspectable.

### 2. Metric Scoring Formulas

#### A. Trading Performance (50% LLM / 70% System & User Bot)
* **Return %**: Calculated relative to starting equity at the beginning of the selected window (falling back to `$10,000.00` when the portfolio/bot launched after window start so day-1 returns are preserved).
* **Return Score**: Linear mapping between `-15.0%` (`0`) and `+15.0%` (`100`).
* **Win Rate**:
  * For portfolios: combined win rate across closed exit trades (`signal IN ('SELL', 'COVER') AND realized_pnl IS NOT NULL`) and currently held open positions (longs in `position_pnl` plus open `SHORT` lots in `trades`), excluding entry `BUY` rows from the denominator; `NULL` (`—` in UI; neutral `50.0` in score) when neither exists.
  * For user bots: pre-materialized combined win rate across closed `paper_trades` (`pnl_net > 0`) in the window and open `paper_positions` (`unrealized_pnl_net > 0`), or `NULL` (`—`) when neither exists.
* **Performance Score**: `(0.7 * Return Score) + (0.3 * Effective Win Rate)`.

#### B. Reasoning Quality (30% LLM only)
* **Conviction Score**: The normalised [[concepts/conviction-points]] term computed from evaluated `daily_predictions` rows over the window (LLMs only; `NULL` / `'—'` for system portfolios and user bots). Verifier approval scoring has been removed (no active verifier).
* **Average Confidence**: Arithmetic mean of self-reported `confidence` scores on `decisions` (informational only; `NULL` / `'—'` for non-LLMs).

#### C. Consistency (20% LLM / 30% System & User Bot)
* **Laplace-Smoothed Daily Return Consistency**: `((pos_days + 2) * 100) / (active_return_days + 4)` over active return sessions in the window where closing equity changed vs. the prior session (`portfolio_performance` or daily-collapsed `paper_equity_curve`), preventing single-day `100%` cliffs and defaulting to `50.0%` when `active_return_days = 0`.
* **Surfaced as Up Days**: both RPCs return the raw counts as `up_days` / `active_days`, and the UI renders them beside the smoothed rate (`9/10 · 78.6%`) with an in-flow legend on `/leaderboard`. A bare percentage read as return stability or a pass-rate, so the counts carry the meaning: sessions the equity line closed green, out of sessions it moved at all (flat days are dropped). No tooltip — the [[entities/design-system]] rules forbid floating explanations.

#### D. Composite Score (0–100%)
* **LLMs**: `(0.5 * Performance) + (0.3 * Conviction) + (0.2 * Consistency)`
* **System Portfolios & User Bots**: `(0.7 * Performance) + (0.3 * Consistency)` (no frozen `50.0` conviction dilution)
* **Idle Bots (zero activity)**: `0.00%` so unrun draft bots sort below active strategies.

### 3. Implementation Components

#### Database Migrations
* `db/migrations/20261125000000_unified_leaderboard_and_public_bots.sql` — Makes all non-archived user bots public by default, adds safe ISO date parser `public._safe_iso_date(TEXT)`, updates `get_llm_leaderboard_metrics` to remove verifier scoring, fix win_rate/consistency, and include sys portfolios + user bots.
* `db/migrations/20261125010000_create_user_bot_leaderboard_stats.sql` — Creates `public.user_bot_leaderboard_stats` with RLS/grants and one-time backfill for existing public non-archived single-stage user bots (7d, 30d, 90d, 0=All-Time windows).
* `db/migrations/20261125020000_materialize_leaderboard_rpc.sql` — Adds `decisions` indexes, updates `get_llm_leaderboard_metrics` to read pre-materialized `user_bot_leaderboard_stats`, includes open SHORT lots in open positions, aligns `total_trades` to closed round-trip exits, returns NULL conviction/confidence for non-LLMs, adds `get_leaderboard_page` (STABLE, GET-routable) for server-side category filtering, sorting, 10-row pagination, counts, and Top 3 podium.
* `db/migrations/20261127120000_leaderboard_up_days_columns.sql` — Adds `up_days` / `active_days` to `user_bot_leaderboard_stats` and backfills them from the daily-collapsed paper equity curves (kept out of the RPC file so request-path SQL never unpacks JSONB).
* `db/migrations/20261127120100_leaderboard_up_days_rpc.sql` — Redefines `get_llm_leaderboard_metrics` and `get_leaderboard_page` to return `up_days` / `active_days` for portfolios (`portfolio_performance` positives) and user bots (materialised stats row). Scoring weights and pagination unchanged; the UI formats the pair itself.
* `db/migrations/20261201130000_leaderboard_sort_rank.sql` — Redefines `get_leaderboard_page` so `rank` is the active-sort position, `score_rank` is the composite position, and the podium stays pinned to the composite Top 3. Contract tests: `db/tests/011_leaderboard_sort_test.sql` via `scripts/test_leaderboard_rpc.sh` (throwaway Postgres 16).
* `db/migrations/20261210120000_leaderboard_active_first_rank.sql` — The page stops ranking on the composite: default `p_sort_by` is `return_pct`, `realized_pnl` joins the accepted sort fields, a new `is_active` column marks rows with a fill or a return day inside the window, inactive rows always sort after every active row, and `rank` is `NULL` for them. The composite score, `score_rank` and `is_podium` remain in the payload for callers that still read them; the UI no longer does.

#### Engine Materializer (`apps/engine/recipes/public_stats.py`)
* `build_bot_leaderboard_window_rows` — Computes pre-materialized 7d/30d/90d/All-Time rows for one public user bot from `paper_cash`, `paper_positions`, `paper_trades`, `paper_equity_curve`, including the `up_days` / `active_days` counts behind `consistency_score`.
* `refresh_user_bot_leaderboard_stats` — Fetches all public non-archived single-stage user bots (paginated), builds window rows, upserts into `user_bot_leaderboard_stats` on `(recipe_id, time_window_days)`.
* Called from `refresh_public_stats` after recipe stats refresh.

#### Types (`packages/database/index.ts`)
* `LeaderboardEntityType = 'llm' | 'system' | 'user_bot'`
* `LLMLeaderboardRow` — adds `display_name`, `entity_type`, `portfolio_id`, `recipe_id`, `is_live`, `rank` (nullable: idle rows carry none) and `is_active`; makes `win_rate`, `average_confidence`, `conviction_score`, `reasoning_quality_score` nullable. `display_name` is **NULL for every system row** (the RPC fills it only for user bots), so any surface that needs the human name must go through `getLeaderboardDisplayInfo` — reading `display_name || model_name` prints slugs like `sys-daily-spy-deepseek-flash`.
* `LeaderboardCategoryCounts` — `{ all, llm, system, user_bot }`
* `LeaderboardPagePayload` — `{ rows, podium, totalCount, counts }`; `podium` is still produced by the RPC but the page no longer renders it.

#### Fetcher (`apps/web/src/features/leaderboard/api/fetch-leaderboard.ts`)
* `fetchLeaderboardPage` — calls STABLE `get_leaderboard_page` RPC via `{ get: true }` with params: `timeWindowDays`, `category`, `sortBy`, `sortDir`, `page`, `pageSize`. Returns `LeaderboardPagePayload`.
* `fetchLeaderboard` — calls STABLE `get_llm_leaderboard_metrics` via `{ get: true }` for backward compatibility (homepage barometer).

#### Route (`apps/web/src/routes/leaderboard/index.tsx`)
* Prehydrates page 1 (`pageSize = 10`, `sortBy = 'return_pct'`) plus `resolveAtmospherePhase(new Date(), 'market-et')` via `Promise.all`, and the 4-hour-cached comparison payload in the same loader so the chart and the cards paint together.

#### Page (`apps/web/src/features/leaderboard/pages/LeaderboardPage.tsx`)
* Renders inside `SceneStage` (`backdropMode="page"`) with `CedarRidgeBackdrop`, `SceneHudControls`.
* Category filter tabs: **All**, **LLMs**, **System**, **User Bots** (with counts from RPC).
* Timeframe switcher: 7d, 30d, 90d, All — one control drives both the standings and the chart, which re-query together (`keepPreviousData` smooths sort/page changes only).
* Equity-curve chart (`PortfolioComparisonChart`, 16 `BENCHMARK_OPTIONS`) is mounted in controlled mode (`selectedIds` / `onSelectionChange` / `hideSelector`): it opens **pre-plotted with the window+category's top 3 by return**, which come from a dedicated `getLeaderboardTopPlotsFn` server read (a second `get_leaderboard_page` call ranked by return, full page wide so unplottable rows cannot shrink the set) — a change of sort never moves the curves. The reader adds series from the cards' Plot buttons and removes them from either the cards or the legend chips (cap 5), and inspection is an in-flow `.voxel-trough` readout rather than a tooltip.
* `LeaderboardPlotLegend` renders **inside the chart card** under the plot: it names each plotted series with its **standings** return and the benchmark's whole-window return; one caveat line states that every curve normalizes at its own first data point, so a bot that started mid-window can end its line away from its chip.
* Server-paginated standings **cards** (`LeaderboardCards`) — max 10 per page, three numbers per card (Return, vs-benchmark delta, Realized P&L) plus rank badge, name link and type badge; sorting moves to a Return / Win / P&L trough (each toggling asc/desc). A plotted card carries `.voxel-card.is-plotted` for its raised background. The table was deleted because at 360 px it hid 638 px of its own columns behind a horizontal scroll box. `equity`, `cash`, `buying power`, `win_rate` and `up_days` are not printed on the index; they live on the detail pages.
* **Full-page top-plots read**: `fetchLeaderboardTopPlots` asks for `LEADERBOARD_PAGE_SIZE` rows even though only three are plotted, because `pickDefaultPlots` drops rows without a `portfolio_id`; a three-row read would leave a cohort with two curves. A cohort that publishes no portfolio-backed row (User Bots) plots the benchmark only and says so in the legend instead of inviting a click.
* **Not plottable**: rows without a `portfolio_id` (user bots) render no plot control and are labelled, never offered as a curve.
* **Idle rows**: a row with no fill and no return day in the window is pinned below every ranked row with a blank rank and the label "No trades this window", so a 0.00% idle bot cannot outrank a bot that lost money. `db/tests/011_leaderboard_sort_test.sql` §7 asserts it.
* `/portfolios` is a 301 to `/leaderboard`; the card grid, `LeaderboardPodium` and `ModelComparison` were deleted when the two indices merged.
* Living backdrop with atmosphere/motion HUD controls.

## Related
* [[entities/database]] — Supabase schema details
* [[entities/web-app]] — Front-end application slice
* [[concepts/living-scene-backdrops]] — `SceneStage` + `CedarRidgeBackdrop` architecture
* [[concepts/system-portfolios]] — Mechanical `sys-*` portfolios
* [[entities/design-system]] — Voxel primitives and equal-height grid rules
* [[concepts/zero-frontend-compute]] — Pre-materialization architecture
* [[concepts/conviction-points]] — Calibrated confidence term
* [[entities/recipe-studio]] — User bots source (`strategy_recipes`)
