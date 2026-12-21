# Engine Money, Equity, and Receipt Guards

## Objective
Fix all verified P0 and high-priority P1 engine, execution, attestation, reconciler, and SQL migration defects identified in the 2026-12-20 comprehensive audit.

## Simplest Acceptable Version
Fail closed on missing live prices in PEAD, close `mtm_loop` TOCTOU races and emit a heartbeat file, fix `sector_execution` partial-retry cash and unpriced-exit equity clobbers, standardize UTC task writers onto ET trading days, add `order_attestations` status constraints + pre-submit claims + close-window/flatten guards, fix reconciler `duplicate_of`/`-rN`/pagination bugs, fix MiniMax/AlpacaBroker/sync_alpaca/daily_session/system_shorts/mirror_alerts/PEAD-once-per-day defects, and add one forward migration fixing `20261219140000` regressions.

## Non-goals
- Do not touch `docker/archive/docker-compose.secondary.yml`, `apps/engine/scripts/trade_watch.py`, `apps/engine/cli/router.py`, `apps/web/`, `apps/free_llm_proxy/`, `.agents/`, or `wiki/`.
- Do not apply migrations to live Postgres or deploy to MiniPC (hold for `/ship`).
- Do not refactor unrelated legacy god modules beyond minimal scoped helpers.

## Acceptance Criteria
- WHEN FMP quote fails (`<= 0`) in `pead_drift_task.py`, THE SYSTEM SHALL skip the candidate instead of falling back to target price or `$100.0`.
- WHEN `mtm_loop` runs a cycle, THE SYSTEM SHALL fetch portfolio cash + positions together after `fetch_quotes`, avoid reverting failed quotes to cost basis when a prior mark exists, include short unrealized PnL in `excess_liquidity`, log tracebacks via `logger.exception`, and write `/tmp/mtm_loop.heartbeat` on cycle completion.
- WHEN `sector_execution.py` retries after a partial entry or exits with an unpriced open leg, THE SYSTEM SHALL never invent cash or overwrite open-leg equity to cash-only.
- WHEN any systematic writer stamps `portfolio_performance.date`, THE SYSTEM SHALL use `America/New_York` session date instead of UTC `date.today()`.
- WHEN `flatten_receipts` or `drain_pending_receipts` submits an order, THE SYSTEM SHALL claim first, refresh `keep_targets` per round, fail closed on auth/DB error, enforce shortability preflight, and never deadlock with `receipt_loop` inside `[15:57:30, 16:00)`.
- WHEN `order_attestations` receives a post-submit upsert, THE SYSTEM SHALL enforce valid status CHECK values and block downgrades from terminal `FILLED` back to `SUBMITTED` (both in SQL migration and Python callers).
- WHEN `attestation_reconciler.stamp_trades`, `daily_session_reads.latest_trade`, `system_shorts`, `sync_alpaca_orders`, `mirror_alerts`, `market_calendar`, `sector_horizon_trading`, or `cli/audit.py` run, THE SYSTEM SHALL satisfy their verified audit invariants with regression tests.

## Permitted Paths
- `specs/engine-money-and-receipt-guards/SPEC.md`
- `apps/engine/{tasks,execution,audit,pipeline,trading,core,tools}/**` (excluding `agent_*.py`, `gate_policies.py`)
- `apps/engine/scripts/{update_prices.py,sync_alpaca_orders.py}`
- `apps/engine/cli/audit.py`
- `apps/engine/tests/**` (excluding `test_agent_*`, `test_backup_*`, `test_wiki_graph_*`, `test_predictor_lane_*`)
- `db/migrations/20261220160000_harden_order_attestations_and_rpc_fixes.sql`

## Forbidden Red-Line Paths
- Approved by user ("Spec and execute all of them") for one new migration `db/migrations/20261220160000_harden_order_attestations_and_rpc_fixes.sql`. Do not edit existing migrations, `.github/workflows/*`, `apps/engine/autoresearch/evaluator.py`, or `apps/engine/local_autoresearch/single_prompt_ratchet.py`.

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest <targeted_tests> -q`
- `ALLOW_REDLINE_EDIT=1 ./.agents/skills/verify/scripts/verify.sh --engine`
