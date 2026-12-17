# AGENTS.md

> **PRECEDENCE DIRECTIVE**: Canonical root map for Antigravity CLI, Pi, and Hermes (`GEMINI.md` symlinks here). Repo rules and safety gates override default assistant behavior.

## Repository Map

- `apps/engine/`: Python trading engine, CLI/tasks, autoresearch (`apps/engine/AGENTS.md`).
- `apps/web/` & `packages/ui-design-system/`: Presentation-only Voxel UI (`apps/web/AGENTS.md`).
- `apps/free_llm_proxy/`, `apps/cron-dispatcher/` & `docker/archive/`: MiniPC proxy, cron dispatcher, Nginx replica, deploy scripts.
- `packages/config/`: Canonical `models.json` and `tools.json`.
- `db/migrations/`: PostgreSQL schema, RLS, and PostgREST grants.
- `specs/`: Immutable `<= 60`-line contracts (`SPEC.md`), heavy notes (`RESEARCH.md`), optional ephemeral `PROGRESS.md`.
- `wiki/` & `.agents/skills/`: QMD knowledge graph (`wiki/index.md`) and on-demand skills (`/grill-me`, `wayfinder`, `/implement`, `/qa`, `/verify`, `/ship`, `qmd-wiki`, `last30days`, `unslop`, `code-hotspots`).

## 4-Layer Agent Loop (Plan-Gated Worktree Workflow)

1. **Layer 1 (Learn: context, memory, skills)**: Query `wiki` via QMD first; trust code over docs. Never edit before approval: run Pre-Plan Alignment (1-sentence goal, simplest version + not-building list, up to 4 `(Recommended)` questions) for features/fuzzy behavior, then present a plan or `<= 60`-line `specs/<slug>/SPEC.md` (`RESEARCH.md` for heavy dumps). Log long/stalled runs in optional `specs/<slug>/PROGRESS.md` (`Done`/`Failed`/`Next`).
2. **Layer 2 (Guard: deterministic TDD & Minimal-Code Ladder)**: Code in `.worktrees/<slug>` (`/implement`): Red failing test (`< 100ms`, zero sockets/DNS/sleep; `[[concepts/test-latency-guards]]`) -> Green -> Refactor. Ladder: delete/simplify (`[[concepts/state-machines]]`) -> configure -> reuse stdlib/`packages/*`/`apps/engine/core/*` (no unapproved deps) -> small vertical slices (400/800 LOC; `[[concepts/vertical-slice-islands]]`). Lock blind spots into skills/hooks + regression tests, not `AGENTS.md` bloat.
3. **Layer 3 (Review: cold critique & multimodal QA)**: Run `/verify` + diff-scoped cold reviewer (1 default, max 2 high-stakes) and `/qa` screenshot review on UI changes. Fix `BLOCKING` only; cap at 2 rounds and escalate on Round 2 `FAIL` or 2-strike stall (redesign, stronger model, or fresh session). Hold until explicit `/ship` (`Ready to /ship: YES / NO`); `/ship` logs `OUT-OF-SCOPE` to `wiki/entities/triage-inbox.md`.
4. **Layer 4 (Score: behavioral trace evals)**: Score session traces with `apps/engine/agent_trace_eval.py` when editing prompts, skills, hooks, or models.

**Turn Footer (Always On)**: End planning, coding, review, or deploy replies with `State: <ALIGNING|PLAN_READY|CODING|VERIFYING|BLOCKED|READY_TO_SHIP|SHIPPED>` and `Next: <exact action>` (omit on pure Q&A). `VERIFYING` only while a check runs; green gates with only the user's go-ahead left is `READY_TO_SHIP`, even uncommitted (no commits without asking). Enforced via `.pi/extensions/finish-gate.ts` and `apps/engine/agent_finish_status.py`.

## Commands

- Engine: `cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc` | `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- Web: `pnpm biome check && pnpm --filter web typecheck && pnpm build:web` | `cd apps/web && pnpm test --maxWorkers=4 --coverage`
- Verify & score: `./.agents/skills/verify/scripts/verify.sh` (`--fast`/`--engine`/`--web`/`--hotspots`/`--sequential`) | `./apps/engine/.venv/bin/python3 apps/engine/agent_trace_eval.py --latest 5`
- Wiki, hotspots & deploy: `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py` | `./apps/engine/.venv/bin/python3 apps/engine/hotspots.py --since "60 days ago" --top 15` | `./docker/archive/deploy_secondary.sh cv-minipc@minipc`

## Universal Invariants

- **Observability & Honesty**: Verify claims after the final edit; log tracebacks via `logger.exception("Context")` and never swallow exceptions.
- **Staging, Commits & Python**: Stage task files only; blanket staging, `--no-verify`, `--force`, and multiline `python3 -c` are blocked by `apps/engine/agent_pre_tool_gate.py` and `.agents/rules/python-execution.md`. Use Conventional Commits (`<= 100` chars) + body (`>= 15` chars) for `feat`/`fix`/`perf`/`refactor`.
- **Core Web Vitals & UI**: Enforce p75 `LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1` (`https://web.dev/articles/vitals`), 3-tier JS loading, `Skeleton` states (`[[concepts/core-web-vitals]]`), `PRODUCT.md`, and `.agents/rules/design-spec.md`.
- **Edge & Budget**: Deploy MiniPC (`deploy_secondary.sh`) + `200 OK` PostgREST probe on `/ship` after proxy/trader/Nginx/migration edits. Keep root/rule `.md` files under 20,000 bytes (`wiki_lint.py`).

### QMD Search

Prefer `qmd` MCP (`mcp__qmd__query` with `lex` first, then `mcp__qmd__get`). Shell fallback under Node 24: `nvm use 24 && qmd search "keywords" -c wiki -n 10` (see `.agents/skills/qmd-wiki/SKILL.md`).
