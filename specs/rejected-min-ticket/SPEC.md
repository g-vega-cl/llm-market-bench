# Split Minimum-Ticket Rejections from REJECTED_MARGIN

## Objective
Stop labelling trades rejected by the dynamic minimum-trade-value floor as `REJECTED_MARGIN`, which is reserved for insufficient buying power.

## Simplest Acceptable Version
1. `ValidationResult` carries `reason_code` (`buying_power` or `min_ticket`) on every compliance failure.
2. `decision_processor.py` maps `min_ticket` failures to `REJECTED_MIN_TICKET` and keeps every other compliance failure as `REJECTED_MARGIN`.
3. The audit status whitelist, schema-doc generator, and affected docs list the new status.

## Non-goals
- Backfilling the 26 historical `REJECTED_MARGIN` decisions.
- Renaming `REJECTED_MARGIN` or changing the minimum-trade-value rule.
- Fixing unrelated status-whitelist drift such as `REJECTED_POSITION_CAP`.

## Acceptance Criteria
- WHEN a BUY or non-tool SELL fails the dynamic minimum-trade-value floor, THE SYSTEM SHALL record `REJECTED_MIN_TICKET`.
- WHEN a BUY exceeds buying power, THE SYSTEM SHALL record `REJECTED_MARGIN`.
- WHEN historical rows are queried, THE SYSTEM SHALL leave their statuses untouched.

## Permitted Paths
- `specs/rejected-min-ticket/SPEC.md`
- `apps/engine/execution/reg_t_validation.py`
- `apps/engine/pipeline/decision_processor.py`
- `apps/engine/core/audit/checks.py`
- `apps/engine/scripts/generate_schema_docs.py`
- `apps/engine/tests/test_min_trade_equity.py`
- `apps/engine/tests/test_sell_guardrails.py`
- `apps/engine/tests/test_concurrency_invariants.py`
- `raw/docs/database-schema.md`
- `raw/docs/engine/data-flow.md`
- `wiki/concepts/observability-standard.md`
- `wiki/concepts/state-machines.md`
- `wiki/concepts/verifier-bypass.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `.github/workflows/*`, `apps/engine/autoresearch/evaluator.py`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_min_trade_equity.py tests/test_sell_guardrails.py tests/test_concurrency_invariants.py`
- `./.agents/skills/verify/scripts/verify.sh --engine`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
