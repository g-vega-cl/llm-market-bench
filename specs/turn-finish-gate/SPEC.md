# Turn Finish Gate for Pi, Hermes, and Antigravity

## Objective
Ensure every planning, coding, review, and deploy reply ends with a deterministic `State:` / `Next:` footer backed by real git and verification checks in Pi and Hermes so the user never has to ask "are we done?".

## Simplest Acceptable Version
Add a 7-state `State:` / `Next:` turn footer rule to `AGENTS.md` (tightening existing prose to stay under 5,800 bytes), ship a stdlib-only `apps/engine/agent_finish_status.py` checker, wire it into `.pi/extensions/finish-gate.ts` (`agent_before_settle` + TUI status bar) and Hermes `hooks.pre_verify`, and mirror the rule globally into `~/.pi/agent/extensions/finish-gate.ts` and `~/.hermes/SOUL.md`.

## Non-goals
- No edits to Red-Line files (`verify.sh`, `agent_pre_tool_gate.py`, `gate_policies.py`, `.pi/extensions/bench-gate.ts`, `.husky/pre-commit`, `.github/workflows/*`).
- No automatic merging or pushing to `main`; `/ship` remains manual.
- No custom Telegram bot commands, web UI widgets, or full `AGENTS.md` command-table refactor.

## Prior Art (QMD)
- `specs/agent-contract/SPEC.md`, `[[concepts/agentic-worktree-spine]]`, `[[entities/agent-pre-tool-gate]]`, `[[concepts/state-machines]]`, `[[entities/verify-skill]]`.

## Acceptance Criteria
- WHEN any coding, planning, review, or deploy turn completes, THE SYSTEM SHALL require a 2-line footer with `State:` in `{ALIGNING, PLAN_READY, CODING, VERIFYING, BLOCKED, READY_TO_SHIP, SHIPPED}` and one concrete `Next:` action.
- WHEN `apps/engine/agent_finish_status.py --hermes-pre-verify` receives a Hermes `pre_verify` payload after code edits where `final_response` omits a valid `State:` / `Next:` footer OR claims `READY_TO_SHIP` / `Ready to /ship: YES` on a dirty git tree (or on `main` in a worktree repo), THE SYSTEM SHALL emit `{"action": "continue", "message": "..."}` on attempt `0` and allow completion once valid or `attempt >= 1`.
- WHEN `apps/engine/agent_finish_status.py --pi-check` runs from `.pi/extensions/finish-gate.ts` during `agent_before_settle`, THE SYSTEM SHALL inject at most 1 invisible `custom_message` continuation nudge when the footer is missing after edits or `READY_TO_SHIP` contradicts dirty git state or post-edit unverified state, and update the Pi TUI status bar via `ctx.ui.setStatus`.
- WHEN Pi loads both `~/.pi/agent/extensions/finish-gate.ts` and `.pi/extensions/finish-gate.ts`, THE SYSTEM SHALL deduplicate registration via `globalThis` and fall back to standalone git checks outside `llm-market-bench`.
- WHEN contract tests and `verify.sh --fast` run, `AGENTS.md` stays `<= 5,800` bytes / `<= 125` lines, `verify/SKILL.md` stays `<= 14,000` bytes, `wiki_lint.py` reports 0 errors, and all new tests run `< 100ms` hermetically.

## Permitted Paths
- `specs/turn-finish-gate/SPEC.md`
- `AGENTS.md`, `.agents/skills/implement/SKILL.md`, `.agents/skills/verify/SKILL.md`
- `apps/engine/agent_finish_status.py`, `apps/engine/tests/test_agent_finish_status.py`
- `.pi/extensions/finish-gate.ts`
- `apps/engine/tests/test_agentic_context_layout.py`, `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`
- `wiki/concepts/agentic-worktree-spine.md`, `wiki/concepts/state-machines.md`, `wiki/entities/agent-rules.md`
- Outside git: `~/.pi/agent/extensions/finish-gate.ts`, `~/.hermes/config.yaml`, `~/.hermes/shell-hooks-allowlist.json`, `~/.hermes/SOUL.md`

## Forbidden Red-Line Paths
- `.agents/skills/verify/scripts/verify.sh`, `apps/engine/agent_pre_tool_gate.py`, `apps/engine/gate_policies.py`, `.pi/extensions/bench-gate.ts`, `.agents/hooks.json`, `.husky/pre-commit`, `.github/workflows/*`, `supabase/migrations/*`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_agent_finish_status.py tests/test_agentic_context_layout.py tests/test_skill_spine_parity.py tests/test_verify_skill.py tests/test_wiki_graph_and_fast_hooks.py -q`
- `./.agents/skills/verify/scripts/verify.sh --fast`
