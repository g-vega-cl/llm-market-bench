# SPEC — deeper-verification-pass

## Prior Art (QMD / Code Checked)
- `wiki/concepts/project-linting.md`, `wiki/concepts/agentic-worktree-spine.md`, `git-history/2026-12.md`
- `apps/engine/pyrightconfig.json`, `apps/engine/gate_policies.py`, `apps/engine/tests/test_architecture_fitness.py`
- `.husky/pre-commit`, `.agents/skills/verify/scripts/verify.sh`, `.agents/skills/verify/SKILL.md`, `.github/workflows/ci.yml`

## Objective
Expand `basedpyright` typechecking (`core/`, `ingest/`, `trading/`) and enforce zero-dependency dead-code detection (`basedpyright` unused-symbol rules plus a stdlib `ast` cross-module scanner in `test_architecture_fitness.py`) without adding any external dependencies or Playwright.

## Measured Baseline & Minimal-Code Design
- `apps/engine/pyrightconfig.json` currently excludes 14 files in `core/` (`56` errors across 13 files; `0` in `core/llm/handlers/__init__.py`) and omits `ingest/` (`7` errors across 4 files) and `trading/` (`49` errors across 3 files, 43 in `trading/runner.py`). Leaving `execution/` (`1,272` errors) plus `analytics/`, `audit/`, and `memory/` out of Wave 1 avoids speculative casts in order-execution code.
- Extra packages (`vulture`, `@playwright/test`) are unnecessary:
  1. `basedpyright==1.40.2` (already pinned) natively supports `"reportUnusedFunction": "error"`, `"reportUnusedClass": "error"`, `"reportUnusedVariable": "error"`, and `"reportUnreachable": "warning"`.
  2. Ruff (`F401`, `F841`) already checks unused imports and locals.
  3. A ~50-line stdlib `ast` scan in `apps/engine/tests/test_architecture_fitness.py` detects unreferenced top-level functions and classes across the whole repo in `< 1s` with zero external packages. On baseline, that scan immediately caught two orphaned functions in `apps/engine/gate_policies.py` (`extract_file_target` and `extract_shell_c_arg`) out of `494` scanned definitions.
- Because `.github/workflows/ci.yml`, `.husky/pre-commit`, and `.agents/skills/verify/scripts/verify.sh` already run `basedpyright` and `pytest`, no workflow edits or dependency changes are needed.

## Mechanical Acceptance Criteria
1. WHEN `cd apps/engine && ./.venv/bin/basedpyright` runs with `apps/engine/pyrightconfig.json` having zero per-file exclusions under `core/`, including `core`, `ingest`, and `trading` alongside the six root guardrail scripts, and enabling `"reportUnusedFunction": "error"`, `"reportUnusedClass": "error"`, `"reportUnusedVariable": "error"`, and `"reportUnreachable": "warning"`, THE SYSTEM SHALL exit `0` with `0 errors`.
2. WHEN `apps/engine/tests/test_architecture_fitness.py::test_zero_unreferenced_top_level_symbols` scans non-test modules across the typed engine scope (`apps/engine/*.py`, `core/`, `ingest/`, `trading/`) against AST references in `apps/`, `scripts/`, and `tests/`, THE SYSTEM SHALL pass with zero unreferenced top-level functions or classes (and remove orphaned `extract_file_target` and `extract_shell_c_arg` from `apps/engine/gate_policies.py`).
3. WHEN `.husky/pre-commit` commits staged changes under `apps/engine/core/*`, `apps/engine/conftest.py`, or `apps/engine/execution/*`, or when `/verify` / `ci.yml` executes `basedpyright` and `pytest`, THE SYSTEM SHALL enforce both expanded typing and the cross-module dead-symbol fitness test automatically.
4. WHEN `apps/engine/tests/test_wiki_graph_and_fast_hooks.py` runs, THE SYSTEM SHALL verify `apps/engine/pyrightconfig.json` covers `core`, `ingest`, and `trading` with zero `core/*` exclusions and enables `reportUnusedFunction`/`reportUnusedClass`/`reportUnusedVariable`.

## Failing Reproduction Checks (Red First)
- Removing `core/*` exclusions and adding `ingest` + `trading` plus unused-symbol checks in `apps/engine/pyrightconfig.json` fails `basedpyright` (`112+` baseline errors).
- `apps/engine/tests/test_architecture_fitness.py::test_zero_unreferenced_top_level_symbols` fails on `extract_file_target` and `extract_shell_c_arg` in `apps/engine/gate_policies.py` before cleanup.
- `apps/engine/tests/test_wiki_graph_and_fast_hooks.py::test_pyrightconfig_covers_core_ingest_trading_without_core_exclusions` fails before updating `pyrightconfig.json`.

## Red-Line Approvals Required
- None. Zero dependencies added (`requirements.txt`, `requirements.lock`, `package.json`, `pnpm-lock.yaml` untouched) and zero `.github/workflows/*.yml`, migration, or evaluator edits needed.

## Permitted Paths
- Worktree `.worktrees/deeper-verification-pass`:
  - `apps/engine/pyrightconfig.json`
  - `apps/engine/gate_policies.py` (delete dead `extract_file_target` and `extract_shell_c_arg` if unused in tests)
  - The 13 error-bearing excluded `core/` files plus error-bearing `ingest/` (4 files) and `trading/` (3 files) strictly for minimal type annotations/narrowing
  - `apps/engine/tests/test_architecture_fitness.py`, `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`, `apps/engine/tests/test_agent_pre_tool_gate.py`
  - `wiki/concepts/project-linting.md`

## Forbidden Red-Line Paths
- `supabase/migrations/*.sql`, `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, `.github/workflows/*`, package dependency manifests, and runtime behavior changes in `apps/engine/execution/*`.

## Exact Verification Commands
- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `cd apps/engine && ./.venv/bin/basedpyright`
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_architecture_fitness.py tests/test_wiki_graph_and_fast_hooks.py tests/test_agent_pre_tool_gate.py -q`
- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc --cov-fail-under=70`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
