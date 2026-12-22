# AGENTS.md

> Canonical root rules for Antigravity CLI, Pi, and Hermes (`GEMINI.md` symlinks here). Repo rules and safety gates override default assistant behavior.

## Scoped Context

- Domain rules: `apps/engine/AGENTS.md` (backend, `packages/config/` tools/models) and `apps/web/AGENTS.md` (presentation-only Voxel UI).
- Memory & procedures: `wiki/index.md` (QMD knowledge graph), `.agents/skills/` (on-demand workflows), and `specs/<slug>/` (`<= 60`-line `SPEC.md`, `RESEARCH.md`, ephemeral `PROGRESS.md`).

## 4-Layer Agent Loop (Plan-Gated Worktree Workflow)

1. **Layer 1 (Learn: context, memory, skills)**: Query `wiki` via QMD first; trust code over docs. Every feature needs `Goal:` / `Done when:` / `Invariants:` / `Not doing:` (`.agents/rules/communication.md`); grill in numbered text and stop if missing or unmeasurable. Lock `Permitted Paths`, failing test, and `<= 60`-line `specs/<slug>/SPEC.md` (`RESEARCH.md` for dumps) by default (mandatory for cheap implementers/DeepSeek); open steps only when Gemini Neon plans and codes optimization/research. Track stalls in `PROGRESS.md`.
2. **Layer 2 (Guard: deterministic TDD & Minimal-Code Ladder)**: Code in `.worktrees/<slug>` (`/implement`): Red failing test (`< 100ms`, zero sockets/DNS/sleep; `[[concepts/test-latency-guards]]`) -> Green -> Refactor. Slices `<= 3` files, narrow outputs; stop after 2 failed fixes on one error (`PROGRESS.md` + escalate). Ladder: delete/simplify (`[[concepts/state-machines]]`) -> configure -> reuse stdlib/`packages/*`/`apps/engine/core/*` -> vertical slices (400/800 LOC; `[[concepts/vertical-slice-islands]]`). Lock blind spots into skills/hooks + tests, not `AGENTS.md`.
3. **Layer 3 (Review: cold critique & multimodal QA)**: Risk-tier checks: small edits (`<= 2` non-risky prod files/docs) run targeted tests + scoped `verify.sh` (no 3-worker swarm unless asked); risky diffs (`> 2` prod files, `execution/`, `trading/`, `db/migrations/`, `apps/web/src/routes/`, Red-Line) run full `/verify` + cold reviewer (1 default, max 2 high-stakes). UI diffs use 2-pass `/qa` (build + PNGs -> critique + polish). Verify `BLOCKING` items against `file:line`/repro before fixing or pushing back. Cap at 2 rounds; escalate on Round 2 `FAIL` or 2-strike stall (redesign, stronger model, or fresh session). Hold until `/ship` (`Ready to /ship: YES / NO`); `/ship` logs `OUT-OF-SCOPE` to `wiki/entities/triage-inbox.md`.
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
