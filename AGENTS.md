# AGENTS.md

Root rules (`GEMINI.md` symlinks here). Scoped docs: `apps/engine/AGENTS.md`, `apps/web/AGENTS.md`, `PRODUCT.md`, `.agents/rules/design-spec.md`, `.agents/skills/`, `wiki/index.md`.

## Commands

- Engine: `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc` | `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- Web: `pnpm biome check && pnpm --filter web typecheck && pnpm build:web` | `cd apps/web && pnpm test --maxWorkers=4 --coverage`
- Gates: `./.agents/skills/verify/scripts/verify.sh` (`--fast`/`--engine`/`--web`) | `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py` | `./apps/engine/.venv/bin/python3 scripts/ship_preflight.py`
- Edge: `./docker/archive/deploy_secondary.sh cv-minipc@minipc`

## Invariants

- **Act first**: Execute clear tasks directly. Ask only before destructive actions or real behavioral forks. Stop after 2 failed fixes on the same error.
- **Verify honestly**: Re-run checks after final edits. Log tracebacks with `logger.exception("Context")`; never swallow exceptions.
- **Git & safety**: Use `.worktrees/<slug>` for multi-file edits. Stage task files only; never commit, push, or bypass hooks without approval (`apps/engine/agent_pre_tool_gate.py`).
- **Edge parity**: After migrations, proxy, trader, or Nginx edits, deploy MiniPC (`deploy_secondary.sh`) and verify `200 OK` from PostgREST on `/ship`.
- **Concise replies**: Answer or act on line 1, target `<= 10` lines (cap lists at 5; break cap if asked to explain). End work turns with `State: <ALIGNING|PLAN_READY|CODING|VERIFYING|BLOCKED|READY_TO_SHIP|SHIPPED>` and `Next: <exact action>` (omit on pure Q&A).

### QMD Search

Query `wiki` first via `qmd` MCP (`lex` then `get`). Fallback under Node 24: `nvm use 24 && qmd search "keywords" -c wiki -n 10`.
