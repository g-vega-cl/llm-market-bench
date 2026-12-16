# Portfolio Open-Equity Snapshot

## Objective
Persist each active portfolio's equity at the session open once per trading day so
"since open" P&L is computable from portfolio state alone, with no dependency on
per-ticker opening prices in `price_history`.

## Simplest Acceptable Version
1. Migration adds a nullable `open_equity NUMERIC` to `portfolio_performance`.
2. A 30-second `open_snapshot` loop in the live-spy-trader daemon fires in
   `[open + 30s, open + 3min)` ET and calls `capture_open_equity(sb_client, mdm)`.
   That reuses `refresh_portfolio_marks(..., capture_open=True)`, which writes
   `open_equity` only where it is still NULL; later snapshots never overwrite it.
3. Capture skips quote fetching when every active portfolio already has a non-null
   `open_equity` for today. Archived and unapproved `sys-daily-spy*` owners are skipped.

## Non-goals
- No historical backfill, no web UI change, no new "since open" endpoint.
- No changes to `mtm_loop.py` or `price_history` ingestion.

## Acceptance Criteria
- WHEN a US trading session is open, THE SYSTEM SHALL persist `open_equity` on today's
  `portfolio_performance` row for every active portfolio, once, and SHALL NOT overwrite it
  on later marks or trade snapshots.
- WHEN `refresh_portfolio_marks` runs without `capture_open`, THE SYSTEM SHALL NOT touch
  `open_equity`.
- WHEN all active portfolios already have non-null `open_equity` for today, THE SYSTEM
  SHALL skip the capture's quote fetch.
- WHEN a portfolio is archived or is an unapproved `sys-daily-spy*` owner, THE SYSTEM
  SHALL NOT write its row during capture.

## Permitted Paths
- `specs/portfolio-open-equity/SPEC.md`
- `db/migrations/20261216190000_add_portfolio_open_equity.sql`
- `apps/engine/execution/portfolio.py`
- `apps/engine/scripts/update_prices.py`
- `apps/engine/trading/daemon_loops.py`
- `apps/engine/trading/runner.py`
- `apps/engine/tests/test_performance_snapshot.py`
- `apps/engine/tests/test_update_prices.py`
- `apps/engine/tests/test_daemon_scheduler.py`
- `packages/database/database-types.ts` (`scripts/check_types_drift.sh --write`)
- `apps/web/src/routes/-renko.test.tsx`
- `wiki/concepts/daily-move.md`, `wiki/entities/live-agent-trader.md`,
  `wiki/entities/secondary-minipc-edge.md`

## Forbidden Red-Line Paths
- `db/migrations/*` is Red-Line; this migration is approved by the user's "Build the snapshot".

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_performance_snapshot.py tests/test_update_prices.py tests/test_daemon_scheduler.py -q`
- `./.agents/skills/verify/scripts/verify.sh --engine`
