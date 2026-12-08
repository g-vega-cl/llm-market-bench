# Agent Loop 4-Layer Refactor

## Objective
Refactor coding-agent instructions, skills, reviewer guidance, and add hermetic behavioral trace evals to apply the 4-layer production agent loop model (Learn, Guard, Review, Score).

## Simplest Acceptable Version
Reorganize `AGENTS.md` into a compact repository map and 4-layer loop map (`< 5.0 KB`), add optional `specs/<slug>/PROGRESS.md` on-disk task memory, codify blind-spot-to-skill/test compounding, require 360px/1280px multimodal screenshot inspection in `/qa`, and add `apps/engine/agent_trace_eval.py` scoring 7 behaviors across Antigravity, Pi, and Hermes JSONL traces.

## Non-goals
- Editing `apps/engine/core/llm/prompts.py` (Autoresearch owns trading prompts).
- Adding live LLM benchmark runners or network-dependent evaluations.
- Modifying Red-Line gate/hook files (`agent_pre_tool_gate.py`, `gate_policies.py`, `agent_finish_status.py`, `verify.sh`, `.agents/hooks.json`).

## Acceptance Criteria
- WHEN `AGENTS.md` is inspected, THE SYSTEM SHALL stay `<= 5,000` bytes and `<= 125` lines with a repository map, 4-layer loop structure (Learn, Guard, Review, Score), `PROGRESS.md` pointer, blind-spot compounding rule, and all existing required invariants/tokens (`GEMINI.md` remains symlinked).
- WHEN long or stalled tasks run under `/implement` and land under `/ship`, THE SYSTEM SHALL specify optional `specs/<slug>/PROGRESS.md` (`Done`, `Failed Attempts`, `Next`), keep `SPEC.md` immutable (`<= 60` lines), compound blind spots into skills/hooks + regression tests, and delete ephemeral `PROGRESS.md` on `/ship`.
- WHEN web UI changes run `/qa` and `/verify`, THE SYSTEM SHALL mandate `360x800` and `1280x900` PNG screenshots in `.scratch/qa/` visually inspected via `read_file`, feeding defects into the 2-round loop and passing screenshots to the cold reviewer on new routes or layout refactors.
- WHEN `agent_trace_eval.py` evaluates Antigravity, Pi, or Hermes JSONL traces, THE SYSTEM SHALL score all 7 behavioral checks in `< 100ms` with zero network I/O, reusing `agent_finish_status.py` and `gate_policies.py`/`agent_pre_tool_gate.py`, supporting `--strict`, `--json`, and `--latest`.

## Permitted Paths
- `specs/agent-loop-refactor/SPEC.md`
- `AGENTS.md`, `apps/web/AGENTS.md`
- `.agents/skills/implement/SKILL.md`, `.agents/skills/qa/SKILL.md`, `.agents/skills/verify/SKILL.md`, `.agents/skills/ship/SKILL.md`
- `.pi/agents/reviewer.md`
- `apps/engine/agent_trace_eval.py`, `apps/engine/tests/test_agent_trace_evals.py`, `apps/engine/tests/test_agentic_context_layout.py`
- `wiki/entities/agent-rules.md`, `wiki/concepts/agentic-worktree-spine.md`

## Forbidden Red-Line Paths
- `apps/engine/agent_pre_tool_gate.py`, `apps/engine/gate_policies.py`, `apps/engine/agent_finish_status.py`
- `.agents/hooks.json`, `.agents/skills/verify/scripts/verify.sh`, `supabase/migrations/*`, `apps/engine/core/llm/prompts.py`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_agent_trace_evals.py tests/test_agentic_context_layout.py tests/test_skill_spine_parity.py tests/test_verify_skill.py tests/test_wiki_consistency.py tests/test_wiki_graph_and_fast_hooks.py`
- `./.agents/skills/verify/scripts/verify.sh --engine`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
