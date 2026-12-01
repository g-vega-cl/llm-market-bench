# SPEC — agentic-setup-hardening

## Prior Art (QMD / Code Checked)
- `wiki/entities/agent-pre-tool-gate.md`, `wiki/index.md`
- `apps/engine/agent_pre_tool_gate.py`, `apps/engine/gate_policies.py`, `.agents/hooks.json`
- `/home/cv/.hermes/hermes-agent/agent/shell_hooks.py`, `/home/cv/.hermes/hermes-agent/tools/file_tools.py`, `/home/cv/.hermes/config.yaml`
- `.husky/pre-commit`, `scripts/install-fedora-agent-units.sh`, `scripts/auto-wiki.sh`, `.github/workflows/ci.yml`

## Objective
Close the remaining multi-harness and local-host gaps across Hermes, Fedora user systemd units, `apps/engine/` static typechecking, cgroup memory handling in git hooks, and main-checkout JS workspace links.

## Mechanical Acceptance Criteria
1. WHEN `agent_pre_tool_gate.py` receives a Hermes `pre_tool_call` payload (`hook_event_name == "pre_tool_call"`) targeting `terminal`, `write_file`, or `patch` (both `replace` `path` and V4A `*** Update/Add/Delete File:` multi-file patches), THE SYSTEM SHALL emit `{"action": "block", "message": ...}` for `deny`, `{"action": "approve", "message": ...}` for `ask`, and `{"action": "allow"}` for `allow`, while keeping existing `{"decision": "allow"|"deny"|"ask"}` output unchanged for Antigravity and Pi.
2. WHEN `/home/cv/.hermes/config.yaml` is loaded by Hermes, THE SYSTEM SHALL register `hooks.pre_tool_call` (`fail_closed: true`, matcher `^(terminal|write_file|patch)$`) pointing at `apps/engine/agent_pre_tool_gate.py`, allowlist it in `/home/cv/.hermes/shell-hooks-allowlist.json` (or `hermes hooks`), and enable `mcp_servers.qmd` matching `.pi/mcp.json`.
3. WHEN `./scripts/install-fedora-agent-units.sh` completes, THE SYSTEM SHALL have `llm-bench-janitor.timer`, `llm-bench-qmd-garden.timer`, and `pi-telegram-bridge.service` installed and active under `systemctl --user`.
4. WHEN `basedpyright` runs against `apps/engine` (starting with `pyrightconfig.json` covering typed guardrail/core/execution scope cleanly with `0` errors), THE SYSTEM SHALL pass locally, in `.husky/pre-commit` (when staged `.py` files match scoped paths), and in `.github/workflows/ci.yml`.
5. WHEN `.husky/pre-commit` runs inside a Hermes worker (`HERMES_HOME` or `HERMES_SESSION_ID` set) or a cgroup with `memory.max < 8 GiB`, THE SYSTEM SHALL automatically switch to sequential single-worker test mode (`IS_SEQUENTIAL=true`, `WEB_WORKERS=1`).
6. WHEN `scripts/auto-wiki.sh` is inspected and `pnpm --filter @llm-market-bench/mcp-knowledge-rag test` runs in the main checkout, THE header SHALL accurately state manual invocation only (no `.husky/pre-commit` claim) AND all `@llm-market-bench/mcp-knowledge-rag` tests SHALL pass after `pnpm install --frozen-lockfile`.

## Failing Reproduction Tests (Red First)
- `apps/engine/tests/test_agent_pre_tool_gate.py`:
  - `test_hermes_pre_tool_call_emits_block_and_approve_dialect`: send `{"hook_event_name": "pre_tool_call", "tool_name": "terminal", "tool_input": {"command": "git add ."}}` and `"cat .env"` -> currently emits `{"decision": "deny"}` instead of `{"action": "block"}`.
  - `test_hermes_patch_v4a_redline_and_dotenv_blocking`: send `{"hook_event_name": "pre_tool_call", "tool_name": "patch", "tool_input": {"mode": "patch", "patch": "*** Begin Patch\n*** Update File: supabase/migrations/001.sql\n..."}}` -> currently returns `"allow"` because `"patch"` is missing from `FILE_TOOL_NAMES` and V4A headers are not parsed.
- `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`:
  - `test_pre_commit_auto_sequential_under_hermes_or_low_memory_cgroup` and `test_auto_wiki_header_does_not_claim_pre_commit`.

## Permitted Paths (requires approval for Red-Line + system changes)
- Repo code (in `.worktrees/agentic-setup-hardening`):
  - `apps/engine/gate_policies.py`, `apps/engine/agent_pre_tool_gate.py`
  - `apps/engine/tests/test_agent_pre_tool_gate.py`, `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`
  - `apps/engine/pyrightconfig.json` (new)
  - `apps/engine/requirements.txt`, `apps/engine/requirements.lock` *(Red-Line dependency approval)*
  - `.agents/hooks.json`, `.husky/pre-commit`, `scripts/auto-wiki.sh`, `.agents/skills/verify/SKILL.md`
  - `.github/workflows/ci.yml` *(Red-Line workflow approval)*
  - `wiki/entities/agent-pre-tool-gate.md`, `wiki/concepts/project-linting.md`
- Host / local environment (outside git):
  - `/home/cv/.hermes/config.yaml`, `/home/cv/.hermes/shell-hooks-allowlist.json`
  - `scripts/install-fedora-agent-units.sh` execution (`systemctl --user`)
  - `pnpm install --frozen-lockfile` in main checkout

## Forbidden Red-Line Paths
- `supabase/migrations/*.sql`, `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, trading/portfolio business logic.

## Exact Verification Commands
- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `cd apps/engine && ./.venv/bin/basedpyright`
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_agent_pre_tool_gate.py tests/test_shell_scanner.py tests/test_wiki_graph_and_fast_hooks.py -q`
- `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc --cov-fail-under=70`
- `pnpm --filter @llm-market-bench/mcp-knowledge-rag test --maxWorkers=4`
- `systemctl --user list-timers --all | grep llm-bench` and `hermes hooks list` (if CLI available)
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
