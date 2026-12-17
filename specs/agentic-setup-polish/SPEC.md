> **Status: SUPERSEDED** — historical contract; see newer specs and `wiki/` for current behavior.

# Spec: Agentic Setup Polish (verify.sh, pre-commit, specs lifecycle, Red-Line CI parity)

**Slug**: `agentic-setup-polish`  
**Prior Art (QMD / Repo)**: `.agents/skills/verify/scripts/verify.sh`, `.husky/pre-commit`, `.husky/post-commit`, `.github/workflows/ci.yml`, `.agents/skills/implement/SKILL.md`, `.agents/skills/ship/SKILL.md`, `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`, `wiki/entities/agent-pre-tool-gate.md`

## Objective
Fix verification script edge cases (`verify.sh`), align `pre-commit` and CI Red-Line/formatting checks, and standardize the `specs/<slug>/SPEC.md` git lifecycle without touching active feature worktrees.

## Mechanical Acceptance Criteria

1. **`verify.sh` deleted-file safety**
   - WHEN a branch deletes or renames a Python file under `apps/engine/`
   - THE SYSTEM SHALL filter `MODIFIED_PY` in `.agents/skills/verify/scripts/verify.sh` with `--diff-filter=ACMR` so `ruff check` (C901) and `grep` never fail on missing deleted paths.

2. **`verify.sh` QMD NVM + `flock` parity**
   - WHEN `verify.sh` runs in an environment where `qmd` is installed under `~/.nvm` (Node 24) or `~/.npm-global/bin` and `~/.config` is writable
   - THE SYSTEM SHALL resolve `qmd` using the same NVM/npm-global fallback as `scripts/qmd-garden.sh` and wrap `qmd update` + `qmd embed` under `flock` on `/tmp/llm-market-bench-git-history.lock` so it never races `.husky/post-commit` or `qmd-garden.sh`.

3. **`verify.sh` `mcp-knowledge-rag` test parity**
   - WHEN `verify.sh` runs full or `--web` verification (`FAST=false`)
   - THE SYSTEM SHALL execute `pnpm --filter @llm-market-bench/mcp-knowledge-rag test` alongside web tests, matching `.github/workflows/ci.yml` and `.husky/pre-commit`.

4. **`pre-commit` formatting parity**
   - WHEN `.husky/pre-commit` checks staged `apps/engine/*.py` files
   - THE SYSTEM SHALL run `ruff format --check` on `${ENGINE_PY_REL[@]}` right after `ruff check` so unformatted Python is caught before commit rather than failing later in `verify.sh` or CI.

5. **Red-Line guard parity (`verify.sh` + CI)**
   - WHEN a branch or PR modifies `apps/engine/agent_pre_tool_gate.py`, `apps/engine/gate_policies.py`, or `.github/workflows/*` (in addition to `apps/engine/autoresearch/evaluator.py` and `apps/engine/local_autoresearch/single_prompt_ratchet.py`)
   - THE SYSTEM SHALL require `ALLOW_REDLINE_EDIT=1` in `verify.sh` and the `allow-redline-edit` PR label in `.github/workflows/ci.yml`.

6. **`specs/` lifecycle rule + cleanup**
   - WHEN a multi-file task uses `specs/<slug>/SPEC.md`
   - THE SYSTEM SHALL document in `.agents/skills/implement/SKILL.md` and `.agents/skills/ship/SKILL.md` that `specs/<slug>/SPEC.md` is committed with the feature branch (not left untracked on `main`), and commit the four completed untracked specs (`agentic-setup-cleanup`, `agentic-setup-hardening`, `deeper-verification-pass`, `remove-basedpyright`) alongside this change.

7. **Active worktrees preserved**
   - WHEN executing this spec
   - THE SYSTEM SHALL leave `.worktrees/feat/receipts-v1`, `.worktrees/public-proof`, and `.worktrees/retirement-sim` untouched (user can triage/ship them separately).

## Permitted Paths
- `.agents/skills/verify/scripts/verify.sh`
- `.agents/skills/implement/SKILL.md`
- `.agents/skills/ship/SKILL.md`
- `.husky/pre-commit`
- `.github/workflows/ci.yml` *(Red-Line path — explicitly included for user sign-off)*
- `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`
- `specs/agentic-setup-polish/SPEC.md`
- `specs/agentic-setup-cleanup/SPEC.md`, `specs/agentic-setup-hardening/SPEC.md`, `specs/deeper-verification-pass/SPEC.md`, `specs/remove-basedpyright/SPEC.md`

## Forbidden Red-Line Paths (Out of Scope)
- `supabase/migrations/*.sql`
- `apps/engine/autoresearch/evaluator.py`
- `apps/engine/local_autoresearch/single_prompt_ratchet.py`
- `apps/engine/agent_pre_tool_gate.py`, `apps/engine/gate_policies.py`

## Verification Commands
```bash
./apps/engine/.venv/bin/python3 -m pytest apps/engine/tests/test_wiki_graph_and_fast_hooks.py -q
./apps/engine/.venv/bin/ruff check apps/engine/tests/test_wiki_graph_and_fast_hooks.py
./apps/engine/.venv/bin/ruff format --check apps/engine/tests/test_wiki_graph_and_fast_hooks.py
./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py
./.agents/skills/verify/scripts/verify.sh --fast
```
