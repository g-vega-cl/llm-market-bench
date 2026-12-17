---
tags: [backtest, daily-predictions, arena, evaluation]
category: entity
---

# Daily Predictor Backtest Arena

Web UI and engine backtest system for S&P 500 daily open-to-close predictions with prompt mutation. The arena provides a full simulation environment where prompt variants are tested against historical data and scored using a composite ratchet metric.

## Architecture

The backtest system lives in `apps/engine/tasks/backtest_daily_autoresearch.py` and uses a local SQLite database (`.backtest_daily.db`) for storing predictions and prompt experiments, completely decoupled from the production database.

### Key Components

- **`init_backtest_daily_db()`** — Creates SQLite tables (`daily_predictions`, `prompt_experiments`). Includes **auto-migration**: if columns are missing from previous runs (e.g., `actual_high_price`, `actual_low_price`, `intraday_hit`, `intraday_direction_hit`), they are added via `ALTER TABLE`.
- **`reset_backtest_daily_db()`** — Drops and recreates tables for a clean slate.
- **`fetch_historical_spy_prices(target_date)`** — Fetches Open, High, Low, and Close prices via MarketDataManager, with a deterministic fallback when data is unavailable.
- **`evaluate_backtest_prediction()`** (formerly `evaluate_simulated_daily_prediction`) — Evaluates a single prediction against actual OHLC prices, computing `is_correct`, `intraday_hit`, `intraday_direction_hit`, and `brier_score`. The old name is preserved as an alias for backward compatibility.
- **`run_backtest_daily_autoresearch()`** — Runs the full backtest cycle: generates predictions via simulated trading day, evaluates them, computes aggregate scores, and triggers prompt mutation if performance beats baseline.

## Intraday Hit Metrics

Two new evaluation dimensions were added alongside the existing EOD directional accuracy:

- **`intraday_hit`** — `True` if the market price reached or surpassed the predicted `expected_return_pct` at any point during the trading session (e.g., price hit +0.35% high even if it closed at -0.20%).
- **`intraday_direction_hit`** — `True` if the market price moved in the predicted direction intraday (high > open for UP, low < open for DOWN).

These metrics are computed via `compute_intraday_hit_metrics()` in `tasks/evaluate_daily_predictions.py`, which is shared between live evaluation and backtest.

## Scoring Formula

The composite multi-factor ratchet score used for prompt mutation is:

$$
\text{Ratchet Score} = \bigl((0.90 \times ((0.55 \times \text{close\_accuracy\_pct}) + (0.35 \times \text{intraday\_hit\_pct}) + (0.10 \times \text{magnitude\_capture\_pct}))) + (0.10 \times \text{conviction\_norm})\bigr) \times \text{participation\_factor}
$$

- **Close Accuracy %** (55% weight): Percentage of predictions where the EOD close direction matched the prediction.
- **Intraday Hit %** (35% weight): Percentage of predictions where the intraday target was hit (falls back to `is_correct` when `intraday_hit` is null).
- **Magnitude Capture %** (10% weight): Percentage of the actual move captured on correct predictions that hit target ($\min(1.0, |\text{expected}|/\max(|\text{peak}|, |\text{close}|)) \times 100$).
- **Conviction**: 10% of the composite, from the mean [[concepts/conviction-points]] of the evaluated rows (neutral 50 when unscored). Brier is a stored diagnostic only.

## Web UI & Production Isolation

The `/daily-predictions` page displays the live daily predictor dashboard, where simulated backtest predictions (`prompt_variant_tag` containing `backtest`) are strictly excluded to preserve the integrity of live directional accuracy percentages and prediction counts.

The `/daily-predictions-backtest` route serves as the dedicated Backtest Arena, querying historical simulated predictions via `fetchDailyPredictorBacktestPredictions` and simulated prompt experiments via `fetchDailyPredictorBacktestExperiments` with responsive lineage browsing and score breakdowns.

## Related

- [[entities/daily-market-predictor]] — Production daily predictor and live autoresearch loop
- [[concepts/magnitude-calibration]] — Magnitude calibration and sizing diagnostics
- [[concepts/intraday-hit-metrics]] — Intraday price target evaluation rules

