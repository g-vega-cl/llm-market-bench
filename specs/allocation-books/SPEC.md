# Allocation Books (3 mechanical ETF portfolios)

## Objective
Add three long-only ETF books from the empirical-strategies audit on one shared target-weight rebalancer:
`sys-trend-tsm` (vol-scaled cross-asset trend), `sys-sector-mom-volscaled` (12-1 sector momentum A/B vs
`sys-sector-naive-momentum`), and `sys-factor-core` (VT 60 / AVGE 20 / IEF 20 passive control).

## Metric
- `pytest execution/test_allocation_books.py tasks/test_allocation_books_task.py` green, each test < 100ms, no sockets.
- `./.agents/skills/verify/scripts/verify.sh --engine --web` green; `main.py allocation-books --dry-run` prints orders.
- Correlation gate: 12-month backtest daily-return corr of each book vs every live lane's `portfolio_performance`
  series; any book with rho > 0.8 to an existing lane is dropped before ship.

## Invariants
- Long-only `portfolio_positions`; no shorts, no leverage (sum of weights <= 1, remainder in SGOV).
- Fills priced from `MarketDataManager.get_fresh_quote`; missing quote -> skip book, never trade stale.
- Idempotent: a monthly rebalance stamps `trades.decision_id = uuid5(owner:YYYY-MM)` and never runs twice a month.
- Existing `sys-*` lanes, migrations and workflows untouched. Per-book try/except isolation.

## Rules
- TSM: universe SPY EFA EEM IEF TLT GLD PDBC; hold asset iff 252d return > SGOV 252d return;
  w_i = (0.10 / 7) / vol63_i, scaled so sum <= 1. Monthly.
- Sector A/B: `MECHANICAL_SECTOR_UNIVERSE`; rank by return t-252..t-21; top 3 equal weight; scale =
  min(1, 0.12 / vol126 of the equal-weight basket). Monthly.
- Factor core: rebalance all sleeves to target when any sleeve drifts > 5pp absolute or > 25% relative. Daily check.
- Monthly books act on the first US trading session of the month, or on inception (never traded).
- Orders: sells before buys; slippage 5 bps; skip non-exit trades < 0.5% of equity.

## Simplest Acceptable Version
One pure module (signals + order diff) and one task (I/O + execution), triggered from the daemon hook
09:45-10:30 ET once per session day, plus CLI command and web labels.

## Non-goals
- `sys-dual-momentum` (redundant with TSM), options/put-writing, deflated-Sharpe leaderboard, MiniPC deploy.

## Acceptance Criteria
- WHEN a monthly book has an existing trade with this month's decision_id, THE SYSTEM SHALL skip it.
- WHEN any required quote or 253-day history is missing, THE SYSTEM SHALL skip that book and log, not trade.
- WHEN factor-core drift is inside the bands, THE SYSTEM SHALL emit zero orders.
- WHEN dry_run, THE SYSTEM SHALL write nothing (no portfolio creation, trades, or performance rows).

## Permitted Paths
- `apps/engine/execution/allocation_books.py`, `apps/engine/execution/test_allocation_books.py`
- `apps/engine/tasks/allocation_books_task.py`, `apps/engine/tasks/test_allocation_books_task.py`
- `apps/engine/scripts/update_prices.py`, `apps/engine/core/config.py`, `apps/engine/cli/{parser,router,trading}.py`
- `apps/engine/analytics/system_portfolios_report.py`, `apps/engine/scripts/allocation_books_corr_gate.py`
- `apps/web/src/features/portfolios/**` (subtitles, StrategyExplainer + tests), `wiki/concepts/system-portfolios.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `.github/workflows/*`, `apps/engine/autoresearch/evaluator.py`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest execution/test_allocation_books.py tasks/test_allocation_books_task.py -q`
- `./.agents/skills/verify/scripts/verify.sh --engine --web`
