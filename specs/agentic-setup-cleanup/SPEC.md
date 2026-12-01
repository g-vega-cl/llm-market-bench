# SPEC — agentic-setup-cleanup

## Prior Art (QMD / Code Checked)
- `wiki/concepts/agentic-worktree-spine.md`, `wiki/concepts/mcp-setup.md`, `wiki/entities/agent-pre-tool-gate.md`
- `apps/engine/agent_pre_tool_gate.py`, `apps/engine/gate_policies.py`, `apps/engine/shell_scanner.py`
- `.agents/reviewer-profiles.json`, `packages/config/models.json`, `.mcp.json`, `.pi/mcp.json`
- `apps/engine/tests/test_architecture_fitness.py`, `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`, `apps/engine/tests/test_agent_pre_tool_gate.py`

## Objective
Close the five remaining agentic setup gaps with zero new external dependencies:
1. Enforce file-mutation and `.env` parity on shell `REDIR_OUT` and file-writing shell commands in `apps/engine/agent_pre_tool_gate.py`.
2. Add `.pi/agents/reviewer.md` (read-only, inheriting the active session model such as `auto-go`) and update `.agents/reviewer-profiles.json` to match `free-llm` (`auto-go`) and `packages/config/models.json`.
3. Add a stdlib AST guard in `apps/engine/tests/test_architecture_fitness.py` blocking new unmocked `time.sleep` / `asyncio.sleep` calls (`> 0`) in engine tests.
4. Add `knowledge-rag` to `.pi/mcp.json` to match `.mcp.json` and enforce parity in `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`.
5. Remove the 5 tracked root scratch files (`debug_import.py`, `test_fix.py`, `test_macro.py`, `test_out.txt`, `verify_throttle.py`) and prune the 3 already-merged worktrees (`audit-followups`, `audit-p0-fixes`, `proxy-db-hardening`), leaving unmerged `feat/receipts-v1` and `public-proof` intact.

## Mechanical Acceptance Criteria
1. WHEN `agent_pre_tool_gate.py` evaluates a shell command redirecting output (`>`, `>>`, `&>`) or writing via `tee`, `cp`, `mv`, `touch`, `rm`, `truncate`, or `sed -i` to `.env` or a red-line path (e.g. `supabase/migrations/001.sql`, `apps/engine/autoresearch/evaluator.py`), THE SYSTEM SHALL return the same `deny` / `ask` (`block` / `approve` under `--hermes`) decision as `evaluate_file_targets` on `write_file`/`patch`.
2. WHEN `.pi/agents/reviewer.md` and `.agents/reviewer-profiles.json` are checked by `test_wiki_graph_and_fast_hooks.py`, THE SYSTEM SHALL confirm `.pi/agents/reviewer.md` exists with read-only tools and no hardcoded non-session model override, and `.agents/reviewer-profiles.json` lists `auto-go` first for Pi with zero stale model IDs.
3. WHEN `apps/engine/tests/test_architecture_fitness.py::test_zero_new_sleep_calls_in_tests` runs, THE SYSTEM SHALL scan test ASTs across `apps/engine` and fail on any unallowlisted `time.sleep(t)` or `asyncio.sleep(t)` with `t != 0` (ratcheting existing timeout/race tests so no new sleeps enter).
4. WHEN `.pi/mcp.json` and `.mcp.json` are compared by `test_wiki_graph_and_fast_hooks.py`, THE SYSTEM SHALL verify both expose `qmd` and `knowledge-rag`.
5. WHEN root cleanup completes, THE SYSTEM SHALL have zero tracked root scratch files (`debug_import.py`, `test_fix.py`, `test_macro.py`, `test_out.txt`, `verify_throttle.py`) and only unmerged worktrees remaining under `.worktrees/` (plus `main`).

## Failing Reproduction Tests (Red First)
- `apps/engine/tests/test_agent_pre_tool_gate.py`: `echo x > .env` and `echo x > supabase/migrations/001.sql` currently return `allow` instead of `deny`/`ask`.
- `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`: `.pi/agents/reviewer.md` missing and `.pi/mcp.json` missing `knowledge-rag`.
- `apps/engine/tests/test_architecture_fitness.py`: synthetic AST test for `test_zero_new_sleep_calls_in_tests` fails to catch `time.sleep(0.5)` until added.

## Permitted Paths
- Worktree `.worktrees/agentic-setup-cleanup`:
  - `apps/engine/agent_pre_tool_gate.py`, `apps/engine/gate_policies.py`
  - `.pi/agents/reviewer.md` (new), `.agents/reviewer-profiles.json`, `.pi/mcp.json`
  - `apps/engine/tests/test_agent_pre_tool_gate.py`, `apps/engine/tests/test_architecture_fitness.py`, `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`
  - `wiki/entities/agent-pre-tool-gate.md`, `wiki/concepts/mcp-setup.md`
  - Removal of `debug_import.py`, `test_fix.py`, `test_macro.py`, `test_out.txt`, `verify_throttle.py`
- Host worktree cleanup (via `git worktree remove` after confirming clean): `.worktrees/audit-followups`, `.worktrees/audit-p0-fixes`, `.worktrees/proxy-db-hardening`.

## Forbidden Red-Line Paths
- `supabase/migrations/*.sql`, `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, `.github/workflows/*`, dependency manifests (`requirements*.txt`, `package.json`, `pnpm-lock.yaml`).

## Exact Verification Commands
- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_agent_pre_tool_gate.py tests/test_architecture_fitness.py tests/test_wiki_graph_and_fast_hooks.py -q`
- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc --cov-fail-under=70`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
