# SPEC — remove-basedpyright

## Prior Art (QMD / Code Checked)
- `wiki/concepts/project-linting.md`, `apps/engine/requirements.txt`, `apps/engine/requirements.lock`
- `apps/engine/pyrightconfig.json`, `apps/engine/gate_policies.py`, `apps/engine/tests/test_architecture_fitness.py`
- `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`
- `.husky/pre-commit`, `.agents/skills/verify/scripts/verify.sh`, `.agents/skills/verify/SKILL.md`, `.github/workflows/ci.yml`

## Objective
Remove `basedpyright==1.40.2` and its `nodejs-wheel-binaries==24.19.0` (`275 MB` in `.venv`) across dependencies, hooks, verify scripts, CI, and wiki docs, while replacing dead-code / unused-symbol detection locally with a zero-dependency stdlib `ast` scanner inside `apps/engine/tests/test_architecture_fitness.py` alongside Ruff.

## Mechanical Acceptance Criteria
1. WHEN `apps/engine/requirements.txt` and `apps/engine/requirements.lock` are inspected, neither `basedpyright` nor `nodejs-wheel-binaries` SHALL be present, and `apps/engine/.venv` SHALL uninstall both packages cleanly.
2. WHEN `apps/engine/pyrightconfig.json` is checked, THE file SHALL be removed, and zero references to `basedpyright` or `pyrightconfig.json` SHALL remain in `.husky/pre-commit`, `.agents/skills/verify/SKILL.md`, `.agents/skills/verify/scripts/verify.sh`, `.github/workflows/ci.yml`, `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`, and `wiki/concepts/project-linting.md`.
3. WHEN `apps/engine/tests/test_architecture_fitness.py::test_zero_unreferenced_top_level_symbols` executes using only Python stdlib `ast` and `pathlib`, THE SYSTEM SHALL flag any unreferenced top-level function or class in `apps/engine/*.py`, `core/`, `ingest/`, and `trading/` (not referenced anywhere in `apps/`, `scripts/`, or `tests/`), AND orphaned `extract_file_target` + `extract_shell_c_arg` SHALL be removed from `apps/engine/gate_policies.py`.
4. WHEN `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py` and `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc --cov-fail-under=70` run, BOTH SHALL pass with zero errors and `>= 70%` coverage.

## Failing Reproduction Tests (Red First)
- `apps/engine/tests/test_architecture_fitness.py::test_zero_unreferenced_top_level_symbols`: fails on baseline because `extract_file_target` and `extract_shell_c_arg` in `apps/engine/gate_policies.py` have zero references across `apps/`, `scripts/`, and `tests/`.
- `apps/engine/tests/test_wiki_graph_and_fast_hooks.py::test_pre_commit_auto_sequential_no_basedpyright_and_auto_wiki_header`: asserts zero `basedpyright`/`pyrightconfig.json` references remain in `.husky/pre-commit`, `verify.sh`, `.github/workflows/ci.yml`, `requirements.txt`, `requirements.lock`, and `apps/engine/` while preserving `HERMES_HOME`/`HERMES_SESSION_ID` + low-cgroup sequential mode and `auto-wiki.sh` header checks.

## Red-Line Approvals Required Before Execution
1. **Python dependency removal**: Remove `basedpyright==1.40.2` from `apps/engine/requirements.txt` and `basedpyright==1.40.2` + `nodejs-wheel-binaries==24.19.0` from `apps/engine/requirements.lock` (plus uninstall from shared `apps/engine/.venv`).
2. **CI workflow edit**: Remove the `Typecheck scoped engine modules` (`basedpyright`) step from `.github/workflows/ci.yml`.

## Permitted Paths
- Worktree `.worktrees/remove-basedpyright`:
  - `apps/engine/requirements.txt`, `apps/engine/requirements.lock` *(Red-Line)*
  - `apps/engine/pyrightconfig.json` (delete)
  - `.github/workflows/ci.yml` *(Red-Line)*
  - `.husky/pre-commit`, `.agents/skills/verify/scripts/verify.sh`, `.agents/skills/verify/SKILL.md`
  - `apps/engine/gate_policies.py` (delete dead `extract_file_target` and `extract_shell_c_arg`)
  - `apps/engine/tests/test_architecture_fitness.py`, `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`
  - `wiki/concepts/project-linting.md`

## Forbidden Red-Line Paths
- `supabase/migrations/*.sql`, `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, live trading/execution logic.

## Exact Verification Commands
- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_architecture_fitness.py tests/test_wiki_graph_and_fast_hooks.py tests/test_agent_pre_tool_gate.py -q`
- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc --cov-fail-under=70`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
