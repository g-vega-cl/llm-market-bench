# BUY Sizing: Tool Parity + Position Cap

## Objective
Stop the engine from sizing BUYs at `allocation_percentage × buying_power` while ignoring what
`calculate_buy_quantity` returned, and enforce the 22% per-position ceiling in code instead of prompts.

## Simplest Acceptable Version
When a BUY decision carries the tool's recommended share count (captured from the tool result in
message history), size the order with that number; otherwise keep today's allocation math. Clamp the
final quantity so held + bought ≤ `MAX_POSITION_WEIGHT_PCT` (default 22) of total equity, and reject
the trade with `REJECTED_POSITION_CAP` when the position already exceeds the ceiling.

## Non-goals
- No change to SELL sizing (`int(held × percentage/100)` already matches the tool).
- No DB migration, no new table/column, no change to the trade-broadcast reason text.
- No hard rejection on a tool-quantity mismatch alone; the diff is logged and stored, the cap clamps.
- No cap tuning per portfolio; one env-overridable global (`MAX_POSITION_WEIGHT_PCT`), 0 disables.

## Acceptance Criteria
- WHEN a BUY decision has `_tool_quantity` set, THE SYSTEM SHALL size from it rather than from `allocation_percentage` × buying power.
- WHEN held value + order value exceeds the cap, THE SYSTEM SHALL reduce quantity to the largest whole share count inside the cap (floor).
- WHEN the held position already exceeds the cap, THE SYSTEM SHALL reject the BUY as `REJECTED_POSITION_CAP` and shall not fall back to a 1-share order.
- WHEN the verifier raises quantity via `ADJUSTED_ALLOCATION`, THE SYSTEM SHALL re-apply the cap before execution.
- WHEN the tool recommended N shares and the fill is M ≠ N, THE SYSTEM SHALL record both numbers in decision metadata and log the diff.
- WHEN `calculate_*` tool results are in message history, THE SYSTEM SHALL extract the recommended quantity for that ticker and side (last call wins).

## Permitted Paths
- `apps/engine/core/config.py`, `apps/engine/core/models.py`
- `apps/engine/pipeline/decision_processor.py`
- `apps/engine/core/llm/analysis_pipeline/validation.py`
- `apps/engine/tests/test_buy_sizing_parity.py`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/autoresearch/evaluator.py`, `.github/workflows/*`

## Verification Commands
- `cd apps/engine && /home/cv/Documents/Code/llm-market-bench/apps/engine/.venv/bin/python3 -m pytest tests/test_buy_sizing_parity.py -q`
- `cd apps/engine && ./.venv/bin/ruff check core/config.py core/models.py pipeline/decision_processor.py core/llm/analysis_pipeline/validation.py tests/test_buy_sizing_parity.py`
