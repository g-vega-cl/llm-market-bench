# AGENTS.md

Canonical root rules (`GEMINI.md` symlinks here). Repo rules and safety gates override assistant defaults.

## Scoped Context

- Backend & tools: `apps/engine/AGENTS.md`
- Web & UI: `apps/web/AGENTS.md`, `PRODUCT.md`, `.agents/rules/design-spec.md`
- Procedures & memory: `.agents/skills/` (on-demand workflows), `wiki/index.md`

## Commands

- Engine tests & lint: `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc` | `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- Web lint, build & tests: `pnpm biome check && pnpm --filter web typecheck && pnpm build:web` | `cd apps/web && pnpm test --maxWorkers=4 --coverage`
- Verify & wiki lint: `./.agents/skills/verify/scripts/verify.sh` (`--fast`/`--engine`/`--web`) | `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
- MiniPC edge deploy: `./docker/archive/deploy_secondary.sh cv-minipc@minipc`

## Invariants

- **Act first**: Execute clear tasks directly without `Goal Card` or wait-for-go ceremony. Ask only before destructive actions or genuine behavioral ambiguity. Stop and escalate after 2 failed fixes on the same error.
- **Verify honestly**: Re-run checks after the final edit. Log tracebacks with `logger.exception("Context")` and never swallow exceptions.
- **Git & safety**: Use `.worktrees/<slug>` for multi-file work. Stage task files only, never commit, push, or bypass hooks without approval (enforced by `apps/engine/agent_pre_tool_gate.py`).
- **Edge parity**: After migrations, proxy, trader, or Nginx edits, deploy MiniPC (`deploy_secondary.sh`) and verify `200 OK` from PostgREST on `/ship`.
- **Concise replies**: Answer or act on line 1, target `<= 10` lines by default (cap lists at 5; break cap when asked to explain). End work turns with `State: <ALIGNING|PLAN_READY|CODING|VERIFYING|BLOCKED|READY_TO_SHIP|SHIPPED>` and `Next: <exact action>` (omit on pure Q&A).

### QMD Search

Query `wiki` before editing via `qmd` MCP (`mcp__qmd__query` with `lex` first, then `mcp__qmd__get`). Shell fallback under Node 24: `nvm use 24 && qmd search "keywords" -c wiki -n 10`.
