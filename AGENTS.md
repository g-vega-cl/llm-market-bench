# AGENTS.md

> **PRECEDENCE DIRECTIVE**: Canonical root instructions for Antigravity CLI, Pi, and Hermes (`GEMINI.md` symlinks here). Workflow and safety gates override default assistant behaviors.

## Plan-Gated Worktree Workflow (MANDATORY)

1. **Search First (QMD)**: Query the compiled wiki via QMD (`qmd` MCP or CLI below) before answering project questions or planning edits. When docs and code disagree, trust the code.
2. **Plan-Gated Sign-Off**: Never jump straight into editing code. Present a compact plan naming exact files, invariants, and the failing reproduction test, then wait for explicit user approval on CLI or Telegram:
   - **Localized bug fixes**: Short inline chat plan with exact files and failing test.
   - **Multi-file features, DB migrations, API contracts, or trading/risk logic**: Write a 1-page `specs/<task>/SPEC.md` (mechanical criteria, permitted paths, verification commands). If exploring `>5` files or unfamiliar systems, optionally write `specs/<task>/RESEARCH.md` first and start a clean planning session from it.
3. **Uninterrupted Worktree Execution**: After approval, execute end-to-end in `.worktrees/<slug>` (`/implement`): Red test -> Green minimal code -> Refactor -> `/verify` + cold reviewer. On a 2-strike check stall or 2 failed corrections (trajectory poisoning), revert, save findings to `SPEC.md` or `.scratch/`, and start a fresh session.
4. **Hold Until `/ship`**: Leave verified worktree branches ready and report completion. Never merge/push to `main` or trigger production deploys until explicit `/ship` or PR merge. Pause mid-run only on unapproved Red-Line events (DB migrations, protected evaluator edits, missing credentials, or a 2-round verification stall).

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

- **Hermetic TDD & Zero Sleep**: Write a failing test first (`< 100ms`, zero sockets/DNS, zero unmocked sleep for deterministic 4-way CI; `[[concepts/test-latency-guards]]`). Mock external I/O only.
- **Zero Overclaiming**: Never claim a file was read or check passed unless verified after the final edit; state unchecked items explicitly.
- **Observability**: Log tracebacks with `logger.exception("Context")` in `except` blocks; never swallow exceptions.
- **Targeted Git Staging & Commits**: Stage only task files (`git add path/a path/b`). Blanket staging (`git add .`, `-A`, `-u`, `git commit -a`), `--no-verify`, and `git push --force` are blocked by `apps/engine/agent_pre_tool_gate.py`. Format: `<type>(<scope>): <subject>` (`<= 72` chars) plus body (`>= 15` chars) for `feat`, `fix`, `perf`, `refactor`.
- **File-Based Python Execution**: Run `.scratch/<name>.py` via `./apps/engine/.venv/bin/python3` instead of multiline `python3 -c` (shell quoting breaks tool-gate parsing; `.agents/rules/python-execution.md`).
- **Core Web Vitals**: Enforce p75 `LCP <= 2.5s`, `INP <= 200ms`, and `CLS <= 0.1` (`https://web.dev/articles/vitals`) with 3-tier JS loading and layout-matched `Skeleton` states (`[[concepts/core-web-vitals]]`).
- **Live Edge & Replica Parity**: Edits to `free-llm-proxy`, `live-spy-trader`, Nginx configs, or `supabase/migrations/*.sql` require `./docker/archive/deploy_secondary.sh cv-minipc@minipc` and a `200 OK` PostgREST probe during `/ship`.
- **Rule Budget**: Keep root and `.agents/rules/*.md` under 20,000 bytes to keep instruction context tight (`wiki_lint.py`).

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
