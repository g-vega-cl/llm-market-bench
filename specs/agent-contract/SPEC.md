# Decidable Goal and Finish Agent Contract

## Objective
Make feature kickoff and branch finish decidable across Antigravity CLI, Pi, and Hermes without relying on user prompting discipline, while keeping DeepSeek Flash as the default coder and keeping `ROADMAP.md` product-focused.

## Simplest Acceptable Version
Update the existing root contract, three workflow skills, reviewer prompt, wiki docs, and contract tests to add a Pre-Plan Alignment Gate, 3-class diff-scoped review findings, a 2-round review cap, a 6-line Finish Gate, and a `wiki/entities/triage-inbox.md` quarantine page. Fix two stale lines in `~/.hermes/memories/USER.md`.

## Non-goals
- No new Python gate scripts (`spec_lint.py`), `Permitted Paths` hooks, or `Scope-Expanded:` trailers.
- No edits to Red-Line files (`verify.sh`, `agent_pre_tool_gate.py`, `gate_policies.py`).
- No edits to `ROADMAP.md` and no removal of `disable-model-invocation: true` on `/grill-me`.

## Prior Art (QMD)
- `[[concepts/agentic-worktree-spine]]`, `[[entities/verify-skill]]`, `[[entities/agent-rules]]`, `specs/agentic-setup-v4/SPEC.md`.

## Acceptance Criteria
- WHEN a user asks to build a feature or change product behavior with fuzzy scope, THE SYSTEM SHALL run the Pre-Plan Alignment Gate (1-sentence goal, simplest acceptable version, explicit Not building list, max 4 questions with defaults) before drafting `SPEC.md` or writing code.
- WHEN `/verify` Tier 7 runs, THE SYSTEM SHALL spawn 1 diff-scoped cold reviewer by default (max 2 specialized non-overlapping reviewers on high-stakes diffs) returning `BLOCKING`, `NON-BLOCKING`, `OUT-OF-SCOPE`, and optional 2-line `SIMPLER DESIGN`.
- WHEN Round 2 cold review still returns `FAIL`, THE SYSTEM SHALL stop looping and escalate to the user (architecture change or model tier upgrade).
- WHEN `/verify` finishes, THE SYSTEM SHALL print the 6-line Finish Gate ending in `Ready to /ship: YES` or `NO`.
- WHEN `/ship` lands a branch with sanity-checked `OUT-OF-SCOPE` items, THE SYSTEM SHALL append them (max 3, `[UNVERIFIED]`) to `wiki/entities/triage-inbox.md` and never push while a reviewer is still running.
- WHEN contract tests and `verify.sh --fast` run, `AGENTS.md` stays `<= 5,800` bytes / `<= 125` lines, `verify/SKILL.md` stays `<= 14,000` bytes, and `wiki_lint.py` reports 0 errors.

## Permitted Paths
- `AGENTS.md`, `.agents/skills/implement/SKILL.md`, `.agents/skills/verify/SKILL.md`, `.agents/skills/ship/SKILL.md`, `.pi/agents/reviewer.md`
- `wiki/entities/triage-inbox.md`, `wiki/index.md`, `wiki/entities/verify-skill.md`, `wiki/concepts/agentic-worktree-spine.md`
- `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`, `apps/engine/tests/test_verify_skill.py`, `specs/agent-contract/SPEC.md`
- Outside git: `~/.hermes/memories/USER.md`

## Forbidden Red-Line Paths
- `.agents/skills/verify/scripts/verify.sh`, `apps/engine/agent_pre_tool_gate.py`, `apps/engine/gate_policies.py`, `supabase/migrations/*`, `.github/workflows/*`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_agentic_context_layout.py tests/test_skill_spine_parity.py tests/test_verify_skill.py tests/test_wiki_graph_and_fast_hooks.py -q`
- `./.agents/skills/verify/scripts/verify.sh --fast`
