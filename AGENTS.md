# AGENTS.md

> **PRECEDENCE DIRECTIVE**: Canonical root instructions for Antigravity CLI, Pi, and Hermes (`GEMINI.md` symlinks here). Workflow and safety gates override default assistant behaviors.

## Plan-Gated Worktree Workflow (MANDATORY)

1. **Search First (QMD)**: Query `wiki` via QMD (`qmd` MCP or CLI below) before answering questions or planning edits. When docs and code disagree, trust the code.
2. **Pre-Plan Alignment & Sign-Off**: Never edit code first. For features or fuzzy behavior changes, reply with: 1-sentence goal, **Simplest Acceptable Version** + **Not building** list, and up to 4 product questions with `(Recommended)` defaults; wait before writing `SPEC.md` or code (skip for pure questions or obvious localized fixes). Then present a compact plan (files, invariants, failing TDD test) and wait for approval:
   - **Localized bug fixes**: Short inline chat plan with exact files and failing test.
   - **Multi-file features, DB migrations, API contracts, or trading/risk logic**: Write a `<= 60`-line `specs/<task>/SPEC.md` (put large measurements in `RESEARCH.md`).
3. **Uninterrupted Worktree Execution**: Execute in `.worktrees/<slug>` (`/implement`): Red test -> Green minimal code -> Refactor -> `/verify` + automatic diff-scoped cold reviewer (1 default, max 2 specialized on high-stakes diffs). Only `BLOCKING` blocks `/ship`; `NON-BLOCKING` and `OUT-OF-SCOPE` do not. Cap cold reviews at 2 rounds; on Round 2 `FAIL` or 2-strike check stall, stop and escalate (redesign, model upgrade, or fresh session).
4. **Hold Until `/ship`**: End `/verify` with the 6-line Finish Gate (`Ready to /ship: YES / NO`). Never merge/push to `main` (or push mid-review) until explicit `/ship`. `/ship` logs sanity-checked `OUT-OF-SCOPE` items to `wiki/entities/triage-inbox.md`, keeping `ROADMAP.md` product-focused.

## Minimal-Code Ladder (Ponytail Discipline)

Climb in order before adding abstractions:
1. **Delete or simplify**: Remove dead code, duplicate state, or boolean flag sprawl (`[[concepts/state-machines]]`).
2. **Configure**: Solve via an existing PostgREST query, SQL constraint, Tailwind utility, or JSON config.
3. **Reuse stdlib & repo modules**: Prefer Python/Node stdlib and `packages/*` or `apps/engine/core/*` helpers. Never add dependencies without explicit approval.
4. **Write small vertical slices**: Soft ceiling 400 LOC, hard ceiling 800 LOC, target 100-300 LOC with colocated tests (`foo.py` + `test_foo.py`, `foo.tsx` + `foo.test.tsx`; see `[[concepts/vertical-slice-islands]]`).

## Commands

- Engine tests (4 workers): `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc` (omit `-n 4` for sequential mode)
- Engine lint & format: `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- Web lint, types & build: `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- Web tests: `cd apps/web && pnpm test --maxWorkers=4 --coverage`
- Wiki lint & graph: `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py` (`--fix`, `--affected-by <file>`, `--topic-map`)
- Code hotspots: `./apps/engine/.venv/bin/python3 apps/engine/hotspots.py --since "60 days ago" --top 15`
- Full verification: `./.agents/skills/verify/scripts/verify.sh` (`--fast`, `--engine`, `--web`, `--sequential`)
- Secondary MiniPC deploy: `./docker/archive/deploy_secondary.sh cv-minipc@minipc`

## Universal Invariants

- **Hermetic TDD & Zero Sleep**: Failing test first (`< 100ms`, zero sockets/DNS, zero unmocked sleep; `[[concepts/test-latency-guards]]`). Mock external I/O only.
- **Zero Overclaiming**: Never claim a file was read or check passed unless verified after the final edit; state unchecked items explicitly.
- **Observability**: Log tracebacks with `logger.exception("Context")` in `except` blocks; never swallow exceptions.
- **Targeted Git Staging & Commits**: Stage only task files (`git add path/a path/b`). Blanket staging (`git add .`, `-A`, `-u`, `git commit -a`), `--no-verify`, and `git push --force` are blocked by `apps/engine/agent_pre_tool_gate.py`. Format: `<type>(<scope>): <subject>` (`<= 72` chars) + body (`>= 15` chars) for `feat`, `fix`, `perf`, `refactor`.
- **File-Based Python Execution**: Run `.scratch/<name>.py` via `./apps/engine/.venv/bin/python3` instead of multiline `python3 -c` (`.agents/rules/python-execution.md`).
- **Core Web Vitals**: Enforce p75 `LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1` (`https://web.dev/articles/vitals`) with 3-tier JS loading and layout-matched `Skeleton` states (`[[concepts/core-web-vitals]]`).
- **Live Edge & Replica Parity**: Edits to `free-llm-proxy`, `live-spy-trader`, Nginx, or `supabase/migrations/*.sql` require `./docker/archive/deploy_secondary.sh cv-minipc@minipc` and a `200 OK` PostgREST probe during `/ship`.
- **Rule Budget**: Keep each root/rule `.md` under 20,000 bytes (`wiki_lint.py`).

## Progressive Context & Skills Map

- **Engine rules**: `apps/engine/AGENTS.md` (tool-first agents, local autoresearch, financial/API bounds, PostgREST replica parity)
- **Web & UI rules**: `apps/web/AGENTS.md`, `PRODUCT.md`, and `.agents/rules/design-spec.md` (Matcha & Cedar / Cheddar Voxel UI)
- **Skills (`.agents/skills/`)**: `/grill-me`, `wayfinder`, `/implement`, `/qa`, `/verify`, `/ship`, `qmd-wiki`, `last30days`, `unslop`, `code-hotspots`
- **Config & Wiki**: `packages/config/models.json`, `packages/config/tools.json`, `wiki/index.md` (`wiki_lint.py --topic-map`)

### QMD Search

Prefer the `qmd` MCP server (`mcp__qmd__query` with `lex` first, then `mcp__qmd__get`). Shell fallback under Node 24:
```sh
export NVM_DIR="$HOME/.nvm" && . "$NVM_DIR/nvm.sh" && nvm use 24
qmd search "keywords" -c wiki -n 10
qmd get "entities/engine.md"
```
