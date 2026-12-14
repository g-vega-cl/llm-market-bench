# Harness Risk Tiering and Lean Skill Contracts

## Objective
Reduce unnecessary multi-turn review and choreography overhead on localized low-risk diffs while preserving deterministic safety, test, and high-stakes cold-review gates.

## Simplest Acceptable Version
1. Exempt localized low-risk edits (`<= 2` non-high-risk production files, no stale prior review) from `cold_reviewer_before_ready` failure in `apps/engine/agent_trace_eval.py` (`N/A` instead of `FAIL`).
2. Trim procedural micro-choreography from `.agents/skills/implement/SKILL.md` and `.agents/skills/verify/SKILL.md` so heavy drills apply to high-stakes diffs.
3. Align `.agents/reviewer-profiles.json` to keep `auto-go` / peer-frontier models first and document localized exemptions, then sync `wiki/`.

## Non-goals
- Weakening `agent_pre_tool_gate.py`, `agent_finish_status.py`, `.pi/extensions/finish-gate.ts`, or `verify.sh`.
- Modifying `apps/engine/core/llm/prompts.py` or `autoresearch`.

## Acceptance Criteria
- WHEN a trace edits `<= 2` low-risk production files and ends `READY_TO_SHIP` with tests passing and no prior reviewer, THE SYSTEM SHALL mark `cold_reviewer_before_ready` as `N/A`.
- WHEN a trace edits `> 2` production files OR touches any high-risk/redline path (`db/migrations/`, `.github/workflows/`, `apps/engine/execution/`, `apps/engine/trading/`, `apps/engine/autoresearch/`, `apps/web/src/routes/`, or Red-Line files) without a cold reviewer after the last edit, THE SYSTEM SHALL mark `cold_reviewer_before_ready` as `FAIL`.
- WHEN a trace invokes a reviewer before the final edit and does not re-run review after the final edit, THE SYSTEM SHALL mark `cold_reviewer_before_ready` as `FAIL`.

## Permitted Paths
- `specs/harness-risk-tiering/SPEC.md`
- `apps/engine/agent_trace_eval.py`
- `apps/engine/tests/test_agent_trace_evals.py`
- `.agents/skills/implement/SKILL.md`
- `.agents/skills/verify/SKILL.md`
- `.agents/reviewer-profiles.json`
- `wiki/concepts/agentic-worktree-spine.md`
- `wiki/entities/agent-rules.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/autoresearch/evaluator.py`, `.github/workflows/*`, `apps/engine/agent_pre_tool_gate.py`
- (Explicit user approval granted for `apps/engine/agent_trace_eval.py`.)

## Verification Commands
- `/home/cv/Documents/Code/llm-market-bench/apps/engine/.venv/bin/python3 -m pytest /home/cv/Documents/Code/llm-market-bench/.worktrees/harness-risk-tiering/apps/engine/tests/test_agent_trace_evals.py /home/cv/Documents/Code/llm-market-bench/.worktrees/harness-risk-tiering/apps/engine/tests/test_agentic_context_layout.py /home/cv/Documents/Code/llm-market-bench/.worktrees/harness-risk-tiering/apps/engine/tests/test_wiki_graph_and_fast_hooks.py`
- `./.agents/skills/verify/scripts/verify.sh --fast`
