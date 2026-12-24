# eToro 2-Sleeve Mirror (`gemini-flash-lite` + `sys-max-pain`)

## Objective

Mirror live `gemini-flash-lite` (long-only) and `sys-max-pain` (intraday long/short via `SH`/`PSQ` inverse ETFs because eToro returns `errorCode: 797` on CFD shorts) onto your eToro account from the MiniPC daemon, starting in `demo` mode with `$1,500` per sleeve.

## Metric

- All colocated unit tests pass (`pytest execution/test_etoro_*.py cli/test_cli.py tests/test_migration_grants.py -q`).
- Live Demo smoke test (`main.py etoro-smoke`) opens and closes `AAPL` long and `SPY` short proxy (`SH`) by `positionID` with `status = FILLED`.
- `verify.sh --engine` passes clean.

## Invariants

- Never close, modify, or touch eToro positions not created by `etoro_orders`.
- Never exceed `$1,500` deployed per sleeve or replay trades older than `ETORO_MIRROR_START_AT` / 15-minute freshness window.
- Never place real eToro keys in GitHub Actions; all execution stays inside the MiniPC daemon.
- Keep Alpaca 1-share attestation untouched (`alpaca_broker.py`, `attestation.py`).
- Default mode is `demo` (`ETORO_MODE = "demo"`); flipping to `"real"` requires an explicit follow-up edit.

## Simplest Acceptable Version

Add `etoro_orders` table, `etoro_client.py` (Demo/Real HTTP wrapper), `etoro_mirror.py` (allowlist, proportional USD sizing, inverse-ETF short proxy, `positionID` close tracking, initial sync), `etoro_loop.py` (20s daemon loop wired into `trading/runner.py`), and `cli/etoro.py` (`etoro-status`, `etoro-smoke`, `etoro-sync-initial`).

## Non-goals

- Mirroring other portfolios, UI changes on `benchify.dev`, leverage above 1x, or automatic flip to real money.

## Acceptance Criteria

- WHEN a new `BUY` trade arrives for `gemini-flash-lite` or `sys-max-pain` within freshness bounds during regular market hours, THE SYSTEM SHALL open a 1x fractional USD long sized proportionally to the `$1,500` sleeve cap and record `etoro_order_id` and `etoro_position_id`.
- WHEN a `SHORT` trade arrives for `sys-max-pain` on `SPY` or `QQQ`, THE SYSTEM SHALL open a 1x long on `SH` or `PSQ` and close that `etoro_position_id` on `COVER`.
- WHEN a `SELL` or `COVER` trade arrives with no matching open row in `etoro_orders`, THE SYSTEM SHALL record `SKIPPED` and never touch pre-existing personal eToro positions.
- WHEN `GET /orders/{orderId}` returns HTTP `404` right after submission, THE SYSTEM SHALL keep status `SUBMITTED` and resolve on the next reconciliation tick.
- WHEN `main.py etoro-smoke` runs, THE SYSTEM SHALL execute strictly against eToro Demo endpoints and refuse `"real"` mode.

## Permitted Paths

- `specs/etoro-real-mirror/SPEC.md`, `db/migrations/20261224103000_etoro_orders.sql`
- `apps/engine/core/config.py`, `apps/engine/.env.example`
- `apps/engine/execution/{etoro_client,etoro_mirror,etoro_ops,etoro_loop,test_etoro_client,test_etoro_mirror}.py`
- `apps/engine/trading/runner.py`, `apps/engine/trading/test_runner.py`
- `apps/engine/cli/{etoro,parser,router,test_cli}.py`

## Forbidden Red-Line Paths

- `apps/engine/execution/{alpaca_broker,attestation,flatten,receipt_book}.py`
- `.github/workflows/*`, `apps/engine/autoresearch/evaluator.py`

## Verification Commands

- `cd .worktrees/etoro-real-mirror/apps/engine && /home/cv/Documents/Code/llm-market-bench/apps/engine/.venv/bin/python3 -m pytest execution/test_etoro_client.py execution/test_etoro_mirror.py cli/test_cli.py trading/test_runner.py tests/test_migration_grants.py -q`
- `/home/cv/Documents/Code/llm-market-bench/apps/engine/.venv/bin/ruff check .worktrees/etoro-real-mirror/apps/engine/ && /home/cv/Documents/Code/llm-market-bench/apps/engine/.venv/bin/ruff format --check .worktrees/etoro-real-mirror/apps/engine/`
