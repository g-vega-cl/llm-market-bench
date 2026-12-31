# AGENTS.md

Root rules (`GEMINI.md` symlinks here). Scoped docs: `apps/engine/AGENTS.md`, `apps/web/AGENTS.md`, `PRODUCT.md`, `.agents/rules/design-spec.md`, `.agents/skills/`, `wiki/index.md`.

## Commands

- Verify: `./.agents/skills/verify/scripts/verify.sh` (`--fast`/`--engine`/`--web`) | `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
- Ship preflight: `./apps/engine/.venv/bin/python3 scripts/ship_preflight.py` (selects verify tier + MiniPC edge deploy)
- Scoped tests: `apps/engine/` uses `./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc`; `apps/web/` uses `pnpm test --maxWorkers=4`.

## Invariants

- **Act first**: Execute clear tasks directly. Ask only before destructive actions or real behavioral forks. Stop after 2 failed fixes on the same error.
- **Verify honestly**: Re-run checks after final edits. Never claim green on skipped or timed-out checks.
- **Worktrees**: Use `.worktrees/<slug>` for multi-file edits (git/hook safety is enforced by `apps/engine/agent_pre_tool_gate.py`).
- **Concise replies**: Answer or act on line 1, target `<= 10` lines (cap lists at 5; break cap if asked to explain). Outside Forma Act-First, end work turns with `State: <ALIGNING|PLAN_READY|CODING|VERIFYING|BLOCKED|READY_TO_SHIP|SHIPPED>` and `Next: <exact action>` (omit on pure Q&A).

### QMD Search

Query `wiki` via `qmd` MCP (`lex` then `get`); fallback: `nvm use 24 && qmd search "keywords" -c wiki -n 10`.
