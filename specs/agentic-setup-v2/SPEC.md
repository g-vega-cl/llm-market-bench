# SPEC — agentic-setup-v2

## Prior Art (QMD / Code Checked)
- `wiki/entities/agent-pre-tool-gate.md`, `wiki/concepts/agentic-worktree-spine.md`, `wiki/concepts/project-linting.md`, `wiki/entities/ruff-linter.md`
- `apps/engine/gate_policies.py`, `apps/engine/ruff.toml`, `.github/workflows/ci.yml`, `.agents/skills/verify/scripts/verify.sh`
- `.agents/skills/implement/SKILL.md`, `.agents/skills/verify/SKILL.md`, `.pi/agents/reviewer.md`, `.mcp.json`, `.pi/mcp.json`

## Objective
Harden local Red-Line self-modification defenses, enforce timezone and silent-exception rules via Ruff, add a one-command worktree bootstrap script, cancel stale PR CI runs, separate mechanical defects from product ambiguity in reviews, and register Context7 live library docs across harnesses.

## Acceptance Criteria
1. WHEN `gate_policies.py` evaluates `write_file`, `edit_file`, V4A `patch`, or shell file-mutation commands targeting `apps/engine/gate_policies.py`, `apps/engine/agent_pre_tool_gate.py`, `apps/engine/shell_scanner.py`, `.agents/hooks.json`, or `.pi/extensions/bench-gate.ts`, THE SYSTEM SHALL return `ask` (or Hermes `approve`), matching `verify.sh` and `.github/workflows/ci.yml` Red-Line guards.
2. WHEN `ruff check apps/engine/` runs, THE SYSTEM SHALL enforce `DTZ`, `S110`, `S112`, `S307`, `S602`, and `S605` across all new and clean modules with legacy files explicitly grandfathered in `[lint.per-file-ignores]`.
3. WHEN `./scripts/worktree-new.sh <slug>` runs, THE SYSTEM SHALL validate `<slug>`, create `.worktrees/<slug>`, symlink `apps/engine/.venv`, and install workspace JS links via `pnpm --dir <wt> install --frozen-lockfile --prefer-offline`.
4. WHEN `.github/workflows/ci.yml` triggers on a PR or feature branch push, THE SYSTEM SHALL cancel obsolete in-progress runs via `concurrency` while letting `refs/heads/main` runs complete.
5. WHEN `.pi/agents/reviewer.md`, `.agents/skills/implement/SKILL.md`, and `.agents/skills/verify/SKILL.md` guide Tier 7 reviews, THE SYSTEM SHALL separate mechanical `[DEFECT]` findings (auto-fixed) from `[AMBIGUITY]` findings (escalated to the user).
6. WHEN `.mcp.json` and `.pi/mcp.json` are loaded, BOTH SHALL register `context7` alongside `qmd` and `knowledge-rag` with identical server keys.

## Permitted Paths
- `specs/agentic-setup-v2/SPEC.md`, `apps/engine/gate_policies.py`, `apps/engine/ruff.toml`, `.github/workflows/ci.yml`
- `scripts/worktree-new.sh`, `.agents/skills/verify/scripts/verify.sh`, `.agents/skills/implement/SKILL.md`, `.agents/skills/verify/SKILL.md`, `.pi/agents/reviewer.md`, `.mcp.json`, `.pi/mcp.json`
- `apps/engine/tests/test_agent_pre_tool_gate.py`, `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`
- `wiki/entities/agent-pre-tool-gate.md`, `wiki/entities/ruff-linter.md`, `wiki/concepts/project-linting.md`, `wiki/concepts/agentic-worktree-spine.md`
- Host outside git: `/home/cv/.hermes/config.yaml`

## Forbidden Red-Line Paths
- `supabase/migrations/*.sql`, `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, trading/portfolio modules.

## Verification Commands
- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_agent_pre_tool_gate.py tests/test_agentic_context_layout.py tests/test_verify_skill.py tests/test_wiki_graph_and_fast_hooks.py -q`
- `ALLOW_REDLINE_EDIT=1 ./.agents/skills/verify/scripts/verify.sh --fast`
