# Agentic Setup v3 (Red-Line SSOT, RPI Reset, Adversarial Probes & Hygiene)

## Objective

Close the remaining harness governance, context-reset, adversarial-testing, and config-hygiene gaps identified in `/grill-me` without adding runtime bloat.

## Scope & Permitted Paths

- `specs/agentic-setup-v3/SPEC.md`
- `apps/engine/gate_policies.py` (Red-Line)
- `apps/engine/tests/test_agent_pre_tool_gate.py`
- `apps/engine/tests/test_wiki_graph_and_fast_hooks.py`
- `.agents/skills/verify/scripts/verify.sh` (Red-Line after change)
- `.github/workflows/ci.yml` (Red-Line)
- `AGENTS.md`
- `.agents/skills/verify/SKILL.md`
- `.mcp.json`, `.pi/mcp.json`, `/home/cv/.hermes/config.yaml` (host config)
- `wiki/entities/verify-skill.md`, `wiki/entities/agent-pre-tool-gate.md`, `wiki/concepts/agentic-worktree-spine.md`

## Deliverables & Acceptance Criteria

1. **Red-Line SSOT & shell hardening (`apps/engine/gate_policies.py`, `verify.sh`, `ci.yml`)**
   - Add `.agents/skills/verify/scripts/verify.sh` and `.husky/pre-commit` to `REDLINE_EXACT_SUFFIXES`.
   - Expose a stdlib-only CLI entrypoint on `apps/engine/gate_policies.py` (e.g., `--check-files` reading paths from stdin) so both `.agents/skills/verify/scripts/verify.sh` and `.github/workflows/ci.yml` delegate Red-Line matching to `gate_policies.py` instead of duplicating path lists.
   - Extend `extract_shell_write_targets` in `apps/engine/gate_policies.py` to cover `ln` (link target) and `dd of=<path>`, keeping single-line `python3 -c` allowed.
   - Failing-first tests in `test_agent_pre_tool_gate.py` and `test_wiki_graph_and_fast_hooks.py` prove: (a) `verify.sh` and `.husky/pre-commit` trigger `ask`, (b) `ln -sfn x apps/engine/gate_policies.py` and `dd if=/dev/zero of=.env` trigger `ask`/`deny`, (c) `verify.sh` and `ci.yml` invoke `gate_policies.py` rather than hardcoding path lists.

2. **RPI `RESEARCH.md` & 2-strike trajectory reset (`AGENTS.md`)**
   - Document optional `specs/<task>/RESEARCH.md` in `AGENTS.md` for exploration spanning `> 5` files or unfamiliar systems before writing `SPEC.md`.
   - Add an explicit 2-strike trajectory-poisoning reset rule in `AGENTS.md` (persist findings/state to `SPEC.md` or `.scratch/` and start a fresh session after 2 failed correction rounds).
   - Keep `AGENTS.md` under the 20,000-byte rule budget (`wiki_lint.py`).

3. **Throwaway adversarial test pass (`.agents/skills/verify/SKILL.md`)**
   - Add a throwaway adversarial probe step to Tier 7 in `.agents/skills/verify/SKILL.md`: when changes touch trading, risk, API, migrations, or safety-gate files, run temporary edge-case/fault-injection probes in `.scratch/` from `SPEC.md` + `git diff`, report any findings, and delete the `.scratch/` probe before commit.

4. **Hygiene fixes & wiki sync**
   - Pin `@upstash/context7-mcp@4.9.3` across `.mcp.json`, `.pi/mcp.json`, and `/home/cv/.hermes/config.yaml`.
   - Update `wiki/entities/verify-skill.md` Tier 1 Ruff rules to include `C901, DTZ, S*`, and sync `wiki/entities/agent-pre-tool-gate.md` and `wiki/concepts/agentic-worktree-spine.md`.

## Verification Commands

```sh
cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_agent_pre_tool_gate.py tests/test_agentic_context_layout.py tests/test_verify_skill.py tests/test_wiki_graph_and_fast_hooks.py tests/test_wiki_consistency.py
./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/
./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py
ALLOW_REDLINE_EDIT=1 ./.agents/skills/verify/scripts/verify.sh --fast
```
