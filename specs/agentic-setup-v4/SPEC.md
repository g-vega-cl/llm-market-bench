# Agentic Setup v4: MCP Consolidation, Pre-Commit & Red-Line Hardening, and Skill/Wiki Sync

## Objective
Retire the duplicate `mcp-knowledge-rag` server and stale `.ai/mcp/mcp.json`, wire `context7` into Antigravity CLI via `.agents/plugins/context7/`, close Red-Line and `.husky/pre-commit` gaps, mark Strata deprecated in agentic configs/docs, extend `wiki_lint.py` to lint skills/rules/`.pi/skills` symlinks, single-source the Tier 7 reviewer prompt + `RESEARCH.md` subagent delegation, and index `specs/` in QMD with a `/ship` compound check.

## Acceptance Criteria
- WHEN `packages/mcp-knowledge-rag/` and `.ai/mcp/mcp.json` are retired, THE SYSTEM SHALL remove `knowledge-rag` from `.mcp.json`, `.pi/mcp.json`, `verify.sh`, `.husky/pre-commit`, `ci.yml`, and `pnpm-lock.yaml`, and provide `.agents/plugins/context7/` (`plugin.json` + `mcp_config.json` pinned to `@upstash/context7-mcp@4.9.3`, without `hooks.json`).
- WHEN `gate_policies.py` checks Red-Line paths, THE SYSTEM SHALL include `.husky/commit-msg`, `.husky/post-commit`, `.husky/post-merge`, `apps/engine/secret_scanner.py`, and `apps/engine/commit_msg_lint.py` in `REDLINE_EXACT_SUFFIXES`.
- WHEN `.husky/pre-commit` runs, THE SYSTEM SHALL block staged Red-Line edits unless `ALLOW_REDLINE_EDIT=1`, run `test_migration_grants.py` on staged `supabase/migrations/*.sql`, and run `wiki_lint.py` plus fast agentic contract tests on staged `AGENTS.md`, `PRODUCT.md`, `apps/*/AGENTS.md`, `.agents/**`, `.pi/**`, `.mcp.json`, or `scripts/**`.
- WHEN `.github/workflows/ci.yml` runs `test-engine`, THE SYSTEM SHALL execute the Red-Line PR guard after `actions/setup-python@v6`.
- WHEN `wiki_lint.py` runs, THE SYSTEM SHALL validate backtick repo paths, `[[wikilinks]]`, zero retired `Principle N` citations, and 1:1 `.pi/skills/*` symlink parity across `AGENTS.md`, `PRODUCT.md`, `apps/*/AGENTS.md`, `.agents/rules/*.md`, and `.agents/skills/*/SKILL.md`.
- WHEN Strata is deprecated in agentic configs/docs, THE SYSTEM SHALL remove `"auto-strata-go"` from `.agents/reviewer-profiles.json` and mark Strata deprecated in `apps/engine/AGENTS.md`, `.agents/skills/qmd-wiki/SKILL.md`, `scripts/qmd-garden.sh`, `ROADMAP.md`, and affected `wiki/` pages without touching `apps/free_llm_proxy/` or `docker/archive/`.
- WHEN Tier 7 review or `>5`-file `RESEARCH.md` discovery runs, THE SYSTEM SHALL use `.pi/agents/reviewer.md` as the single canonical Tier 7 reviewer prompt and provide `.pi/agents/researcher.md` for read-only subagent exploration.
- WHEN `scripts/qmd-garden.sh` or `/ship` runs, THE SYSTEM SHALL register `specs/` as a 4th QMD collection, include a Compound wiki check in `ship/SKILL.md`, and remove empty `specs/retirement-sim`.

## Permitted Paths
- `specs/agentic-setup-v4/SPEC.md`
- `.mcp.json`, `.pi/mcp.json`, `.ai/mcp/mcp.json` (delete), `packages/mcp-knowledge-rag/**` (delete), `pnpm-lock.yaml`
- `.agents/plugins/context7/plugin.json`, `.agents/plugins/context7/mcp_config.json`
- `.agents/reviewer-profiles.json`, `.agents/rules/python-execution.md`, `.agents/skills/grill-me/SKILL.md`, `.agents/skills/implement/SKILL.md`, `.agents/skills/qmd-wiki/SKILL.md`, `.agents/skills/ship/SKILL.md`, `.agents/skills/verify/SKILL.md`, `.agents/skills/verify/scripts/verify.sh`
- `.pi/agents/reviewer.md`, `.pi/agents/researcher.md`
- `.husky/pre-commit`, `.github/workflows/ci.yml`
- `apps/engine/AGENTS.md`, `apps/engine/gate_policies.py`, `apps/engine/wiki_lint.py`
- `apps/engine/tests/test_agent_pre_tool_gate.py`, `apps/engine/tests/test_agentic_context_layout.py`, `apps/engine/tests/test_verify_skill.py`, `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`
- `scripts/qmd-garden.sh`, `ROADMAP.md`, `wiki/**`, `specs/retirement-sim` (delete)

## Forbidden Red-Line Paths (without explicit approval)
- `supabase/migrations/*.sql`, `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, `apps/free_llm_proxy/**`, `docker/archive/**`

## Verification Commands
- `cd .worktrees/agentic-setup-v4/apps/engine && ./.venv/bin/python3 -m pytest tests/test_agent_pre_tool_gate.py tests/test_agentic_context_layout.py tests/test_verify_skill.py tests/test_wiki_graph_and_fast_hooks.py`
- `cd .worktrees/agentic-setup-v4 && ALLOW_REDLINE_EDIT=1 ./.agents/skills/verify/scripts/verify.sh --fast`
