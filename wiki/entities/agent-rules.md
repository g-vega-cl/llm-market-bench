---
tags: [agent, rules, mandates, workflow]
category: entity
---

# Agent Rules and Instructions

The canonical source of truth for agent behavior, instructions, and operational commands is `AGENTS.md` at the repository root (`GEMINI.md` symlinks to `AGENTS.md` for backward compatibility). Antigravity CLI, Pi, Hermes, and Grok share this 4-layer progressive context architecture (`[[concepts/agentic-worktree-spine]]`), paired with `apps/engine/AGENTS.md`, `apps/web/AGENTS.md`, `PRODUCT.md`, `.agents/rules/communication.md`, and `.agents/rules/design-spec.md`.

## Role and Authority

Root `AGENTS.md` (`GEMINI.md` symlinks to it) is injected into agent context at session start. Its mandates take precedence over default system prompts. When instructions conflict, trust the code and repository-root `AGENTS.md`.

### Precedence Hierarchy

1. **`AGENTS.md` (and `apps/engine/AGENTS.md` / `apps/web/AGENTS.md`)** takes precedence over general assistant defaults and external docs.
2. **Wiki `SCHEMA.md` and `index.md`** govern documentation conventions.
3. **Repository code** takes precedence over general framework assumptions.

## Context Hygiene, Progressive Disclosure & Rule Size Budget

Empirical research on repository context files (including the 2026 ETH Zurich evaluation of `AGENTS.md` / `CLAUDE.md` and Anthropic's context-hygiene practices) demonstrates that bloated root instruction files increase reasoning token overhead by 20%+ and dilute model attention when irrelevant domain rules are injected into every turn. Furthermore, Antigravity enforces a hard **24,000-byte per-file cap** on rule files, truncating any content past 24 KB.

To prevent silent truncation and minimize per-turn context noise, repository instructions are organized into four layers (`[[concepts/agentic-worktree-spine]]`):

1. **Layer 1 (Learn): Lean Root Map (`AGENTS.md` and `GEMINI.md` symlink, `<= 5,000` bytes; hard budget `< 20,000` bytes), On-Disk Memory & Skills**:
   - Contains scoped context pointers, the 4-layer agent loop (Learn, Guard, Review, Score), core commands, universal invariants, and `qmd` search instructions.
   - Multi-session or stalled runs track live state in optional ephemeral `specs/<slug>/PROGRESS.md` (`Done` / `Failed Attempts` / `Next`) while keeping `specs/<slug>/SPEC.md` immutable (`<= 60` lines); `/ship` folds durable lessons into skills, regression tests, or `wiki/` before deleting `PROGRESS.md`.
   - Enforced by `validate_agent_rules_budget` in `apps/engine/wiki_lint.py` and tested in `apps/engine/tests/test_wiki_consistency.py` and `apps/engine/tests/test_agentic_context_layout.py`.
2. **Layer 2 (Guard): Scoped Domain Rules, Deterministic Hooks & Blind-Spot Compounding**:
   - Subdirectory `AGENTS.md` files (`apps/engine/AGENTS.md`, `apps/web/AGENTS.md`) load progressively alongside `PRODUCT.md`, `.agents/rules/communication.md` (3-line Goal Card and `<= 10`-line scannable layout, see [[concepts/goal-card-communication]]), `.agents/rules/design-spec.md` (`globs: "**/*.tsx, **/*.ts, **/*.css"`), and `.agents/rules/python-execution.md` (`globs: "**/*.py"`).
   - Hard boundaries are enforced programmatically via fail-closed `PreToolUse` / `tool_call` shims (`.agents/hooks.json`, `.grok/hooks/pre-tool-gate.json`, `.pi/extensions/bench-gate.ts`, `.pi/extensions/finish-gate.ts`, `apps/engine/agent_pre_tool_gate.py`, and `apps/engine/agent_finish_status.py`) rather than prose alone.
   - When the loop hits a repeatable blind spot, agents update the relevant skill or hook and lock in a regression test instead of bloating `AGENTS.md`.
3. **Layer 3 (Review): Unified Procedural Skills, Cold Critique & Multimodal QA (`.agents/skills/*/SKILL.md` & `.pi/skills/*`)**:
   - Loaded on demand for `/grill-me`, `/implement`, `/qa`, `/verify`, `/ship`, `wayfinder`, `qmd-wiki`, `last30days`, `unslop`, and `code-hotspots`.
   - `/qa` captures `360x800` and `1280x900` PNG screenshots into `.scratch/qa/`, inspects them visually via `read_file`, feeds visual defects back into the 2-round fix loop, and hands screenshots to the Tier 7 cold reviewer (`.pi/agents/reviewer.md`) on new routes or layout refactors.
4. **Layer 4 (Score): Hermetic Behavioral Trace Evaluations (`apps/engine/agent_trace_eval.py`)**:
   - Fast `pytest`-style behavioral evaluator (`apps/engine/tests/test_agent_trace_evals.py`) that scores Antigravity, Pi, and Hermes JSONL session traces across 7 workflow checks (`qmd_search_before_edit`, `plan_before_edit`, `tests_after_last_edit`, `cold_reviewer_before_ready` — risk-tiered so localized `<= 2`-file non-high-risk diffs mark `N/A` unless a prior review became stale — `turn_footer_present`, `zero_forbidden_commands`, and `qa_screenshots_on_web_edit`) to catch silent regressions when modifying prompts, skills, hooks, or models.
   - `apps/engine/agent_pre_tool_gate.py` deterministically denies blanket git staging, `--no-verify`, `git push --force`, multiline inline `python3 -c` execution, and direct shell dumps of `.env` files before commands execute (`apps/engine/tests/test_agent_pre_tool_gate.py`).
   - `apps/engine/agent_finish_status.py` and `.pi/extensions/finish-gate.ts` enforce the 2-line `State:` / `Next:` turn footer and veto false `READY_TO_SHIP` claims on dirty or unverified branches (`apps/engine/tests/test_agent_finish_status.py`).

## Core Mandates Summary

The operational requirements live across `AGENTS.md`, `apps/engine/AGENTS.md`, and `apps/web/AGENTS.md`. Key principles link directly to deeper wiki concepts:

1. **Search First (QMD)**: Query the wiki using `qmd` before writing code or answering design questions.
2. **Plan First**: Present visual terminal plans (`[[concepts/visual-planning]]`) and wait for explicit approval before changing code.
3. **TDD First**: Every plan requires a reproduction test first (`[[concepts/agent-workflow]]`). Tests must be hermetic (zero outbound network, zero artificial sleep) and **high-signal**: focus on pure logic, parsers, financial math, state reducers, and API/schema contracts. Never mock the module under test or child page components just to satisfy coverage; mock only external I/O boundaries. Avoid brittle CSS/layout assertions and heavy integration tests — `tsc --noEmit`, Biome, and the existing static design/hydration audits cover those surfaces (`[[concepts/test-coverage]]`).
4. **Code is Truth**: Validate claims against working code.
5. **Observability**: Use structured tracebacks over opaque error strings (`[[concepts/observability-standard]]`).
6. **Hotspot Awareness**: Inspect churn forensics before modifying high-risk files (`[[concepts/code-hotspots]]`).
7. **API Integration Sanity**: Enforce strict HTTP error handling and realistic financial values.
8. **Tool-First, Agency-Driven Architecture**: Expose callable tools rather than injecting massive context tables (`[[concepts/tool-first-agency]]`).
9. **Zero Compute on Frontend**: Pre-materialize all heavy calculations in background pipelines (`[[concepts/zero-frontend-compute]]`).
10. **Vertical Slice Islands & File Size Ceiling**: 400 LOC soft ceiling, 800 LOC hard limit, colocated tests (`[[concepts/vertical-slice-islands]]`).
11. **Design System & UI Consistency**: Strict primitive consumption from `@llm-market-bench/ui-design-system` with zero arbitrary utility escapes. **CSS-first architecture (avoid JS for design)**: all 1D and 2D layouts use declarative CSS Grid and Flexbox (`grid`, `flex`, `flex-wrap`, `items-stretch`); never use JavaScript (`window.innerWidth`, `matchMedia`, `ResizeObserver`) to compute column counts, dimensions, or responsive stacking modes, and never pass layout, typography, or color values through inline `style={{ ... }}` objects (only continuous dynamic data percentages, such as progress-bar fills, are permitted). **Tailwind-first, zero custom layout CSS**: express sizing, spacing, flex/grid flow, and viewport framing exclusively with standard Tailwind utilities (`min-h-svh`, `flex-1`, `min-h-80`, `grid`, `gap-*`) or explicit design-system props (`SceneStage` `viewport`/`padding`, `PageLayout` `withPadding`); never add custom layout/sizing classes, spacing overrides, `--nav-height` CSS math (`calc(100*vh - ...)`), or dynamic viewport units (`dvh`/`dvb`/`dvi`/`dvmin`/`dvmax`) to `.css` files — stylesheets are strictly for `@theme` tokens, `.voxel-*` bevel borders, multi-stop `.scene-atmosphere-*` gradients, and `@keyframes` animations (enforced by `apps/web/src/test/page-surface-conventions.test.tsx`). **Zero floating tooltips or popovers**: never use floating tooltips, SVG `<title>` hovers, or popovers — secondary telemetry renders in-flow inside recessed `.voxel-trough` slots (`[[concepts/in-flow-inspection]]`). **Data-driven tables (numeric alignment & semantic row states)**: numeric columns (prices, returns, shares, ratios, percentages, counts, PnL, timestamps) and their matching `TableHead` cells must be right-aligned (`align="right"` or `numeric`) using `tabular-nums font-mono`; text and identity columns (company names, tickers, model handles, prompt names) stay left-aligned with `truncate`/`min-w-0`; bounded categorical states (direction, status, conviction) render as `Badge` primitives; inactive/halted/archived rows carry `isInactive` to mute them and disable hover elevation; truncated-cell clarification happens by click-to-inspect in an in-flow `.voxel-trough` bar or drawer, never a floating tooltip. **Secondary UI query settlement gating**: secondary action buttons and volatile derived badges must never flash during in-flight fetches, `keepPreviousData` refetches, or React transitions — gate them with `isQuerySettled(queries, isTransitionPending)` (`[[concepts/cumulative-layout-shift]]`). The single high-contrast dark theme is **Matcha & Cedar / Cheddar Voxel** — sharp `rounded-none` voxel geometry, 2px directional bevels, and recessed `.voxel-trough` slots (`[[entities/design-system]]`).
12. **File-Based Python Execution (Zero Inline `-c`)**: Never run multiline Python via `-c` (blocked by `.agents/hooks.json`). Write temporary scripts to conversation scratch or `.scratch/<name>.py` and run via `./apps/engine/.venv/bin/python3 <script.py>` (`.agents/rules/python-execution.md`).
13. **Fluent Layout & Overflow Prevention**: Zero explicit viewport media query breakpoints (`sm:`, `md:`, `lg:`) or hardcoded pixel widths. Use `flex-wrap`, `repeat(auto-fit, minmax(...))`, relative `rem` tokens (`basis-72`, `basis-96`), `min-w-0`, and `whitespace-pre-wrap break-words` on `<pre>` (`[[concepts/fluent-responsive-design]]`).
14. **Workflow Consolidation & Piggybacking**: Piggyback periodic CI tasks onto established scheduled workflows rather than creating standalone workflow files (`[[concepts/workflow-consolidation]]`).
15. **Hermetic Local Autoresearch (Strata deprecated)**: Strata is deprecated; active inference runs on `auto-go` / free proxy, while `apps/engine/autoresearch/evaluator.py` and `apps/engine/local_autoresearch/single_prompt_ratchet.py` remain protected Red-Line files (`[[entities/local-autoresearch]]`).
16. **Avoid New Dependencies**: Do not add new packages, dev dependencies, test runners, or lockfile changes without explicit user approval; prefer the standard library and tooling already in the repo.
17. **Targeted Git Staging & Multi-Agent Isolation**: Never blanket-stage; stage only the files touched by the active task (`[[entities/agent-rules]]`).
18. **Live Edge & Server Deployment Mandate (Build Implies Run)**: Committing or syncing files is not completion — edge services must be deployed, launched, and health-verified (`[[entities/secondary-minipc-edge]]`).
19. **Core Web Vitals & Tiered JS Loading**: Follow `https://web.dev/articles/vitals` p75 targets (`LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1`), keep Tier 1–2 initial JS lean while deferring Tier 3 modules, and respect Benchify's Voxel guardrails (`[[concepts/core-web-vitals]]`).

## Design Specification (Canonical)

The complete web design specification — CSS-first layout, Tailwind-first layout (zero custom layout CSS), fluent responsive design, parent-owns-spacing, the 3-combination typography budget, Voxel geometry and palette tokens, information-density budgets, CLS prevention, overflow/text-wrapping rules, the zero-floating-tooltip in-flow inspection rule, and the data-driven table rules (numeric `tabular-nums font-mono` right-alignment, `Badge` categorical states, `isInactive` row semantics) — is codified in `.agents/rules/design-spec.md`. That file is the single source of truth for `apps/web` and `@llm-market-bench/ui-design-system` styling, and it supersedes the former standalone CSS-overflow rule file. Section 11 of that spec covers data-driven tables; section 10 covers in-flow inspection; section 9 covers text-row wrapping. Related wiki concepts: [[concepts/fluent-responsive-design]], [[concepts/in-flow-inspection]], [[concepts/cumulative-layout-shift]], [[entities/design-system]].

## Zero Floating Tooltips & Popovers

Section 10 of `.agents/rules/design-spec.md` bans floating tooltips, poppers, popovers, HTML `title` attributes, and SVG `<title>` hovers across the web app and design system. Floating elements obscure adjacent time-series or market data, cause visual jitter and layout flicker, fail on touch/mobile devices, and violate WCAG keyboard accessibility standards.

- **Mandatory pattern**: secondary telemetry, details, and point inspections render in-flow inside a dedicated recessed `.voxel-trough` slot, a contextual inspector bar, or a bottom drawer.
- **Keyboard operability**: interactive markers and data points carry `tabindex="0"`, `role="button"`, an `aria-label`, and `Enter`/`Space` handlers, and toggle the trough slot by click selection.
- **Design-time precedence**: agents must verify UI proposals against `.agents/rules/design-spec.md` before suggesting interaction models in `/plan` or `/grill-me`. Never propose banned UI patterns (tooltips, modals, accordions) during feature design or user interviews, and never treat legacy code snippets or external library conventions as design canon without cross-checking the spec.

See [[concepts/in-flow-inspection]] for the full rationale and implementation pattern.

## Data-Driven Tables (MANDATORY)

Section 11 of `.agents/rules/design-spec.md` codifies table semantics for pooled financial data:

1. **Numeric right-alignment** — prices, returns, percentages, PnL, shares, counts, ratios, and dates/timestamps use `align="right"` or `numeric` on both `TableCell` and the matching `TableHead`, plus `tabular-nums font-mono` so digits align place-by-place across stacked rows. Never leave a header left-aligned over right-aligned figures.
2. **Text left-alignment** — company names, tickers, model handles, descriptions, and prompt names stay left-aligned, with `truncate`/`break-words` and `min-w-0` protecting table breathing room.
3. **Bounded categorical states as `Badge`** — enumerations such as trade direction (`BUY`/`SELL`), status (`ACTIVE`/`HALTED`/`CLOSED`), and conviction (`HIGH`/`MED`/`LOW`) render as structured badge primitives, never raw unstyled strings.
4. **Semantic row states (`isInactive`)** — halted, archived, or disabled rows carry `isInactive` on `TableRow` (`opacity-60 text-voxel-muted bg-voxel-trough/30`), disabling hover highlight and de-emphasizing stale data relative to active rows.
5. **In-flow cell clarification** — truncated text, shorthand tickers, and compound formulas are clarified by click-to-inspect in a recessed `.voxel-trough` bar or drawer below the table, never via floating hover tooltips or HTML `title` attributes.

## Secondary UI Query Settlement Gating (MANDATORY)

Section 5 of the CLS rules in `.agents/rules/design-spec.md` (and the matching `GEMINI.md` mandate) requires that secondary UI never flashes while data is in motion:

- **What is gated** — secondary action buttons (e.g. `Reset to Top 5`, `Reset Crosshair`) and volatile derived badges (e.g. per-portfolio daily percentage moves).
- **When** — during in-flight fetches, `keepPreviousData` background refetches, and React transition states.
- **How** — call `isQuerySettled(queries, isTransitionPending)` from `apps/web/src/lib/query-client.tsx` and render the secondary element only when it returns `true`.
- **What must NOT be gated** — primary chart and container chrome stay stably mounted so the gating itself never introduces layout shift.

tsx
const isQueriesSettled = isQuerySettled([listQuery, comparisonQuery]);
const isChartSettled = isQueriesSettled && !isPending;


See [[concepts/cumulative-layout-shift]] for the CLS rationale and [[concepts/tanstack-query]] for the helper's full semantics.

## Git Staging & Commit Protocol (MANDATORY)

### Targeted Staging Only (Multi-Agent Safety)

- **Explicit File Staging**: Agents MUST only stage the exact files modified or created for their specific task (e.g. `git add path/to/file1.py path/to/file2.ts`).
- **Zero Blanket Staging**: Running `git add -A`, `git add .`, `git add -u`, or `git commit -a` / `git commit -am` is **STRICTLY PROHIBITED**.
- **Multi-Agent Isolation**: Multiple agents and human developers often work concurrently on the same branch. Blanket staging captures incomplete changes from sibling sessions, pollutes commit scopes, and causes pre-commit hooks to fail on unrelated dirty files.
- **Pre-Commit Verification**: Before committing, always check `git status --short` or `git diff --cached --stat` to confirm that only task-relevant changes are staged.

### Commit Message Validation

All commit messages are strictly validated by `.husky/commit-msg` via `apps/engine/commit_msg_lint.py`. Commits must follow Conventional Commits formatting; `feat`, `fix`, `perf`, and `refactor` commits must include a descriptive body explaining context and reasoning so the git log serves as a clear historical record (`[[entities/commit-msg-lint]]`).

## Live Edge & Server Deployment Mandate (Build Implies Run)

Whenever an agent builds, modifies, or fixes edge server services or configurations for the MiniPC or the primary workstation — including `live-spy-trader`, Nginx reverse proxy routes, `free-llm-proxy`, or database replicas — the work is **not** complete at a git commit or a file synchronization step.

Agents MUST:

1. **Deploy and launch immediately** — run the secondary edge deployment (unsandboxed), which synchronizes files and automatically rebuilds/restarts containers in its `[5/6]` step:
   ```sh
   ssh -o BatchMode=yes cv-minipc@minipc true  # verify Tailscale SSH session; if prompted for check-mode auth, ask user to run `ssh cv-minipc@minipc`
   ./docker/archive/deploy_secondary.sh cv-minipc@minipc
   ```
   
2. **Verify health** — confirm health endpoints respond and inspect container logs after the restart. `deploy_secondary.sh` now enforces this itself: it parses `nginx.secondary.conf` inside the live proxy container before `docker compose up` (`ensure_proxy_config.sh --validate-only`), aborts if the `.promoted` failover sentinel state cannot be determined, and exits non-zero when `http://localhost:3001/rest/v1/` does not return 200 — a replica that is up but not serving reads is a failed deploy, not a warning.
3. **Never leave services dirty** — an unstarted, dirty, or crashed server service is a failed task. The operating assumption is that "people assume it's running when we commit or finish it."

See [[entities/secondary-minipc-edge]] for the edge topology and [[entities/live-agent-trader]] for the trader container that this mandate most frequently covers.

### Database Migrations & Edge Replica Schema Cache Parity (MANDATORY)

Whenever creating, modifying, or executing database migrations (db/migrations/*.sql) or altering table schemas/RPCs, applying the migration to the primary workstation database is **not** the end of the task.

- **Why**: Physical PostgreSQL streaming replication does **not** forward transactional `NOTIFY` events across standby instances, and the standby PostgREST runs with `PGRST_DB_CHANNEL_ENABLED: false`. Because `docker/archive/nginx.secondary.conf` routes all `GET` read queries directly to the local MiniPC PostgREST replica, a stale schema cache silently breaks public read paths with `PGRST205: Could not find table ... in schema cache`.
- **Deploy and reload**: run `./docker/archive/deploy_secondary.sh cv-minipc@minipc`, which synchronizes configs, executes `docker compose restart archive-postgrest` on the replica to force a schema cache reload, and verifies local read health (`curl http://localhost:3001/rest/v1/`).
- **Probe live reads**: execute a read probe against `ARCHIVE_DB_URL` (`https://benchify-archive-db.clvg.uk/rest/v1/<new_or_modified_table>?limit=1`) and confirm `200 OK` with zero `PGRST205` errors before marking work complete.

See [[concepts/hybrid-database-archival]] and [[entities/database]] for the schema-parity failure modes, and [[entities/verify-skill]] for the Tier 4 enforcement.

## Verification Gate

After every code change, lint and targeted tests must pass before work is marked complete. The pre-commit hook is staged-file scoped and blocks commits with lint errors, failing targeted tests, or broken wiki links:

- `ruff check` on changed Python files (`ruff check --fix` / `--unsafe-fixes` to auto-fix)
- `biome check` on changed TS files (`biome check --write` to auto-fix)
- `pnpm --filter web typecheck` whenever web or shared package files are staged
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py` whenever any file in `wiki/` is created or modified
- All backtick code references in wiki markdown must match existing paths on disk

Coverage gates (70% engine, 40% web) and the production web build are **not** part of the pre-commit hook — they run in `.agents/skills/verify/scripts/verify.sh` and `.github/workflows/ci.yml` (`[[concepts/test-coverage]]`, `[[concepts/project-linting]]`). A passing test suite with failing lint is not done.

## One-Time QMD Installation Reference

Requires Node.js >= 22 and <= 25 (`better-sqlite3` does not support Node 26+). When the system default is Node 26+, activate Node 24 via `nvm` first:

```sh
export NVM_DIR="$HOME/.nvm" && . "$NVM_DIR/nvm.sh" && nvm use 24
npm config set allow-scripts=node-llama-cpp,tree-sitter-go,tree-sitter-python,tree-sitter-rust,tree-sitter-typescript,tree-sitter-javascript --location=user
npm install -g @tobilu/qmd
qmd collection add wiki/ --name wiki
qmd embed
```

## Related

- [[concepts/agent-workflow]]
- [[concepts/visual-planning]]
- [[concepts/code-hotspots]]
- [[concepts/vertical-slice-islands]]
- [[concepts/zero-frontend-compute]]
- [[entities/design-system]]
- [[concepts/fluent-responsive-design]]
- [[concepts/in-flow-inspection]]
- [[concepts/cumulative-layout-shift]]
- [[concepts/core-web-vitals]]
- [[concepts/tanstack-query]]
- [[entities/commit-msg-lint]]
- [[concepts/wiki-synchronization]]
- [[entities/secondary-minipc-edge]]
- [[entities/live-agent-trader]]
- [[concepts/hybrid-database-archival]]
- [[entities/self-hosted-web-deployment]]
- [[entities/verify-skill]]
- [[concepts/project-linting]]
- [[concepts/test-coverage]]
