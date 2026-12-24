# eToro Live Close Guard & Sleeve-Equity Sizing

## Objective

Verify every eToro close against BOTH Postgres `etoro_orders` AND live `GET /trading/info/{mode}/portfolio` (closing locally when gone), and size new opens from live eToro managed equity split 50/50 and capped at `$1,500` per sleeve (excluding personal positions and never copying Benchify share counts).

## Metric

- Unit tests pass (`pytest execution/test_etoro_client.py execution/test_etoro_mirror.py -q`).
- Live Demo check verifies zero close calls on unmatched Benchify `SELL`, local close reconciliation when a managed `positionID` is missing from live eToro positions, and cleans up all test rows.
- `verify.sh --engine` passes clean.

## Invariants

- Zero eToro close orders without a matching `FILLED`, unclosed `OPEN_LONG` in `etoro_orders` whose `etoro_position_id` is currently live on eToro.
- Personal eToro positions are never touched and never included in `managed_open_value_usd`.
- `ETORO_MODE` remains `"demo"`; no new DB migration.
- Skipped closes record one silent `SKIPPED` row in `etoro_orders` (no Telegram alert).

## Simplest Acceptable Version

In `etoro_mirror.py`: add `_live_position_map(portfolio)` + `_managed_open_value_usd(sb, mode, live_positions)` helpers; pass `live_positions` (fetched once per tick via `client.get_portfolio()`, failing closed on error) into `_handle_open_trade` and `_handle_close_trade`; mark DB rows closed locally if their `etoro_position_id` is absent on eToro; compute `live_sleeve_equity = min(sleeve_cap, (free_credit + managed_open_value_usd) / len(ETORO_SLEEVE_BUDGETS))`.

## Non-goals

- Telegram alerts on skipped closes, Postgres CHECK constraint migration, flipping `ETORO_MODE` to `"real"`, or changing partial-close percentage math (`sold_qty / (sold_qty + rem_qty)`).

## Acceptance Criteria

- WHEN a `SELL`/`COVER` arrives with no matching `OPEN_LONG` in `etoro_orders`, THE SYSTEM SHALL record a silent `SKIPPED` row and send zero close order.
- WHEN a `SELL`/`COVER` matches a `FILLED` `OPEN_LONG` row whose `etoro_position_id` is absent from live eToro positions, THE SYSTEM SHALL mark that DB row closed (`closed_at`, `remaining_units=0`, `remaining_amount_usd=0`), record `SKIPPED`, and send zero close order.
- WHEN `client.get_portfolio()` fails during a tick containing a `SELL`/`COVER`, THE SYSTEM SHALL fail closed without sending a close or writing `SKIPPED`.
- WHEN opening a new `BUY`/`SHORT`, THE SYSTEM SHALL compute `target = min(sleeve_cap, (free_credit + managed_open_value_usd) / 2) * (paper_notional / paper_equity)` where `managed_open_value_usd` sums only managed `etoro_orders` `positionID`s (never personal positions).
- WHEN a partial `SELL` matches a live managed eToro position, THE SYSTEM SHALL close `sold_qty / (sold_qty + rem_qty)` of the managed eToro position's `units`.

## Permitted Paths

- `specs/etoro-close-guard/SPEC.md`
- `apps/engine/execution/{etoro_client,etoro_mirror,etoro_ops,test_etoro_client,test_etoro_mirror,test_etoro_close_guard}.py`

## Forbidden Red-Line Paths

- `db/migrations/*`, `.github/workflows/*`, `apps/engine/execution/{alpaca_broker,attestation}.py`

## Verification Commands

- `cd .worktrees/etoro-close-guard/apps/engine && /home/cv/Documents/Code/llm-market-bench/apps/engine/.venv/bin/python3 -m pytest execution/test_etoro_client.py execution/test_etoro_mirror.py -q`
- `./.agents/skills/verify/scripts/verify.sh --engine`
