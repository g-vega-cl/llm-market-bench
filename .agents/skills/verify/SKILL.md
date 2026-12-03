---
name: verify
description: Run an exhaustive verification protocol after coding to guarantee zero regressions, passing builds, hermetic test isolation, domain financial sanity, and strict architectural compliance.
---

# Code verification protocol

Audit changes through all eight tiers below after every coding round or when invoking `/verify`.

## 1. Scope decision matrix & quick commands

Match your diff to the row below, then always finish with Tier 7 (cold reviewer) and Tier 8 (`wiki_lint.py`).

| What changed | Required commands |
| :--- | :--- |
| Docs, skills, hooks, config only | `./.agents/skills/verify/scripts/verify.sh --fast` + cold reviewer |
| `apps/engine/**` | `./.agents/skills/verify/scripts/verify.sh --engine` + cold reviewer |
| `apps/web/**` or `packages/ui-design-system/**` | `./.agents/skills/verify/scripts/verify.sh --web` + `/qa` (if visual/flow changed) + cold reviewer |
| Full-stack or `supabase/migrations/**` | `./.agents/skills/verify/scripts/verify.sh` + MiniPC replica reload check + cold reviewer |

```bash
# Bundled runner (cap workers at 4 locally to protect host memory; never run pytest -n auto)
./.agents/skills/verify/scripts/verify.sh              # Full parallel suite (4 workers)
./.agents/skills/verify/scripts/verify.sh --sequential # Strictly 1 worker (low RAM)
./.agents/skills/verify/scripts/verify.sh --fast       # Lint, format, types, read-only wiki
./.agents/skills/verify/scripts/verify.sh --engine     # Engine lint, tests, coverage
./.agents/skills/verify/scripts/verify.sh --web        # Web lint, typecheck, build, tests
./.agents/skills/verify/scripts/verify.sh --hotspots   # Hotspot forensics & wiki write

# Direct commands (read-only on wiki/ by default; use --write-wiki / --fix only for explicit wiki maintenance)
./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/
pnpm biome check && cd apps/web && pnpm run typecheck && pnpm run build
cd apps/engine && ./.venv/bin/python3 -m pytest -n 4 --cov=. --cov-config=.coveragerc
cd apps/web && pnpm test --maxWorkers=4 --coverage
./apps/engine/.venv/bin/python3 apps/engine/hotspots.py --since "60 days ago" --top 15
./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py
```

---

## 2. Eight verification tiers

### Tier 1. Static hygiene, size ceilings, and hotspots
1. **Lint & format**: Zero errors/warnings from Ruff (`E`, `F`, `I`, `UP`, `B`, `SIM`, `C901`, `DTZ`, `S110`, `S112`, `S307`, `S602`, `S605`) and `pnpm biome check`.
2. **LOC & colocation**: Soft `< 400` LOC, hard `<= 800` LOC (`test_architecture_fitness.py`, `agentic-fitness.test.ts`); keep tests colocated (`foo.py` + `test_foo.py`, `Foo.tsx` + `Foo.test.tsx`).
3. **Hotspots & coupling**: Run `hotspots.py`. Keep diffs narrow on `CRITICAL`/`HIGH` fix-ratio files (`> 25%`) and keep coupled companions synced (`daily_predictor.py`, `DailyPredictionsPage.tsx`, `market_data.py`, and the 4-way tool parity set).
4. **Engine import root**: Import relative to `apps/engine` (`from core.`, `from execution.`), never `from apps.engine.`, and include `__init__.py` in every package.

### Tier 2. Build, types, and CI parity
1. **TypeScript & build**: `cd apps/web && pnpm run typecheck` and `pnpm run build` pass with zero `any` escapes on external payloads (Vitest and Biome strip types without checking them).
2. **File-based scripts**: Never run multiline `python3 -c`; use `.scratch/<name>.py` (`.agents/rules/python-execution.md`).
3. **Workflow secrets**: New env vars in `apps/engine/core/config.py` must have matching `env:` keys in `.github/workflows/*.yml`.

### Tier 3. Hermetic testing and coverage
1. **Speed & isolation**: Tests run `< 100ms` with zero live sockets/DNS (`conftest.py`), zero unmocked sleep (`[[concepts/test-latency-guards]]`), and zero reliance on ambient secrets. Mock external I/O boundaries only.
2. **Coverage & TDD**: Engine `>= 70%`, Web `>= 40%`. Include a test that fails without the fix and passes from `apps/engine` cwd.

### Tier 4. Domain, API, and database invariants (`apps/engine/AGENTS.md`)
1. **Financial & calendar bounds**: Non-negative IV, positive spot prices, valid option deltas, non-zero Put/Call ratios, spot VIX separate from VIX futures ETFs, HTTP `400`/`401`/`403`/`429` + holiday handling, and `America/New_York` localization (never naive `datetime.now()`).
2. **Order safety**: Idempotent ledger writes, FIFO lot matching, and short-sale prevention on exit `SELL`.
3. **Migrations & MiniPC parity**: New tables require `ENABLE ROW LEVEL SECURITY` and explicit `GRANT`s (`tests/test_migration_grants.py`, `[[concepts/supabase-grant-convention]]`, `[[concepts/rls-enforcement-standard]]`). Because physical replication does not forward `NOTIFY pgrst, 'reload schema'`, after any migration verify `ssh -o BatchMode=yes cv-minipc@minipc true`, run `./docker/archive/deploy_secondary.sh cv-minipc@minipc` on `/ship`, and verify `200 OK` (zero `PGRST205`) on `https://benchify-archive-db.clvg.uk/rest/v1/<table>?limit=1`. Provision `sys-*` portfolios when adding benchmark tracks.
4. **Tool parity**: Keep `packages/config/tools.json`, `apps/engine/core/llm/tools.py`, `apps/engine/autoresearch/program.md`, and `apps/engine/tests/test_tools_consistency.py` in sync.

### Tier 5. Architecture, UI/UX, and design system (`apps/web/AGENTS.md`, `.agents/rules/design-spec.md`)
1. **Zero frontend compute**: Materialize joins/aggregations in engine pipelines or SQL views; strip `embedding` columns (`[[concepts/vector-egress-stripping]]`).
2. **Voxel design system & CWV**: Use `@llm-market-bench/ui-design-system` primitives, zero arbitrary square-bracket escapes (`w-[240px]`), single dark theme, container-fluid layout (no `sm:`/`md:`/`lg:`), in-flow `.voxel-trough` slots (no floating tooltips/modals/accordions), and p75 `LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1` (`[[concepts/core-web-vitals]]`).
3. **Tool-first LLM prompts**: Expose callable tools in `tools.json` instead of data dumps or hardcoded trading heuristics.

### Tier 6. Observability
Log tracebacks with `logger.exception("Context")` in `except` blocks; never swallow exceptions with bare `except:` or silent `pass` / `contextlib.suppress(Exception)`.

### Tier 7. Principal / Distinguished Engineer / Technical Fellow critical review
Audit counterfactually (`[[concepts/staff-engineer-verification]]`): *"Could this be deleted or configured instead?"*, *"What is the simpler second design?"*, and *"How will this fail at 10x?"*

1. **Mandatory isolated reviewer**: Spawn a read-only subagent (`invoke_subagent` `research` on Antigravity, `reviewer` on Pi, `delegate_task` on Hermes; `Role: "Principal / Distinguished Engineer / Technical Fellow Reviewer"`, per `.agents/reviewer-profiles.json`). Pass strictly the 1-sentence goal and `git diff` (zero author rationalizations):
   ```markdown
   <role>Adversarial Principal / Distinguished Engineer / Technical Fellow conducting a cold-context audit of 100% of modified production files. Cite exact file:line locations. Mark unchecked items UNVERIFIED rather than guessing.</role>
   <task_goal><1-sentence objective></task_goal>
   <code_diff><git diff></code_diff>
   <audit_checklist>
   1. State space: boolean flag sprawl (2^N states) or illegal states (`wiki/concepts/state-machines.md`)?
   2. Root cause vs symptom patch: loose conditionals or bypassed guards?
   3. Invariants & idempotency: re-runs idempotent and financial mutations CP-safe?
   4. Complexity & smells: C901 > 10 (15 hard cap), >400/800 LOC, or >10-file shotgun surgery?
   5. Performance & leaks: N+1 loops, unindexed queries, unstripped embeddings, unbounded scans?
   6. Subtraction & topology: deletable code, and primary PostgreSQL <-> MiniPC PostgREST parity?
   </audit_checklist>
   <output_format>Return VERDICT (PASS | WARN | FAIL), FINDINGS (tag each file:line item as [DEFECT] for mechanical bugs or [AMBIGUITY] for product/architecture tradeoffs), UNVERIFIED, and COUNTERFACTUAL (simpler design if WARN/FAIL).</output_format>
   ```
2. **SOLID, System Design & State-Space Minimization**: Keep domain logic pure (`C901 <= 10`, `15` hard ceiling in `apps/engine/ruff.toml`), enforce CP fail-closed writes vs AP cached reads, and bound external calls with timeouts + `asyncio.Semaphore`. Check the System Design rubric: append-only financial mutability, index alignment + `.limit()`/date bounds, write -> PostgREST -> TanStack Query invalidation, single points of failure (SPOFs) + graceful degradation on `429`/`500`, and 10x scale limits. Follow "Make Illegal States Unrepresentable" (`StrEnum`/discriminated unions over multi-boolean flags; `[[concepts/state-machines]]`).
3. **10/10 Agentic Debugging Protocol (never shotgun-debug)**: 1. *Locate & Reproduce* (pinpoint file/line + hermetic failing test) -> 2. *Formulate Hypotheses* (rank 2-3 root causes) -> 3. *Gather Evidence* (trace via `.scratch/`) -> 4. *Isolate State/Invariant* (`why`, not just `what`) -> 5. *Minimal Fix & Proof*. Auto-fix tactical defects and re-verify; route tradeoffs to Section 3.
4. **Throwaway Adversarial Probe (`Testo` pattern)**: When changes touch trading, risk, API, migration, or safety-gate files, write and run a temporary edge-case/fault-injection probe in `.scratch/` using only `SPEC.md` and `git diff`, report any findings, and delete the `.scratch/` probe before commit so brittle tests do not accumulate.

### Tier 8. Wiki and documentation synchronization
1. Update affected `wiki/concepts/`, `wiki/entities/`, and `wiki/concepts/state-machines.md` (`[[concepts/state-machines]]`) when formulas, tools, models, schemas, UI islands, or lifecycle enums change.
2. Run strict `wiki_lint.py` and `wiki_lint.py --affected-by <files>` (`auto_wiki` config parity and tool/model definition preservation across `packages/config/models.json` and `packages/config/tools.json`). Keep default runs read-only on `wiki/`; run `hotspots.py --since "60 days ago" --top 15 --write-wiki` and `wiki_lint.py --fix` only with `--hotspots` or explicit wiki maintenance. Run `qmd update && qmd embed` when writable outside sandbox. Ensure backtick paths are root-relative and all `[[wikilink]]` targets resolve.

---

## 3. Interactive decision triage (Grill-Me)

Skip straight to Section 4 when zero tradeoffs remain. Otherwise summarize what passed/auto-fixed vs what needs a decision, ask **one question at a time** with `(Recommended)` first and a deferral option (obeying `.agents/rules/design-spec.md`), then apply chosen fixes in one batch and re-verify once.

---

## 4. Verification report format

| Tier | Area | Result | Notes / Action Items |
| :--- | :--- | :--- | :--- |
| **Tier 1** | Static hygiene, LOC & hotspots | PASS / FAIL | Ruff/Biome clean; hotspot risk verified |
| **Tier 2** | Builds & types | PASS / FAIL | `typecheck` and production build status |
| **Tier 3** | Hermetic tests & coverage | PASS / FAIL | Pytest / Vitest results and coverage |
| **Tier 4** | Domain, API & DB parity | PASS / FAIL | Financial/calendar bounds, tool & PostgREST parity |
| **Tier 5** | Architecture & UI/UX | PASS / FAIL | Zero frontend compute, Voxel system, CWV |
| **Tier 6** | Observability | PASS / FAIL | `logger.exception` used, zero swallowed errors |
| **Tier 7** | Principal / Distinguished Engineer / Technical Fellow review | PASS / WARN / FAIL | Verdict, `file:line` findings, counterfactual |
| **Tier 8** | Wiki & docs sync | PASS / FAIL | Concepts/entities synced, `wiki_lint` clean, QMD status |

### Principal / Distinguished Engineer / Technical Fellow Critique
- **Subagent Verdict & Link**: PASS / WARN (Debt Incurred) / FAIL — [<label>](conversation://<conversation-id>)
- **Tactical Defects Caught & Fixed**: <Concrete bugs or violations caught and resolved during verification>
- **Unresolved Structural Pushback & Fragilities**: <Remaining coupling/fragility plus the counterfactual design that eliminates it>
- **What Breaks First at 10x / Edge Cases**: <Concrete failure modes under re-runs, partial crashes, or 10x scale>
