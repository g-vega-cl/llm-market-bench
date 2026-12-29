---
tags: [web, ai-predictions, engine, ui]
category: entity
---

# AI Sector Predictor and Model Arena

The **AI Sector Predictor and Model Arena** is a forecasting and benchmarking system designed to predict weekly top-performing sectors and uncorrelated asset pairs for 7d, 30d, 60d, and 90d timeframes, while comparing the predictive accuracy across **DeepSeek Flash**, **MiniMax-M3.1-Flash**, **Gemini 3.5 Flash Lite**, and **GPT-6 Luna**.

---

## 🎯 Architecture & End-State Goals

### 1. Dynamic Reference Universe (Per-Week Isolation)
Rather than hardcoding a comparison universe of 14 sector ETFs, the evaluation engine determines the benchmark assets dynamically based on the week the prediction was made:
* For any prediction, the evaluator looks up the closest historical `correlation_runs` row by matching the `prediction_date`.
* The `tickers` array stored in that correlation run (which lists all 59+ system-tracked assets, including commodities, crypto, and equities) is used as the **reference comparison universe**.
* This aligns evaluation with what the model actually chose from, isolates comparison pools per prediction date, and eliminates dynamic universe leaks between runs.

### 2. Standardized Case-Insensitive Matching
* Both predictions and reference tickers are parsed and coerced to uppercase (via `.upper()`) before comparison.
* Lowercase model outputs (e.g. `["xlk", "xlv"]`) are parsed and correctly scored without causing silent evaluation skips.

### 3. Feedback-Driven Karpathy Ratchet & Calibration Scoring
The Arena prompt evolution follows a strict feedback loop identical to the main investment engine:
1. **Weekly Evaluation**: The runner compiles all predictions with `target_date <= today`, calculates binary outcomes $y_{\text{best}}$ and $y_{\text{worst}}$ (relative to median sector performance), scores each stated probability with [[concepts/conviction-points]] (best pick against `confidence`, worst pick against `worst_confidence`), stores the two-sided Brier score $BS$ as a diagnostic, and marks them `evaluated`.
2. **Weekly Scoring & S&P Alpha Bonus**:
   * Evaluates the best sector percentile score ($S_{\text{best}}$), worst sector percentile score ($S_{\text{worst}}$, where bottom performer in the universe yields 100%), and uncorrelated pair percentile score ($S_{\text{pair}}$).
   * Computes S&P 500 alpha: $\alpha_{\text{SPY}} = r_{\text{sector}} - r_{\text{SPY}}$.
   * Rewards the LLM for beating the S&P 500 benchmark by adding positive alpha points directly to the score:
   $$\text{Base Score} = \text{Average}(S_{\text{best}}, S_{\text{worst}}, S_{\text{pair}})$$
   $$\text{Score}_{\text{prediction}} = \text{Base Score} + \max(0, \alpha_{\text{SPY}})$$
   $$\text{Score}_{\text{weekly}} = 0.90 \times \text{Average}(\text{Score}_{\text{prediction}}) + 0.10 \times \text{Conviction Score}$$
   * Conviction is the normalised [[concepts/conviction-points]] term; the former $\text{Mean Brier} \times 50.0$ penalty is gone. Brier remains a stored diagnostic.
3. **Database Metrics Tracking**: The `metrics` JSON column of the prompt variant that was active during that week is updated in `prompt_experiments` with `{"score": weekly_score}`.
4. **Ratchet Decision (Sample-Guarded Baseline)**:
   * The baseline ceiling is no longer a raw `max(score)` over every stored `SECTOR_PREDICTOR_PROMPT` variant. `run_predictor_autoresearch_for_model()` delegates to `select_baseline_candidate(all_variants, parent_tag)` from `apps/engine/core/conviction_scoring.py`.
   * **`MIN_BASELINE_SAMPLE = 5`** — a variant must carry at least five evaluated predictions (`metrics.predictions_evaluated`) before it may set the ceiling. A single lucky call (one correct 99% prediction scores ~98/100) can no longer become an unreachable hurdle that forces a revert every cycle.
   * **Shrinkage toward neutral** — each candidate's stored score is shrunk by `shrunk_baseline_score(score, n) = 50 + (score − 50) × n/(n + 10)`, so five calls retain only a third of their apparent edge and twenty retain two thirds. Variants with a missing sample count shrink fully to the neutral 50 prior and therefore cannot pin the ratchet.
   * The comparison variant (the parent/active tag) is always excluded from its own ceiling. If no variant clears the sample guard, no ceiling is set and the parent prompt's own score remains the comparison point.
   * If the current week's score beats that shrunk ceiling, a new baseline is established; if it underperforms, the active prompt variant is reverted to the baseline variant (`revert_to_baseline()`) before mutating. The same guard is used by the Daily SPY predictor loop (`apps/engine/tasks/daily_autoresearch.py`).
5. **Prompt Sandwich Architecture & Mutation Isolation**:
   * The sector predictor prompt is split into three sections: `SECTOR_PREDICTOR_CONSTRAINTS_HEADER` (role/context), `SECTOR_PREDICTOR_MUTABLE_STRATEGIES` (analytical instructions), and `SECTOR_PREDICTOR_CONSTRAINTS_FOOTER` (required JSON schema with `predicted_sector`, `predicted_worst_sector`, and `predicted_pair`).
   * The footer schema requests explicit self-assessed probability % (`confidence`).
   * The meta-researcher mutates **only** the middle `MUTABLE_STRATEGIES` section. System header constraints and output format JSON schemas are automatically wrapped around the mutated strategy, preventing schema drift or format hallucinations.
   * Backward-compatible fallback (`split_predictor_prompt`) ensures historical monolithic variants are safely parsed without breaking baseline score comparisons.
6. **Mutation & Deployment**: The meta-researcher (Gemini) mutates the active strategy instructions to deploy the next week's prompt variant.

### 4. Robust Frontend Visuals & Audit Transparency
* **4-Model Scoreboard Grid**: Head-to-head scorecards dynamically calculate and display average percentile scores and top-quartile call rates across all 4 inference models (**DeepSeek Flash**, **MiniMax-M3.1-Flash**, **Gemini 3.5**, and **OpenAI GPT-6**). The grid uses the Voxel design system: `grid-cols-[repeat(auto-fit,minmax(min(100%,16rem),1fr))] gap-6 items-stretch` with `Card` tiles (`h-full flex flex-col justify-between gap-4`), Tier 2 model names (`text-sm font-bold text-voxel-ink`), and `text-lg font-bold font-mono tabular-nums` metric values.
* **Top Accuracy Chart & 4-Series Legend**: Historical accuracy trends render 4 distinct D3 color series (DeepSeek `#60a5fa`, MiniMax `#34d399`, Gemini `#f59e0b`, OpenAI `#a855f7`) at the top of the dashboard, supporting timeframe filters (`7d`, `30d`, `60d`, `90d`, `all`).
* **Interactive Predictions Data Table**: Includes a dedicated data table (`AIPredictionsTable.tsx`) for high-density tracking across all forecast horizons. Features sortable headers (Prediction Date, Target Date, Return, Alpha, Model, Percentile Score), search, filters (Model, Status, Horizon), multi-target display (Best Sector + Worst Sector + Pair Combination), Alpha vs S&P 500 calculation, and expandable audit drawers.
* **S&P 500 Benchmark Window Returns**: Evaluated predictions display actual window returns (`predicted_sector_return`, `predicted_worst_sector_return`, `predicted_pair_return`, `benchmark_spy_return`) alongside outperformance vs the S&P 500 (SPY) benchmark (e.g. `+2.4% vs S&P 500`).
* **🔍 Data Audit & Price Verification**: Each evaluated outcome card/row renders an explicit price audit block (`evaluation_audit_data` JSONB) displaying starting prices, ending prices, percentage returns, and date windows for SPY, Best Sector ETF, Worst Sector ETF, and Pair ETFs so users can independently verify data accuracy.
* **Score Constituents Breakdown**: Each card explicitly exposes its constituent scores (Best Sector Score, Worst Sector Score, Pair Score) and the composite formula with S&P Alpha bonus inline.
* **Timeframe Filters**: The dashboard allows filtering/splitting the chart by prediction horizon (e.g., viewing 7d, 30d, 60d, 90d individually) to prevent target date collisions and ensure statistical meaning.
* **Single Data Point Resilience**: The time scale domain adds a $\pm 1$-day margin when only a single data point is evaluated, preventing D3 coordinate scaling crashes.
* **Unified Metrics**: Summary card statistics and chart plotting use the unified composite formula.
* **Tabbed View**: Features a tabbed layout separating the forecasting tracker (Arena Dashboard) from the prompt evolution and mutations tracker (Prompt Auto-Research).
* **Model Track Isolation**: Within the Prompt Auto-Research tab, model track selectors (`PredictorTrackTabs`) allow filtering prompt evolution independently across **All Models**, **DeepSeek Flash**, **MiniMax-M3.1-Flash**, **Gemini 3.5**, and **OpenAI GPT-6**. When "All Models" is selected, a 4-card status grid (`PredictorModelOverviewGrid`) renders each model's current active prompt variant, baseline score, and status side-by-side. Selecting an individual model isolates its baseline ratchet high-water mark, active prompt, lineage history, and math audit against that model's predictions.
* **Prompt Evolution Details**: Visualises baseline scores, active prompt details, formula breakdowns, and line diffs for mutated variants.

---

## 📁 Implementation Components

### Engine Tasks
* **Prediction Generation (`apps/engine/tasks/sector_predictor.py`)**: Runs prediction inference across DeepSeek Flash, Gemini 3.5 Flash Lite, and GPT-6 Luna (via instructor proxy with `reasoning_effort="none"` for OpenAI reasoning compatibility) and MiniMax-M3.1-Flash (via direct HTTP payload with an expanded 8,192 token ceiling, `reasoning_effort="low"` so thinking tokens cannot consume the whole budget and truncate the JSON, proactive conciseness prompt injection, ` thinking` tag stripping, resilient regex JSON extraction, and schema-gated recovery of a response the ceiling still cut). Injects live macro context via `_build_sector_macro_context()` ([[concepts/macroeconomic-data-fred]] curated dashboard, Treasury yield curve regime report when available, and forward calendar scenarios). Inserts predictions into `sector_predictions` table. Uses `logger.exception` across retry loops to preserve complete tracebacks for automated log audits. Anchored explicitly to US Eastern market time (`ZoneInfo("America/New_York")`) to prevent Sunday evening runner delays past 8:00 PM ET from rolling predictions into Monday UTC. Supports CLI arguments `--model <name>` (filter inference to an isolated model for targeted generation or backfilling) and `--date <YYYY-MM-DD>` (explicit date anchoring). Scheduled weekly by `llm-bench-predictor-sector.timer` (Sun 19:00 ET, see [[entities/local-predictor-lane]]) because the GitHub `schedule:` trigger drifted as much as ten hours late; `.github/workflows/sector-predictions.yml` remains for manual dispatch with the full provider and macro data API keys (`DEEPSEEK_API_KEY`, `MINIMAX_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `FRED_API_KEY`, `FMP_API_KEY`).
* **Auto-Research Evolution (`apps/engine/tasks/predictor_autoresearch.py`)**: Orchestrates the weekly prompt evolution independently across all 4 inference models (**DeepSeek Flash**, **MiniMax-M3.1-Flash**, **Gemini 3.5 Flash Lite**, and **OpenAI GPT-6 Luna** via `TARGET_SECTOR_MODELS`). Updates database metrics, applies the ratchet revert step per model track through the shared `select_baseline_candidate()` guard, persists and retrieves track-isolated `AUTORESEARCH_INSIGHT` memories, and mutates the system prompt using a hybrid async/sync completions handler to prevent runtime await crashes.
* **Baseline Realignment Utility (`apps/engine/tasks/realign_predictor_baseline.py`)**: Recalculates historical prompt experiment scores under modern conviction scoring and S&P alpha rules. It selects each model track's baseline through the shared `select_baseline_candidate` guard (5-prediction minimum, `n/(n+10)` shrinkage, active variant excluded), writes the full metrics bundle rather than a bare score, and re-points only that track's active `parent_tag`. Dry-run by default; `--apply` writes.
* **Conviction Backfill Utility (`apps/engine/scripts/backfill_conviction_scores.py`)**: One-shot rewrite of `conviction_score` on evaluated `daily_predictions`, `earnings_predictions`, and `sector_predictions` rows, plus recomputation of daily and sector `prompt_experiments.metrics` under the current composite formula. It matches predictions to variants by exact prompt tag and falls back to the variant's evaluation window (track-scoped, backtest rows excluded), then prints per-track credible ceilings versus each track's live 7-day score. Dry run by default; `--apply` writes.
* **Inference Evaluation (`apps/engine/tasks/evaluate_predictions.py`)**: Computes percentile performance metrics against the corresponding weekly correlation run assets, writes price audit JSONB data (`evaluation_audit_data`), and updates prediction status to `evaluated`. Anchored to US Eastern market time: a Sunday run scores pending rows with `target_date <= today` (Sunday), using forward-only pricing (first close on/after target) once that bar exists. When the target is a weekend/holiday the market has not reached yet (gap ≤4 days), it settles on the last close before target instead of skipping the row; older stale data leaves the row pending. Operates under the Zero Backfilling principle (portfolio rebalancing occurs live in real time via `apps/engine/execution/sector_trading.py`, never retroactively during weekend evaluations; see [[concepts/system-portfolios]]). Supports `--force` (re-evaluate all mature predictions) and `--date <YYYY-MM-DD>` (explicit date anchoring) CLI flags.
* **Live Execution & Trade Lifecycle (`apps/engine/execution/sector_trading.py`)**: Executes live Monday market-open entries (`BUY` and `SHORT`) populating active holdings in `portfolio_positions` and Friday market-close exits (`SELL` and `COVER`) booking realized PnL. Integrates with `apps/engine/scripts/update_prices.py` for intraday mark-to-market valuations and daily `portfolio_performance` snapshots. Scheduled via `.github/workflows/sector-trade.yml` and the Monday morning ingestion hook.

### Web Front-End
* **Route**: `apps/web/src/routes/ai-predictions/index.tsx` using `createServerFn` and TanStack Start to load both predictions and predictor experiments.
* **API Fetcher**: `apps/web/src/features/ai-predictions/api/fetch-predictions.ts` reading from `sector_predictions` (predictions) and `prompt_experiments` (scoped to `SECTOR_PREDICTOR_PROMPT` for experiments).
* **Data Table**: `apps/web/src/features/ai-predictions/components/AIPredictionsTable.tsx` providing interactive column sorting, search, filtering, view switching, and expandable audit drawers.
* **Visuals**: `apps/web/src/features/ai-predictions/components/AIPredictionChart.tsx` leveraging `d3` rendering pipeline.
* **Track Isolation Islands**: `apps/web/src/features/ai-predictions/lib/sector-tracks.ts` (track matching and baseline metrics), `PredictorTrackTabs.tsx` (track selector navigation), `PredictorModelOverviewGrid.tsx` (4-model status grid), and `PredictorAutoresearchTab.tsx` (isolated autoresearch dashboard).
* **Pages**: `apps/web/src/features/ai-predictions/pages/AIPredictionsPage.tsx` coordinating unified metrics, Arena scoreboard, accuracy chart, feed cards, and track-isolated prompt evolution.

---

## Related
- [[concepts/conviction-points]] — the calibrated-confidence term plus the ratchet baseline guard used by this arena
- [[concepts/worst-sector-scoring]] — two-sided best/worst percentile scoring
- [[concepts/system-portfolios]] — mechanical sector long/short and daily SPY portfolios
- [[entities/local-predictor-lane]] — the local timers, receipt and watchdog that now schedule this arena's weekly cycle
- [[entities/autoresearch]] — the parent autonomous prompt improvement engine
- [[entities/web-app]] — parent dashboard
- [[entities/database]] — details about Supabase database tables
- [[entities/design-system]] — Voxel primitives and equal-height grid rules
