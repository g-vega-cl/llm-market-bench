---
name: verify
description: Run an exhaustive verification protocol after coding to guarantee zero regressions, passing builds, hermetic test isolation, domain financial sanity, and strict architectural compliance.
---

# Code verification protocol

Audit changes through all eight tiers below after every coding round or when invoking `/verify`.

## 1. Quick execution commands

```bash
# Static hygiene & read-only wiki/hotspot checks (use --write-wiki / --fix only with --hotspots or explicit wiki maintenance)
./apps/engine/.venv/bin/ruff check apps/engine/
./apps/engine/.venv/bin/ruff format --check apps/engine/
pnpm biome check
./apps/engine/.venv/bin/python3 apps/engine/hotspots.py --since "60 days ago" --top 15
./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py
qmd update && qmd embed

# Web types & production build
cd apps/web && pnpm run typecheck
cd apps/web && pnpm run build

# Hermetic test suites with coverage (4 workers default; --sequential / 1 worker for low RAM)
cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc
cd apps/engine && ./.venv/bin/python3 -m pytest --cov=. --cov-config=.coveragerc
cd apps/web && pnpm test --maxWorkers=4 --coverage
cd apps/web && pnpm test --maxWorkers=1 --coverage

# Bundled runner
./.agents/skills/verify/scripts/verify.sh              # Full parallel suite (4 workers)
./.agents/skills/verify/scripts/verify.sh --sequential # Strictly 1 worker
./.agents/skills/verify/scripts/verify.sh --fast       # Lint, format, types, wiki
./.agents/skills/verify/scripts/verify.sh --hotspots   # Hotspot forensics & coupling
```

Never run unbounded `pytest -n auto` or unpinned `pnpm test` locally; cap workers at 4 to protect host memory.

---

## 2. Eight verification tiers

Audit every modified file across all eight tiers without skipping any tier.

### Tier 1. Static hygiene, size ceilings, and hotspot forensics

1. **Lint & format**: Zero warnings from Ruff (`E`, `F`, `I`, `UP`, `B`, `SIM`, `C901`) and `pnpm biome check`.
2. **LOC ceilings (`AGENTS.md`)**: Soft ceiling `< 400` LOC (extract vertical sub-modules above 400 LOC); hard ceiling `<= 800` LOC (`test_architecture_fitness.py`, `agentic-fitness.test.ts`).
3. **Colocated tests**: Keep tests next to modified modules (`foo.py` + `test_foo.py`, `Foo.tsx` + `Foo.test.tsx`).
4. **Hotspots & temporal coupling**: Run `apps/engine/hotspots.py`. Keep diffs narrow on `CRITICAL`/`HIGH` fix-ratio files (`> 25%`) and keep coupled companions synchronized (`daily_predictor.py` <-> `test_daily_predictor.py`, `DailyPredictionsPage.tsx` <-> `DailyPredictionsPage.test.tsx`, `core/llm/tools.py` <-> `packages/config/tools.json` <-> `apps/engine/autoresearch/program.md` <-> `test_tools_consistency.py`, `market_data.py` <-> `test_market_data.py`).
5. **Engine import root hygiene**: Production modules inside `apps/engine/` must import relative to `apps/engine` (`from core.`, `from execution.`), never `from apps.engine.`, matching CI `working-directory: apps/engine`. Every engine package requires `__init__.py`.

### Tier 2. Build and type integrity

1. **TypeScript `typecheck` (mandatory for `.ts`/`.tsx`)**: Vitest and Biome strip types without checking assignability. Always run `cd apps/web && pnpm run typecheck` and forbid `any` escapes on external payloads.
2. **Production build**: `cd apps/web && pnpm run build` passes cleanly.
3. **Subprocess & script execution**: Invoke compound shell commands through `bash` or script files. Never run multiline `python3 -c`; write `.scratch/<name>.py` scripts (`.agents/rules/python-execution.md`).
4. **CI workflow secret parity**: When adding env vars or providers in `apps/engine/core/config.py`, inject matching `env:` keys in `.github/workflows/*.yml`.

### Tier 3. Hermetic testing and coverage

1. **Zero network or sleep**: Unit/integration tests run in `< 100ms` with zero live sockets/DNS (`conftest.py`) and zero unmocked sleep (`[[concepts/test-latency-guards]]`). Mock external boundaries (`httpx`, Supabase, FMP, FRED, Alpaca, LLM clients) only.
2. **Clean-env isolation**: Tests pass without ambient secrets (`FMP_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY`).
3. **Coverage floors**: Engine `>= 70%`, Web `>= 40%`.
4. **TDD & `apps/engine` cwd parity**: Include a test that fails without the fix and passes when run directly from `apps/engine`.

### Tier 4. Domain, API, and financial invariants (`apps/engine/AGENTS.md`)

1. **Financial sanity**: Validate non-negative IV, positive spot prices, valid option deltas, non-zero Put/Call ratios, and strict separation between spot VIX and VIX futures ETFs.
2. **API & calendar guards**: Handle HTTP `400`/`401`/`403`/`429` and empty weekend/holiday payloads gracefully. Localize all market schedules to `America/New_York` (never naive `datetime.now()`).
3. **Order safety**: Enforce re-run trade idempotency, FIFO lot matching, and short-sale prevention on exit `SELL` orders.
4. **PostgreSQL & PostgREST schema parity**:
   - Every new table in `supabase/migrations/*.sql` requires `ENABLE ROW LEVEL SECURITY` and explicit `GRANT`s (`apps/engine/tests/test_migration_grants.py`, `[[concepts/supabase-grant-convention]]`, `[[concepts/rls-enforcement-standard]]`).
   - Physical replication to the MiniPC standby (`cv-minipc@minipc`) does not forward `NOTIFY pgrst, 'reload schema'`. After any migration, verify `ssh -o BatchMode=yes cv-minipc@minipc true`, run `./docker/archive/deploy_secondary.sh cv-minipc@minipc` to reload `archive-postgrest`, and confirm `200 OK` (zero `PGRST205`) against `https://benchify-archive-db.clvg.uk/rest/v1/<table>?limit=1`.
   - Verify provisioned `sys-*` system portfolios on `SUPABASE_PROJECT_URL` when adding benchmark tracks.
5. **Tool parity**: Keep `packages/config/tools.json`, `apps/engine/core/llm/tools.py`, `apps/engine/autoresearch/program.md`, and `apps/engine/tests/test_tools_consistency.py` synchronized.

### Tier 5. Architecture, UI/UX, and design system (`apps/web/AGENTS.md`, `.agents/rules/design-spec.md`)

1. **Zero frontend compute**: Materialize joins, math, and aggregations in engine pipelines or SQL views; strip `embedding` columns on read queries (`[[concepts/vector-egress-stripping]]`).
2. **Voxel design system**: Consume `@llm-market-bench/ui-design-system` primitives (`Button`, `Card`, `Badge`, `SectionHeading`, `Table`), zero arbitrary square-bracket escapes (`w-[240px]`), single dark theme, zero floating tooltips/popovers/modals/accordions, zero explicit viewport breakpoints (`sm:`/`md:`/`lg:`), and p75 `LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1` (`[[concepts/core-web-vitals]]`).
3. **Tool-first LLM prompts**: Expose callable tools in `tools.json` rather than dumping raw tables or hardcoding trading heuristics into prompts.

### Tier 6. Observability and error resilience

1. **Traceback preservation**: Log exceptions with `logger.exception("Context")`; never swallow errors with bare `except:` or silent `pass` / `contextlib.suppress(Exception)`.

### Tier 7. Principal / Distinguished Engineer / Technical Fellow critical code and architecture review

Audit counterfactually (`[[concepts/staff-engineer-verification]]`): *"Could this be deleted or configured instead?"*, *"What is the simpler second design?"*, and *"How will this fail at 10x?"*

1. **Mandatory adversarial cold subagent**:
   - Invoke an isolated read-only subagent (`invoke_subagent` `research` on Antigravity, `reviewer` on Pi, `delegate_task` on Hermes; `Role: "Principal / Distinguished Engineer / Technical Fellow Reviewer"`, per `.agents/reviewer-profiles.json`) that inspects 100% of modified production files.
   - **Cold context rule**: Pass strictly the 1-sentence task goal and `git diff` (zero author rationalizations) using this template:
     ```markdown
     You are an adversarial Principal / Distinguished Engineer / Technical Fellow performing a cold-context code audit.
     Assume the author has conversational sycophancy, patched symptoms, or introduced subtle edge-case bugs.

     ### TASK GOAL
     <1-sentence objective>

     ### CODE DIFF
     <git diff>

     ### AUDIT CRITERIA
     1. State Space: Did the change add boolean flag sprawl ($2^N$ states) or allow illegal states (`wiki/concepts/state-machines.md`)?
     2. Root Cause vs Symptom Patch: Does it cure the root defect or mask symptoms with loose conditionals or security bypasses?
     3. Invariants & Idempotency: Are re-runs idempotent and financial mutations CP-safe?
     4. Complexity & Smells: Any function exceeding C901 <= 10 (15 hard cap), >400/800 LOC, or >10-file shotgun surgery?
     5. Performance & Leaks: Any N+1 loops, unindexed queries, unstripped embeddings, or unbounded scans?
     6. L8-L10 Subtraction & Topology: Can code be deleted instead, and does primary PostgreSQL <-> MiniPC PostgREST replica parity hold?

     Deliver concrete verdicts: PASS, WARN (Debt Incurred + counterfactual design), or FAIL (blocking defect).
     ```
   - Auto-fix unmistakable tactical defects immediately and re-verify; route genuine tradeoffs or operational risks through Section 3.
2. **SOLID, complexity & CAP/PACELC**: Keep domain logic pure (SRP/OCP/DIP), target McCabe `C901 <= 10` (`15` hard ceiling in `apps/engine/ruff.toml`), enforce **CP** fail-closed financial mutations vs **AP/EL** cached reads, and bound external calls with timeouts + `asyncio.Semaphore`.
3. **System Design Interview rubric**: Verify append-only financial mutability, index alignment + `.limit()`/date bounds on new queries, write -> PostgREST -> TanStack Query invalidation flow, single points of failure (SPOFs) + graceful degradation on provider `429`/`500` errors, and 10x scale limits.
4. **State-Space Minimization ("Make Illegal States Unrepresentable")**: Collapse multi-boolean flags into `StrEnum` or discriminated unions with explicit transition guards; audit against `[[concepts/state-machines]]`.
5. **10/10 Agentic Debugging Protocol (on any test/check failure, never shotgun-debug)**:
   1. *Locate & Reproduce*: Pinpoint file/line and write a minimal hermetic failing test.
   2. *Formulate Hypotheses*: Rank 2-3 root-cause hypotheses before editing production code.
   3. *Gather Evidence*: Trace data flow and inspect state via `.scratch/` scripts.
   4. *Isolate State/Invariant*: Identify the exact illegal state or broken invariant (`why`, not just `what`).
   5. *Minimal Fix & Proof*: Permanently eliminate the invalid state and prove green hermetic tests.

### Tier 8. Wiki and documentation synchronization (MANDATORY)

1. **Sync wiki & state machines**: Update affected `wiki/concepts/` and `wiki/entities/` pages plus `wiki/concepts/state-machines.md` (`[[concepts/state-machines]]`) whenever formulas, tools, models, schemas, UI islands, or lifecycle enums change.
2. **Hotspots, index, config parity & preservation**:
   - Run strict `wiki_lint.py` and `wiki_lint.py --affected-by <files>` (`auto_wiki` config parity and tool/model definition preservation across `packages/config/models.json` and `packages/config/tools.json`). Keep default verification read-only on `wiki/`; run `hotspots.py --since "60 days ago" --top 15 --write-wiki` and `wiki_lint.py --fix` only via `verify.sh --hotspots` or explicit wiki maintenance.
   - Run `qmd update && qmd embed` when writable outside sandbox.
   - Ensure every backtick path (`apps/`, `packages/`, `scripts/`, `supabase/`, `wiki/`, `.github/`) is root-relative and every `[[wikilink]]` resolves.

---

## 3. Interactive decision & attention triage (Grill-Me protocol)

Skip straight to Section 4 when zero tradeoffs or high-attention operational items remain. Otherwise:
1. Summarize what passed/auto-fixed vs what needs a decision.
2. Ask **one question at a time** (`ask_question` / `clarify`) with `(Recommended)` first, mutually exclusive options, and a deferral option, obeying `.agents/rules/design-spec.md`.
3. Apply chosen fixes in one batch and re-verify once.

---

## 4. Verification report format

| Tier | Area | Result | Notes / Action Items |
| :--- | :--- | :--- | :--- |
| **Tier 1** | Static hygiene, LOC ceilings & hotspots | PASS / FAIL | Zero Ruff/Biome warnings; hotspot risk verified |
| **Tier 2** | Builds & types | PASS / FAIL | TypeScript `typecheck` and production build status |
| **Tier 3** | Hermetic tests & coverage | PASS / FAIL | Pytest / Vitest passing; coverage numbers |
| **Tier 4** | Domain, API & remote DB sanity | PASS / FAIL | Financial bounds, schedule guards, tool parity, PostgREST schema parity |
| **Tier 5** | Architecture & UI/UX | PASS / FAIL | Zero frontend compute, Voxel design system, Core Web Vitals |
| **Tier 6** | Observability | PASS / FAIL | `logger.exception` used, zero swallowed exceptions |
| **Tier 7** | Principal / Distinguished Engineer / Technical Fellow review | PASS / WARN / FAIL | Subagent verdict, debt incurred, and action items |
| **Tier 8** | Wiki & docs synchronization | PASS / FAIL | Concepts/entities synced, `wiki_lint` clean, QMD updated |

### Principal / Distinguished Engineer / Technical Fellow Critique
- **Subagent Verdict & Link**: PASS / WARN (Debt Incurred) / FAIL — [<label>](conversation://<conversation-id>)
- **Tactical Defects Caught & Fixed**: <Concrete bugs or violations caught and resolved during verification>
- **Unresolved Structural Pushback & Fragilities**: <Remaining coupling/fragility plus the counterfactual design that eliminates it>
- **What Breaks First at 10x / Edge Cases**: <Concrete failure modes under re-runs, partial crashes, or 10x scale>
