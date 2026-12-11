# Remove the LLM verifier stage

## Objective
Delete the decommissioned second-step LLM verifier so no bypass flags exist to mislead auditors, while leaving every deterministic execution guardrail untouched.

## Simplest Acceptable Version
Remove the verification call path, its models/prompts/config keys and its test surface in one commit; re-point the two agent-facing rejection tools at the validation/compliance rejections that still occur.

## Non-goals
- No change to pre-market validation, the 2% drift guard, semantic-overlap gate, Reg T capacity, the $1,000 floor or `MAX_POSITION_WEIGHT_PCT`.
- No re-tuning of sizing, no schema migration, no new table or column.
- No change to the three autoresearch tracks beyond the tool they may call.

## Acceptance Criteria
- WHEN a BUY decision reaches execution, THE SYSTEM SHALL size it from the quantity tool or allocation math and execute without any LLM verification call.
- WHEN any module imports `core.llm.verification`, `VerificationResult`, `VERIFIER_SYSTEM_PROMPT` or `is_verifier_enabled_for_owner`, THE IMPORT SHALL fail (symbols deleted, not stubbed).
- WHEN the autoresearcher inspects `track_claude` rejections, THE TOOL `inspect_trade_rejections` SHALL return recent `REJECTED_*` decisions and describe the deterministic guardrails, never a verifier SOP.
- WHEN a model calls `get_trade_rejections`, THE SYSTEM SHALL return recent `REJECTED_*` rows with their recorded reasons.
- WHEN the engine test suite runs, no test shall reference `SKIP_VERIFIER_OWNER_IDS`, `REJECTED_VERIFICATION` as a produced status, or `ADJUSTED_ALLOCATION`.

## Permitted Paths
- `apps/engine/pipeline/decision_processor.py`, `apps/engine/core/models.py`
- `apps/engine/core/llm/{verification.py,prompts.py,prompt_factory.py,tools.py,handlers/base.py}`
- `apps/engine/core/config.py`, `apps/engine/main.py`, `apps/engine/tasks/backtest_autoresearch.py`
- `apps/engine/tools/compliance.py`, `apps/engine/autoresearch/{tools.py,researcher.py,program.md}`
- `packages/config/models.json`, `packages/config/tools.json`
- `apps/engine/tests/*`, `apps/web/src/features/autoresearch/components/ExperimentDetails.test.tsx`
- `wiki/**`, `raw/docs/database-schema.md`, `raw/docs/engine/data-flow.md`, `specs/sizing-cap-tool-parity/SPEC.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, `.agents/hooks.json`, `.github/workflows/*`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_buy_sizing_parity.py tests/test_autoresearch_rejection_tools.py tests/test_multi_track_autoresearch.py tests/test_model_registry_currency.py -q`
- `cd apps/engine && ./.venv/bin/python3 -m pytest -q` (SEQUENTIAL=1)
- `pnpm biome check apps/web/src/features/autoresearch`
