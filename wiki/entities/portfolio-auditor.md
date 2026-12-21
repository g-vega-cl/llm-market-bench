---
tags: [audit, system-portfolios, reconciliation, auto-heal, health-check]
category: entity
---

# Portfolio Auditor

The Portfolio Auditor (`apps/engine/audit/portfolio_auditor.py`) is a strictly read-only health-check island for the systematic portfolios. It detects missing executions, stale positions, and desynced metrics across the Daily SPY, weekly Sector Strategy, Daily Options Max Pain, and Daily Stock Picker portfolios, and reports them without writing to the database. There is no `--fix` flag and no `auto_heal` mode.

## What It Audits

The auditor walks a window of trading sessions (default 5, weekdays only) and checks four families of portfolios:

- **Daily SPY portfolios** (`sys-daily-spy-*` and `sys-daily-spy-close-*`) — for every `daily_predictions` row on a given date, the matching system portfolio must contain both an entry and an exit trade (2 trades). Fewer than 2 trades is flagged as `MISSING_DAILY_SPY_TRADE`. The close-owner portfolio is always expected; the intraday owner is only expected when the model is not `jev` and the predicted magnitude is non-zero. When trades are present and entry prices are valid, the auditor additionally verifies that the recorded `portfolio_performance` equity for the date matches cumulative equity (prior closing equity + session realized PnL), flagging drift as `DESYNCED_EQUITY_DAILY_SPY`.
- **Weekly Sector portfolios** (`sys-sector-ls-consensus`, `sys-sector-mean-reversion`, `sys-sector-naive-momentum`, `sys-sector-uncorr-20d`, `sys-sector-uncorr-7d`) — these hold positions from Monday 9:35 AM ET through Friday 15:30 ET and must be flat outside that window. Holding positions when the market should be flat is flagged as `UNLIQUIDATED_WEEKLY_SECTOR_POSITION`; holding zero positions mid-week is flagged as `MISSING_WEEKLY_SECTOR_ENTRY`.
- **Daily Options Max Pain portfolio** (`sys-max-pain`, see [[entities/max-pain-pinning]]) — 0DTE index positions must be flat after the 15:50 ET exit deadline (or `session_close - 10 min` on early closes). Audited by `apps/engine/audit/max_pain_auditor.py` (colocated `apps/engine/audit/test_max_pain_auditor.py`). Any remaining open position is flagged as `UNLIQUIDATED_MAX_PAIN_POSITION` for review; the auditor does not mutate positions.
- **Daily Stock Picker portfolios** (`sys-picks-*`, see [[entities/daily-stock-picker]] and [[concepts/system-portfolios]] §13) — `_audit_picks_portfolios` walks every `picks_model_tracks()` owner (`sys-picks-deepseek-flash`, `sys-picks-minimax-flash`, `sys-picks-gpt-luna`, `sys-picks-consensus`) and looks for `BUY`/`SHORT` trades still carrying `realized_pnl IS NULL`. A leg whose session has already closed (a prior trading day, or today once the exit window has passed) is appended to `flagged` as `unliquidated_picks_legs`. Independently of open legs, `_reconcile_picks_performance` re-derives each closed session's expected equity from the trade ledger and flags drift as `desynced_picks_performance`. Neither check writes to the database; the picks lane handles stale-leg settlement on its own entry and exit path (`apps/engine/execution/picks_settlement.py`).

## Anomaly Types

| Type | Meaning |
| :--- | :--- |
| `MISSING_DAILY_SPY_TRADE` | A daily prediction exists but the system portfolio has fewer than 2 trades for that date. |
| `INVALID_ENTRY_PRICE_DAILY_SPY` | SPY entry trade price desynced from session open price ($P_{open}$) by > 0.2% (e.g. taking previous close). Applies to sessions before 2026-12-04 only: from that date the lane prices its entry off the 09:31 quote, so a gap from the 09:30 open is a correct trade, not an anomaly. |
| `UNCLOSED_SHORT_DAILY_SPY` | SPY entry `SHORT` trade has `realized_pnl IS NULL` despite a matching session exit trade, risking resurrection as an active open short on read paths. |
| `DESYNCED_EQUITY_DAILY_SPY` | Performance snapshot equity drifts from cumulative equity (prior closing equity + session realized PnL) by > $2.00. Reported only. |
| `UNLIQUIDATED_WEEKLY_SECTOR_POSITION` | A weekly sector portfolio holds open positions during a period it should be flat (Friday post-close, weekend, or Monday pre-open). |
| `MISSING_WEEKLY_SECTOR_ENTRY` | A weekly sector portfolio has zero positions mid-week, indicating a missed Monday rebalance. |
| `UNLIQUIDATED_MAX_PAIN_POSITION` | `sys-max-pain` holds a 0DTE position past the calendar-aware 15:50 ET exit deadline. Reported only. |
| `unliquidated_picks_legs` | A `sys-picks-*` portfolio still holds `BUY`/`SHORT` legs with `realized_pnl IS NULL` after that session's close. Reported only. |
| `desynced_picks_performance` | A closed `sys-picks-*` session's `portfolio_performance.total_equity` drifts from cumulative realized PnL (`INITIAL_PORTFOLIO_CASH` + summed `realized_pnl` of that session's `SELL`/`COVER` rows) by more than $0.05. Reported only. |

## Read-Only Contract

The auditor has no write path, no `--fix` CLI flag, and no `auto_heal` parameter. The earlier `--fix` / `BACKFILLED` reconstruction path was removed so historical ledger rows are never rewritten from post-close bars (see [[concepts/backfilled-trades]] for legacy rows).

### Picks Performance Check (`_reconcile_picks_performance`)

`_reconcile_picks_performance` verifies that every closed `sys-picks-*` session's persisted equity matches the ledger, independent of whether any legs are still open:

1. Reads the portfolio's `portfolio_performance` rows (`date`, `total_equity`) and its `trades` (`signal`, `realized_pnl`, `executed_at`). No performance rows means nothing to check.
2. Collects `open_dates` (the dates of `BUY`/`SHORT` rows with `realized_pnl IS NULL`) and `pnl_by_date` (the summed `realized_pnl` of `SELL`/`COVER` rows per date).
3. Walks dates in ascending order accumulating `running = INITIAL_PORTFOLIO_CASH + sum(pnl)`, and records `expected_by_date[d] = running` only for dates with no open legs.
4. Compares each performance row against its expected equity with a $0.05 tolerance. A mismatch is appended to `flagged` as `desynced_picks_performance`.

When no prior `portfolio_performance` history exists (the portfolio's first session), expected equity anchors to `INITIAL_PORTFOLIO_CASH` ($10,000) rather than the portfolio's current `cash_balance`.

Weekly sector anomalies, unliquidated max-pain positions, stale picks legs, and missing daily legs are all flagged for review. None is mutated by the auditor; each strategy's own daemon loop in `apps/engine/trading/runner.py` handles retries and settlement live. (The former recipe scheduler was removed in December 2026.)

## CLI

```sh
cd apps/engine
PYTHONPATH=. ./venv/bin/python3 main.py audit-portfolios --lookback-days 5
```


- `--lookback-days` — number of trading sessions to scan (default 5).
- `--target-date` — audit a single ISO date instead of a lookback window.

The command prints a Markdown summary table and, when running under GitHub Actions, appends it to `GITHUB_STEP_SUMMARY`.

## CI Integration

The auditor runs automatically in `.github/workflows/daily-predictor.yml` as the **"Reconcile & Report System Portfolio Health (read-only)"** step, gated on `evaluate-daily-predictions` and executed with `always()` so it runs even if earlier steps fail. It invokes `main.py audit-portfolios --lookback-days 5` with the Supabase, FMP, Massive, and Alpaca secrets injected.

## Report Shape

The audit returns a structured report with `status` (`clean` or `anomalies_detected`; `healed` is retained in the enum for old callers and is never produced now), the list of `dates_checked`, `anomalies`, `healed` records, `flagged_for_review`, and a `summary_table_markdown` rendering for terminal and CI consumption.

## Related

- [[concepts/system-portfolios]]
- [[concepts/short-position-display]]
- [[concepts/backfilled-trades]]
- [[entities/daily-market-predictor]]
- [[entities/daily-stock-picker]]
- [[entities/sector-trading]]
- [[entities/daily-postmortem]]
