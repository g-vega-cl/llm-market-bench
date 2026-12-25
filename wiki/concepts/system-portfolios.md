---
tags: [portfolio, system, mechanical, intraday, sector, trading]
category: concept
---

# System Portfolios (Mechanical Strategies)

System portfolios are automated, rule-based investment and trading strategies that execute systematically based on predictive signals produced by LLM pipelines without requiring ad-hoc LLM order generation.

## Implemented Strategies

### 1. Weekly Sector Long/Short Strategy (`sys-sector-ls-consensus`)
- **Inception / Start Date**: `2026-08-17` (`SYS_SECTOR_START_DATE`). Prior historical prediction windows are evaluated for scores and calibration but skipped for portfolio trade rebalancing.
- **Signal**: 7-day predictions from `sector_predictions` table generated weekly by multi-model sector predictors.
- **Universe**: 14 US Sector ETFs (`XLK`, `SMH`, `XLE`, `XLF`, `XLV`, `XLY`, `XLI`, `XLB`, `XLU`, `XLRE`, `XLC`, `XOP`, `XME`, `XBI`).
- **Position Sizing & Rebalancing**:
  - Aggregates predicted best sectors (`+1`) and worst sectors (`-1`) by net vote count.
  - **Conflict Netting**: Only exact ties (`score == 0`) are dropped; net positive sectors become longs and net negative sectors become shorts.
  - 50% of available equity is allocated equally across clean Long sectors.
  - 50% of available equity is allocated equally across clean Short sectors.
  - **Position Tracking & UI Display**: Long legs are tracked in `portfolio_positions` and mirrored to Alpaca. Short legs are tracked in `trades` (due to the DB check constraint `quantity_not_negative` on `portfolio_positions`). The web frontend (`fetchPositions`) and LLM reporting tools (`get_system_portfolios`) synthesize both tables on read paths to display all active long and short legs in the Current Positions table, complete with `[SHORT]` badges, gross notional allocation percentages, and inverted mark-to-market unrealized PnL.
- **Execution Timing**: Entered at Monday Market Open (9:35 AM ET) and liquidated before the Friday close — `min(15:25 ET, session_close − 35 min)`, so 12:25 on a 13:00 half day.
- **Execution Friction**: 5 bps (0.05%) slippage on entries and exits.
- **Trigger**: Executed live in real time via `apps/engine/execution/sector_trading.py` (Monday 9:35 AM ET entry, Friday close − 35 min exit) triggered by `.github/workflows/sector-trade.yml` and the Monday morning ingestion hook. Long legs mirror to Alpaca paper broker. Retroactive backfilling in `evaluate_predictions.py` has been eliminated to ensure verifiable, audit-grade live records. State hydration is robust to `NULL` margin metrics via fallback coercion in `Portfolio.initialize()`.

### 2. 30-Day Sector Long/Short Strategy (`sys-sector-ls-30d`)
- **Inception / Start Date**: `2026-08-17` (`SYS_SECTOR_START_DATE`).
- **Signal**: 30-day multi-model consensus predictions from `sector_predictions` (`timeframe == '30d'`).
- **Position Sizing & Rebalancing**: 50% Long clean best sectors, 50% Short clean worst sectors with conflict netting.
- **Cadence & Horizon**: Discrete 30-day cycle holding. Positions are held across the full 30-day forecast window until maturity, capturing medium-term macroeconomic shifts and momentum drift without intermediate whipsaw friction.
- **Trigger**: Executed and monitored via `apps/engine/execution/sector_horizon_trading.py` and `apps/engine/execution/sector_trading.py`.

### 3. 90-Day Sector Long/Short Strategy (`sys-sector-ls-90d`)
- **Inception / Start Date**: `2026-08-17` (`SYS_SECTOR_START_DATE`).
- **Signal**: 90-day quarterly forward consensus predictions from `sector_predictions` (`timeframe == '90d'`).
- **Position Sizing & Rebalancing**: 50% Long clean best sectors, 50% Short clean worst sectors with conflict netting.
- **Cadence & Horizon**: Discrete 90-day cycle holding across the full quarterly forecast window to isolate multi-month monetary policy and earnings cycle dispersion.
- **Trigger**: Executed and monitored via `apps/engine/execution/sector_horizon_trading.py` and `apps/engine/execution/sector_trading.py`.

### 4. Daily S&P Intraday Trader (`sys-daily-spy-{model}`)
- **Signal**: Daily 9:30 AM – 4:00 PM ET S&P 500 predictions (`UP` or `DOWN`, `expected_return_pct`, `confidence`) from `daily_predictions` table.
- **Portfolios**: One dedicated system portfolio per active SPY arena model with an explicit, non-zero profit target percentage (`sys-daily-spy-deepseek-flash`, `sys-daily-spy-minimax-flash`). Direction-only classifiers without a profit target percentage (such as Jev) and non-SPY models (`gpt-luna`) are excluded and blocked from creation by `ALLOWED_DAILY_SPY_MODELS` / `is_allowed_daily_spy_owner` in `apps/engine/execution/daily_trading.py`. Owner ids derive from the version-free slot in `PORTFOLIO_MODELS`; the model version is recorded in `trades.model_version` / `portfolio_model_epochs`.
- **Target Asset**: `SPY`
- **Position Sizing**: 100% of available cash/equity allocated per session.
- **Execution Mechanics**:
  - **09:31 Session Entry**: one order per portfolio, priced off the live quote at 09:31 ET (`shares = int(cash // quote)`). For `UP` predictions the holding is tracked in `portfolio_positions`; for `DOWN` predictions a `SHORT` row is logged in `trades`. Both daily lanes mirror inline: `SPY_LANE` and `TLT_LANE` (`TLT_LANE.mirror = True`) attest longs as one-share buys on the primary Alpaca account and shorts as one-share sells on the secondary account. See [[concepts/external-order-attestation]] and [[concepts/daily-spy-live-trading]].
  - **No intraday profit target**: the position is held unchanged for the session. The target limit order and the 09:35 open reconciliation were retired — they priced the ledger off a pre-market quote and then off a vendor's bar open, neither of which was a price the session printed.
  - **15:57 Session Exit**: one market order, `close - 3 min` (12:57 on a half day), selling the long or covering the short at the live quote and stamping the realized PnL on both legs (see [[concepts/daily-spy-live-trading]]).
- **Trigger**: `trading.runner.run_daily_spy_session_loop`, a 30 s lane in the MiniPC daemon. GitHub ingestion no longer trades SPY, so a skipped `ingest.yml` run cannot leave a leg open.

### 4b. Daily 20+ Year Treasury Bond Trader (`sys-daily-tlt-close-{model}`)
- **Signal**: Daily 9:30 AM – 4:00 PM ET fixed income predictions (`UP` or `DOWN`, `confidence`, `expected_return_pct`) from `daily_predictions` table (ticker='TLT') produced by `apps/engine/tasks/bond_predictor.py`.
- **Target Asset**: `TLT` (iShares 20+ Year Treasury Bond ETF, ~17y duration).
- **Architecture**: Tool-first, pull-based multi-turn research loop for reasoning models (`gpt-6-luna`, `deepseek-flash`) and automated lean tool bundle for `~typesafe/jev-latest`.
- **Portfolios**: One systematic portfolio per model: `sys-daily-tlt-close-gpt-luna`, `sys-daily-tlt-close-deepseek-flash`, `sys-daily-tlt-close-~typesafe/jev-latest`.
- **Position Sizing & Execution**: 100% portfolio equity, long if UP and virtual-short if DOWN, entered at 09:31 ET on a fresh live quote and liquidated at 15:50 ET on a fresh live quote by the shared session lane (`apps/engine/execution/daily_session_orders.py`, `TLT_LANE`, `mirror=True`). Both entry and exit submit 1-share market receipts inline.
- **Trigger**: The daemon's daily session loop (`trading.runner`), every 30s, windows only — the same loop that drives SPY. Nothing is entered from a workflow and the ledger is never rebuilt after the close; `evaluate_daily_predictions` scores TLT without writing trades.

Model-driven system books (`sys-daily-spy*`, `sys-daily-spy-close*`, `sys-daily-tlt-close*`, `sys-picks*` except `sys-picks-consensus`, plus `lin-renko-agent-deepseek-flash`) take their owner suffix from `PORTFOLIO_MODELS` slots (`portfolio_owner_for_model` in `apps/engine/core/config.py`), so a model version bump keeps the same portfolio row. The version each book ran under is recorded in `portfolio_model_epochs` and on every trade in `trades.model_version` (the decision's `model_name` first, else the epoch covering `executed_at`); `main.py model-epoch --slot <slot>` closes the old epoch and opens the new one after `packages/config/models.json` changes.

### Archived (retired) portfolios

Retired system portfolios are **archived, never deleted**. `ARCHIVED_PORTFOLIO_OWNER_IDS` in `packages/config/models.json` is the single declaration; both layers read it:

- **Web** — `isActiveOwnerId()` in `apps/web/src/features/portfolios/lib/config.ts` returns `false` for an archived id even when it starts with `sys-`. `fetchPortfolios()` and `fetchAllActivePortfolioPerformance()` both use it, so archived portfolios disappear from `/portfolios`, the homepage leaderboard and the comparison chart, and appear under `/retired-agents`. `fetchTrustAudits()` joins `portfolios(id, owner_id)` and drops archived owners before the Trust Audits table, receipts strip and arena see them; `fetchArenaPayload` and `PortfolioTrustAuditsTable` also reject archived owners defensively, and only the five `PORTFOLIO_MODELS` slot owner ids classify as `LLM` (other active owners such as `live-spy-trader` and `lin-renko-agent-deepseek-flash` are `System`).
- **Engine** — `is_archived_portfolio()` in `apps/engine/core/config.py` makes `_fetch_portfolio_owners()` skip them, so the marks loop never writes their equity, `last_updated_at` or `portfolio_performance` rows again. Their history is frozen at the last snapshot before retirement. The trust engine (`_load_trust_inputs`) skips archived owners, so they leave the cohort entirely and their frozen `portfolio_trust_audits` rows keep their last values; `backfill_trust_history` deletes their derived `portfolio_trust_audit_history` rows before upserting and `20261215120000_purge_archived_trust_history.sql` purges the existing ones. Source rows (`portfolios`, `trades`, `portfolio_performance`, `portfolio_trust_audits`) are never deleted; `/retired-agents` and `/portfolios/<id>` remain reachable for auditing.

Currently archived: the retired model ids (`gpt-5.6-luna`, `deepseek-v4-flash`, `MiniMax-M3` daily spy/spy-close/tlt-close portfolios), `sys-daily-spy-close-jev-local-autoresearched`, and `sys-daily-spy-close-jev-four-regime-champion` (retired at a 47% hit rate over 15 predictions). Three superseded **agent** books are archived in the same list once flat: `gpt-5.6-luna`, `MiniMax-M3` and `deepseek-v4-flash` were liquidated to cash on 2026-12-09 and then retired, so the marks loop stops writing a flat snapshot for them every session.

### Idempotency & Timeframe Guardrails
- **Horizon-Isolated Routing**: Sector predictor predictions are strictly routed to their matching horizon system portfolios: `7d` routes to weekly `sys-sector-ls-consensus`, `30d` routes to monthly `sys-sector-ls-30d`, and `90d` routes to quarterly `sys-sector-ls-90d`. The 4 mechanical sector benchmark portfolios strictly consume weekly trailing metrics. This eliminates cross-timeframe collision while providing systematic benchmark execution across all forecast horizons.
- **Cycle-Isolated Daily Trades**: Daily SPY entries check for an existing trade on the target date before inserting, so re-runs never double-buy. Retroactive trade backfill in `evaluate_daily_predictions` is gated behind `--backfill-trades` (defaults to `False`) because live trades now execute during market hours.
- **Idempotent Real-Time Execution**: All sector entries and exits check existing cycle trade records by timestamp and cycle end date to prevent double entries or re-exits.
- **Automated Health Audit (read-only)**: Systematic portfolios are continuously audited via `apps/engine/audit/portfolio_auditor.py` (`python main.py audit-portfolios --lookback-days 5`). Executed automatically post-market in `.github/workflows/daily-predictor.yml` immediately following prediction evaluation, the auditor detects missing daily SPY entry/exit executions, entry-price drift and unliquidated Friday sector positions. It reports them and writes nothing: a missed leg becomes an anomaly, and the scheduler retries the leg live at market instead of reconstructing it from historical bars.

### 5. 20-Day Uncorrelated Sector Momentum (`sys-sector-uncorr-20d`)
- **Signal**: Rolling 90-day correlation matrix + trailing 30-day (`returns_30d`) sector returns from `correlation_data`.
- **Selection Rule**: Identifies all sector ETF pairs with Pearson $|\rho| < 0.30$, selecting the pair with the highest average trailing return.
- **Allocation**: 50% Asset A, 50% Asset B.
- **Trigger**: Executed live in real time via `apps/engine/execution/sector_trading.py` (Monday 9:35 AM ET entry, Friday `min(15:25 ET, close - 35m)` exit) with inline 1-share Alpaca market receipts.

### 6. 7-Day Uncorrelated Sector Momentum (`sys-sector-uncorr-7d`)
- **Signal**: Rolling 90-day correlation matrix + trailing 7-day sector returns from Sunday `correlation_data` snapshot.
- **Selection Rule**: Top uncorrelated pair ($|\rho| < 0.30$) by trailing 7-day return. Mirrors the *Uncorrelated Pairs with Positive Momentum* table.
- **Allocation**: 50% Asset A, 50% Asset B.
- **Trigger**: Executed live in real time via `apps/engine/execution/sector_trading.py` (Monday 9:35 AM ET entry, Friday `min(15:25 ET, close - 35m)` exit) with inline 1-share Alpaca market receipts.

### 7. 20-Day Unconstrained Momentum Benchmark Control (`sys-sector-naive-momentum`)
- **Signal**: Trailing 20-day sector returns from `correlation_data` (unconstrained by correlation).
- **Selection Rule**: Top 2 highest-returning sector ETFs. Allows high-beta concentration (e.g. XLK + SMH).
- **Role**: Serves as the quantitative control group to benchmark the drawdown reduction provided by the $|\rho| < 0.30$ filter.
- **Allocation**: 50% Asset A, 50% Asset B.
- **Trigger**: Executed live in real time via `apps/engine/execution/sector_trading.py` (Monday 9:35 AM ET entry, Friday `min(15:25 ET, close - 35m)` exit) with inline 1-share Alpaca market receipts.

### 8. 7-Day Sector Mean Reversion (`sys-sector-mean-reversion`)
- **Signal**: Trailing 7-day sector returns from `correlation_data`.
- **Selection Rule**: Bottom 2 worst-performing sector ETFs (oversold bounce).
- **Empirical Backtest**: +47.24% 1-year return, 1.87 Sharpe, -8.97% max drawdown, exploiting the weekly overreaction reversal anomaly.
- **Allocation**: 50% Asset A, 50% Asset B.
- **Trigger**: Executed live in real time via `apps/engine/execution/sector_trading.py` (Monday 9:35 AM ET entry, Friday `min(15:25 ET, close - 35m)` exit) with inline 1-share Alpaca market receipts.

### 9. Frontier Technology Supercycle Strategy (`sys-frontier-tech`)
- **Signal**: Monthly autonomous discovery of pre-explosion gestation themes scored against a 5-point supercycle rubric.
- **Selection Rule**: Small-cap pure-play equities on major US exchanges with $\ge \$100\text{M}$ market cap, $\ge \$1\text{M}$ daily volume, $\ge 18$ months cash runway, and price $\le 150\%$ of 200-day moving average.
- **Allocation**: Venture power-law sizing (2% to 4% per stock) across 5 to 8 themes with multi-year retention and fundamental thesis death exits.
- **Trigger**: Rebalanced monthly via `apps/engine/tasks/frontier_tech_task.py`. Detailed documentation in [[entities/frontier-tech-portfolio]].

### 10. Daily S&P Close Trader (`sys-daily-spy-close-{model}`)
- **Signal**: Daily 9:30 AM – 4:00 PM ET S&P 500 predictions (`UP` or `DOWN`) from `daily_predictions` table.
- **Portfolios**: Dedicated system portfolio per active SPY arena model (`sys-daily-spy-close-deepseek-flash`, `sys-daily-spy-close-minimax-flash`, `sys-daily-spy-close-~typesafe/jev-latest`), gated by `ALLOWED_DAILY_SPY_MODELS` in `apps/engine/execution/daily_trading.py`. Non-SPY models (`gpt-luna`) and archived ids are rejected by `get_or_create_system_portfolio`.
- **Target Asset**: `SPY`
- **Position Sizing**: 100% of available cash/equity allocated per session.
- **Execution Mechanics**:
  - **09:31 Session Entry**: same lane and sizing as its intraday sibling — one market order per portfolio priced off the live quote at 09:31 ET. For `UP` predictions the holding is tracked in `portfolio_positions`; for `DOWN` predictions a virtual `SHORT` trade is logged in the `trades` table.
  - **Target Hits Ignored**: holds throughout the regular session without exiting on midday target touches; this family has no target at all.
  - **Session Close Exit**: one market order at **close - 10 min (≈15:50, 12:50 on a half day)**, selling the long or covering the short at the live quote and stamping realized PnL on both legs. It shares the exit lane with the intraday family, which exits at close - 3 min.
- **Idempotency Guardrails**: the entry skips a portfolio that already has a trade stamped for the session; the exit skips a leg that already has a SELL/COVER at or after the entry stamp.
- **Trigger**: `trading.runner.run_daily_spy_session_loop` in the MiniPC daemon. GitHub ingestion no longer trades SPY.

### 11. Multi-Horizon Thematic Forces Strategy (`sys-future-forces`)
- **Signal**: Multi-horizon (2 to 24 months) thematic forces across 7 canonical archetypes (geopolitical chokepoints, government defense priorities, sleeping giants, latent distribution turn-ons, AI threat surface toll roads, clinical TAM explosions, and mega-events).
- **Selection Rule**: Liquid US equities expressing unpriced catalysts with verified transmission to GAAP EPS and explicit falsification triggers.
- **Allocation & Sizing**: 10 to 15 balanced holdings (6% to 10% weight each) with minimum 60-day holding horizon.
- **Risk Management & Invalidation Sentinel**: Daily headline monitoring via OpenAI Luna (`gpt-6-luna`) with thinking. If explicit thesis invalidation criteria are satisfied, positions are immediately liquidated during regular market hours (or queued as `pending_liquidation` for the next market open).
- **Execution & Auditability**: Liquidations and entries execute strictly between 09:30 and 16:00 ET via `apps/engine/execution/future_forces.py` and mirror in real time to the Alpaca paper broker API with zero retroactive backfilling.
- **Trigger**: Monthly rebalance and daily sentinel audit via `apps/engine/tasks/future_forces_task.py`. Detailed documentation in [[entities/future-forces-portfolio]] and [[concepts/future-forces]].

### 12. Contrarian Options Sentiment Fader Strategy (`sys-sentiment-fader`)
- **Signal**: Put/Call volume ratio extremes calculated by `calculate_options_sentiment` across liquid index ETFs (`SPY`, `QQQ`).
- **Selection Rule**: Equal-weighted long allocation when Put/Call volume ratio $\ge 1.30$ (fading retail crowd panic exhaustion).
- **Holding Horizon & Exits**: Up to 3 trading sessions. Exits on Put/Call volume ratio $\le 0.60$ (call complacency take-profit) or 1.5% adverse stop loss.
- **Trigger**: Intraday evaluation during regular market hours via `apps/engine/scripts/update_prices.py` and `apps/engine/tasks/sentiment_fader_task.py`. Detailed documentation in [[entities/sentiment-fader]] and [[concepts/options-sentiment-fading]].

### 13. Daily Stock Picker Long/Short Portfolios (`sys-picks-{model}`)
- **Signal**: The Daily Stock Picker Arena's per-model baskets — 3 UP and 3 DOWN picks per session — in `daily_stock_baskets` / `daily_stock_picks` (see [[entities/daily-stock-picker]]).
- **Portfolios**: One mechanical portfolio per track, including the RRF consensus basket: `sys-picks-deepseek-flash`, `sys-picks-minimax-flash`, `sys-picks-gpt-luna`, `sys-picks-consensus`. Model-track owner ids use the version-free `PORTFOLIO_MODELS` slot (`picks_owner_id`); `consensus` is not model-driven and keeps `sys-picks-consensus`.
- **Inception**: `SYS_PICKS_START_DATE = 2026-11-19`. Earlier baskets are skipped: no retroactive equity, and pre-inception rows carry retired model ids that do not map to these owners.
- **Position Sizing**: Gross 100%, net 0. 50% of equity long, 50% short, equal weight per leg (16.67% notional each), 5 bps slippage per side. A basket missing a side deploys full equity to the side it has. Legs whose allocation rounds below one share are skipped and logged, never renormalized.
- **Price Basis**: Entry at the session's official RTH open print (09:31–10:00 ET window, hard cutoff — a late basket is skipped, not priced on a stale open), exit at the live quote in the 15:57–16:00 ET window, stamped at the instant it runs. The exit is deliberately priced *before* the bell, so it can differ from the official close `tasks/evaluate_stock_picks.py` grades on by those last minutes; the entry side uses the same open print the grader does, before the documented 5 bps slippage.
- **Ledger**: Long legs write a `BUY` trade plus a `portfolio_positions` row; short legs write only `SHORT`/`COVER` rows in `trades`. `trades.decision_id` carries the originating basket id for audit linkage. Exit writes `portfolio_performance` keyed `(portfolio_id, date)`.
- **Execution**: `apps/engine/execution/stock_picks_trading.py`, triggered by the MiniPC daemon's `run_systematic_strategy_hooks` hook (`_run_picks_portfolio_hook`). The hooks loop runs at 300s and drops to a 60s tick over the last five minutes of the session (`trading.market_calendar.hooks_tick_seconds`). `main.py picks-trade --action entry|exit|status` runs the same slice manually. Entries and exits attest inline via `_attest_legs` (with `picks_legs._write_close_legs` inserting `NULL` for exit legs and `execute_picks_exits` calling `_attest_legs` inside the 15:57-16:00 ET pre-close window while the session is open).
- **Stale legs**: the exit closes every leg stamped on or before its own session (`<=`) and derives the resulting balance from the ledger (`apps/engine/execution/picks_ledger.py`), and the live-session entry settles a prior session's legs first at today's print (`apps/engine/execution/picks_settlement.py`) — an owner the settlement cannot clear is refused for the day while the others trade. A fill stamped on a session that never traded has no legitimate print: it is never settled, blocks its owner, and is voided by `apps/engine/scripts/void_phantom_legs.py`. A blocked settlement opens one `system_audits` row of a type the audits page renders (`DB_ANOMALY`, severity `HIGH`), refreshed in place while `OPEN` and resolved by the first clean settlement — and `main.py picks-trade` exits non-zero (the daemon hook ignores the result dict, so the row is its signal).
- **Audit**: `audit/portfolio_auditor.py` flags `unliquidated_picks_legs`; it is read-only and unscheduled, so it is not the monitor.
- **Marks**: `_collect_portfolios_and_tickers` in `apps/engine/scripts/update_prices.py` loads open `SHORT` trades for `sys-picks-` owners so intraday equity includes the short book.

## Mechanical ETF Allocation Books

Three long-only ETF books share `apps/engine/execution/allocation_books.py` and `apps/engine/tasks/allocation_books_task.py` (triggered inside 09:45-10:30 ET via `run_systematic_strategy_hooks`, or `main.py allocation-books [--dry-run] [--force]`):

- **`sys-trend-tsm`**: Monthly cross-asset time-series momentum across `SPY, EFA, EEM, IEF, TLT, GLD, PDBC`; holds each asset only when its 252-day return beats `SGOV`, sized `(0.10 / 7) / vol63`, capped at 100% gross with remainder in `SGOV`.
- **`sys-sector-mom-volscaled`**: Monthly top-3 sectors from `MECHANICAL_SECTOR_UNIVERSE` ranked on `t-252..t-21` return (skipping the 1-month reversal window), scaled `min(1, 0.12 / vol126)` with remainder in `SGOV`. Serves as an A/B control against `sys-sector-naive-momentum`.
- **`sys-factor-core`**: Passive `VT 60 / AVGE 20 / IEF 20` Tier-1 control checked daily and rebalanced only outside 5/25 drift bands (5pp absolute or 25% relative).

Monthly rebalances stamp deterministic `trades.decision_id = uuid5(owner:YYYY-MM)` so daemon retries never double-trade; factor-core uses a per-day UUID.

## LLM & Autoresearch Inspection Tool (`get_system_portfolios`)

Mechanical system portfolios serve as objective control baselines for autonomous trading agents and prompt autoresearchers. The `get_system_portfolios` tool exposes current holdings, entry prices, unrealized PnL, trailing returns, and underlying quantitative regime signals:

- **Parameters**: `category` (`'all'`, `'mean_reversion'`, `'momentum'`, `'sector_ls'`, `'daily_spy'`, `'daily_picks'`, `'thematic'`), `include_positions` (boolean), `lookback_days` (default 7).
- **Signals exposed**:
  - `mean_reversion`: Trailing 7-day oversold bounce candidates from `sys-sector-mean-reversion`.
  - `momentum`: Trailing 20-day trend leaders from `sys-sector-naive-momentum` and uncorrelated momentum pairs from `sys-sector-uncorr-*`.
  - `sector_ls`: Systematic multi-horizon consensus long/short baskets (`sys-sector-ls-*`).
  - `daily_spy`: Systematic intraday SPY target-exit and session-close results.
  - `daily_picks`: Daily Stock Picker 3 UP / 3 DOWN long-short baskets per model track and consensus.
  - `thematic`: Forward secular force and frontier technology holdings.
- **Agency integration**: Available in `packages/config/tools.json` for trading agents to call dynamically, and via `query_system_portfolios_audit()` in `apps/engine/autoresearch/tools.py` for meta-researchers to benchmark prompt mutations against mechanical controls.

## Daily performance tracking and web visibility

System portfolios record daily closing performance snapshots in the `public.portfolio_performance` table on the same cadence as LLM portfolios.

- **Unified performance fetching**: `fetchAllActivePortfolioPerformance` in `apps/web/src/features/portfolios/api/fetch-portfolios.ts` includes both active LLM model portfolios and active system portfolios (`isSystemPortfolio(owner_id)`).
- **Homepage leaderboard (`/`)**: The homepage (`apps/web/src/routes/index.tsx` rendering `LeaderboardPage.tsx`) leads with `HomepageHeaderBar`, the 2-sided SPY Arena, and `PortfolioTrustAuditsTable` with `System` badges on systematic portfolios. `/portfolios` 301-redirects to `/` (`apps/web/src/routes/portfolios/index.tsx`); `/portfolios/$portfolioId` remains the detail route.
- **Detail metrics**: `PortfolioDetailPage` renders a Daily Move metric tile comparing the two most recent daily closing snapshots (plain tile, zero emoji icons) and an Eastern Time last-updated indicator (`formatEasternExactTime`) normalized for SSR hydration symmetry.
- **Exact execution and acquisition timestamps**: `TradesTable` (`apps/web/src/features/portfolios/components/TradesTable.tsx`) renders exact Eastern Time timestamps down to the second (`formatEasternExactTime`, `HH:mm:ss ET`) in trade cells and expanded trade metadata. `PositionsTable` (`apps/web/src/features/portfolios/components/PositionsTable.tsx`) wires acquisition timestamps to expanded holdings from recent BUY executions.

## Related
- [[entities/future-forces-portfolio]]
- [[concepts/future-forces]]
- [[entities/frontier-tech-portfolio]]
- [[entities/daily-market-predictor]]
- [[entities/sector-predictor-arena]]
- [[concepts/minimax-portfolio]]
- [[entities/strategy-explainer]]
- [[concepts/execution]]
- [[concepts/alpaca-order-sync]]
- [[concepts/daily-spy-live-trading]]
- [[entities/pipeline]]
