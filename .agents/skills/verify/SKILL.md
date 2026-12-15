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
| Docs, skills, hooks, config only | `./.agents/skills/verify/scripts/verify.sh --fast` (+ cold reviewer if Red-Line) |
| `apps/engine/**` | `./.agents/skills/verify/scripts/verify.sh --engine` (+ cold reviewer if `> 2` prod files or high-risk) |
| `apps/web/**` or `packages/ui-design-system/**` | `./.agents/skills/verify/scripts/verify.sh --web` + `/qa` (if visual/flow changed) (+ cold reviewer if `> 2` prod files or `apps/web/src/routes/`) |
| Full-stack or `db/migrations/**` | `./.agents/skills/verify/scripts/verify.sh` + MiniPC replica reload check + cold reviewer |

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
./apps/engine/.venv/bin/python3 apps/engine/agent_trace_eval.py --latest 5  # Layer 4 behavioral trace check
```

`verify.sh` stops at the first failing stage; see `references/run-environment.md`.

---

## 2. Eight verification tiers

### Tier 1. Static hygiene, size ceilings, and hotspots
1. **Lint & format**: Zero errors/warnings from Ruff (`E`, `F`, `I`, `UP`, `B`, `SIM`, `C901`, `DTZ`, `S110`, `S112`, `S307`, `S602`, `S605`) and `pnpm biome check`.
2. **LOC & colocation**: Soft `< 400` LOC, hard `<= 800` LOC (`test_architecture_fitness.py`, `agentic-fitness.test.ts`); colocate tests (`foo.py` + `test_foo.py`, `Foo.tsx` + `Foo.test.tsx`). **Plan splits early**: if a module or test nears the ceiling, extract cohesive slices into sibling modules and sibling `test_<topic>.py` files (`from tests.test_x import …` works). For never-completing `asyncio.wait_for` fixtures, await `asyncio.Event().wait()` (the zero-sleep guard bans `asyncio.sleep`). Run `ruff format` before `verify.sh --engine`; before reformatting, check `git show <base>:<path>` so pre-existing drift (e.g. `specs/**`) does not bloat your diff.

3. **Non-linted paths drift silently**: `specs/**.py` sits outside Ruff, Biome, pre-commit, and `tests/test_no_local_supabase_drift.py`. After engine-wide renames (env vars, `core.config` symbols, tables), grep `specs/` manually. Import resolved values from `core.config` (`sys.path.insert(0, str(ENGINE))`, `ENGINE = Path(__file__).resolve().parents[2] / "apps" / "engine"`) and raise a one-line `SystemExit` if absent instead of `KeyError`; test both happy and no-credentials paths.
4. **Skill and rule docs are path-linted**: `wiki_lint.py` and `test_wiki_graph_and_fast_hooks.py` validate every backticked repo path in `wiki/` and `.agents/` from the repo root. Place runnable helpers in `scripts/` (beside `worktree-new.sh`), not inside skill dirs. Never cite paths that exist only in the main checkout (e.g. gitignored husky shims): lint skips `.env`/`.venv`, but missing gitignored paths fail in worktrees. Run `wiki_lint.py` after doc edits.

5. **Hotspots & coupling**: Run `hotspots.py`. Keep diffs narrow on `CRITICAL`/`HIGH` fix-ratio files (`> 25%`) and keep coupled companions synced (`daily_predictor.py`, `DailyPredictionsPage.tsx`, `market_data.py`, and the 4-way tool parity set).
6. **Engine import root**: Import relative to `apps/engine` (`from core.`, `from execution.`), never `from apps.engine.`, and include `__init__.py` in every package.

### Tier 2. Build, types, and CI parity
1. **TypeScript & build**: `cd apps/web && pnpm run typecheck` and `pnpm run build` pass with zero `any` escapes on external payloads (Vitest and Biome strip types without checking them).
2. **File-based scripts**: Never run multiline `python3 -c`; use `.scratch/<name>.py` (`.agents/rules/python-execution.md`).
3. **Workflow secrets**: New env vars in `apps/engine/core/config.py` must have matching `env:` keys in `.github/workflows/*.yml`.

### Tier 3. Hermetic testing and coverage
1. **Speed & isolation**: Tests run `< 100ms` with zero live sockets/DNS (`conftest.py`), zero unmocked sleep (`[[concepts/test-latency-guards]]`), and zero reliance on ambient secrets. Mock external I/O boundaries only.
2. **Coverage & TDD**: Engine `>= 70%`, Web `>= 40%`. Include a test that fails without the fix and passes from `apps/engine` cwd, asserting through the real call site and every sizing/execution branch. For high-stakes security, lock, or financial-gate changes, also run the mutation checks in `.agents/skills/verify/references/mutation-harness.md`.

### Tier 4. Domain, API, and database invariants (`apps/engine/AGENTS.md`)
1. **Financial & calendar bounds**: Non-negative IV, positive spot prices, valid option deltas, non-zero Put/Call ratios, spot VIX separate from VIX futures ETFs, HTTP `400`/`401`/`403`/`429` + holiday handling, and `America/New_York` localization (never naive `datetime.now()`).
2. **Order safety**: Idempotent ledger writes, FIFO lot matching, and short-sale prevention on exit `SELL`.
3. **Migrations & MiniPC parity**: New tables require `ENABLE ROW LEVEL SECURITY` and explicit `GRANT`s (`tests/test_migration_grants.py`, `[[concepts/supabase-grant-convention]]`, `[[concepts/rls-enforcement-standard]]`). Because physical replication does not forward `NOTIFY pgrst, 'reload schema'`, after any migration verify `ssh -o BatchMode=yes cv-minipc@minipc true`, run `./docker/archive/deploy_secondary.sh cv-minipc@minipc` on `/ship`, and verify `200 OK` (zero `PGRST205`) on `https://benchify-archive-db.clvg.uk/rest/v1/<table>?limit=1`. Provision `sys-*` portfolios when adding benchmark tracks. Schema/RPC changes also need `scripts/check_types_drift.sh --write` (CI fails otherwise) and updated web test fixtures.
4. **Tool parity**: Keep `packages/config/tools.json`, `apps/engine/core/llm/tools.py`, `apps/engine/autoresearch/program.md`, and `apps/engine/tests/test_tools_consistency.py` in sync.

### Tier 5. Architecture, UI/UX, and design system (`apps/web/AGENTS.md`, `.agents/rules/design-spec.md`)
1. **Zero frontend compute**: Materialize joins/aggregations in engine pipelines or SQL views; strip `embedding` columns (`[[concepts/vector-egress-stripping]]`).
2. **Voxel design system & CWV**: Use `@llm-market-bench/ui-design-system` primitives, zero arbitrary square-bracket escapes (`w-[240px]`), single dark theme, container-fluid layout (no `sm:`/`md:`/`lg:`), in-flow `.voxel-trough` slots (no floating tooltips/modals/accordions), and p75 `LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1` (`[[concepts/core-web-vitals]]`). Visual UI diffs require `/qa` multimodal screenshot inspection (`.scratch/qa/` at `360x800` and `1280x900`).
3. **Tool-first LLM prompts**: Expose callable tools in `tools.json` instead of data dumps or hardcoded trading heuristics.

### Tier 6. Observability
Log tracebacks with `logger.exception("Context")` in `except` blocks; never swallow exceptions with bare `except:` or silent `pass` / `contextlib.suppress(Exception)`.

### Tier 7. Principal / Distinguished Engineer / Technical Fellow critical review
Audit the diff and its direct callers/callees (`[[concepts/staff-engineer-verification]]`): *"Can diff code be deleted or configured instead?"*, *"What breaks on crash or 10x?"*

1. **Risk-tiered isolated reviewer**: Mandatory for `> 2` production files, `db/migrations/`, `.github/workflows/`, `apps/engine/execution/`, `apps/engine/trading/`, `apps/engine/autoresearch/`, `apps/web/src/routes/`, or Red-Line paths (`.agents/reviewer-profiles.json`); optional for localized low-risk diffs (`<= 2` prod files). Spawn **1** read-only diff-scoped subagent by default (`invoke_subagent` `research` on Antigravity, `reviewer` on Pi, `delegate_task` on Hermes; `Role: "Principal / Distinguished Engineer / Technical Fellow Reviewer"`), or at most **2** specialized non-overlapping reviewers on high-stakes diffs (`> 300` non-test lines or migrations/execution). Use `.pi/agents/reviewer.md`, pass strictly the 1-sentence goal and `git diff` (plus `.scratch/qa/*.png` screenshots on new routes or layout refactors), and require `VERDICT (PASS | WARN | FAIL)`, `BLOCKING` (with `Repro:`), `NON-BLOCKING`, `OUT-OF-SCOPE` (max 3), `UNVERIFIED`, and  Use `git diff HEAD` for new files.
2. **2-round review cap & `OUT-OF-SCOPE` sanity check**:
   - Fix `BLOCKING` items only in Round 1. Do not auto-fix `NON-BLOCKING` or `OUT-OF-SCOPE` items, and do not start an extra loop for an advisory `SIMPLER DESIGN`.
   - **Round 2** verifies only the Round 1 fixes. Continue the SAME reviewer with the new diff path and only Round 1 finding numbers. If Round 2 still returns `FAIL`, **stop looping** and escalate to the user (architecture change or stronger model tier).
   - For each `OUT-OF-SCOPE` item (max 3), run a 30-second sanity check against the cited `file:line` and QMD; drop obvious false positives before printing. Surviving items stay out of the feature diff and are appended to `wiki/entities/triage-inbox.md` during `/ship`.
3. **SOLID, System Design & State-Space Minimization**: Keep domain logic pure (`C901 <= 10`, `15` hard ceiling in `apps/engine/ruff.toml`), enforce CP fail-closed writes vs AP cached reads, and bound external calls with timeouts + `asyncio.Semaphore`. Check the System Design rubric: append-only financial mutability, index alignment + `.limit()`/date bounds, write -> PostgREST -> TanStack Query invalidation, single points of failure (SPOFs) + graceful degradation on `429`/`500`, and 10x scale limits. Follow "Make Illegal States Unrepresentable" (`StrEnum`/discriminated unions over multi-boolean flags; `[[concepts/state-machines]]`).
4. **10/10 Agentic Debugging Protocol (never shotgun-debug)**: 1. *Locate & Reproduce* (pinpoint file/line + hermetic failing test) -> 2. *Formulate Hypotheses* (rank 2-3 root causes) -> 3. *Gather Evidence* (trace via `.scratch/`) -> 4. *Isolate State/Invariant* (`why`, not just `what`) -> 5. *Minimal Fix & Proof*.
5. **Throwaway Adversarial Probe (`Testo` pattern)**: When changes touch trading, risk, API, migration, or safety-gate files, write and run a temporary edge-case/fault-injection probe in `.scratch/` using only `SPEC.md` and `git diff`, report any `BLOCKING` findings, and delete the `.scratch/` probe before commit so brittle tests do not accumulate.

### Tier 8. Wiki and documentation synchronization
1. Update affected `wiki/concepts/`, `wiki/entities/`, and `wiki/concepts/state-machines.md` (`[[concepts/state-machines]]`) when formulas, tools, models, schemas, UI islands, or lifecycle enums change.
2. Run strict `wiki_lint.py` and `wiki_lint.py --affected-by <files>` (`auto_wiki` config parity and tool/model definition preservation across `packages/config/models.json` and `packages/config/tools.json`). Keep default runs read-only on `wiki/`; run `hotspots.py --since "60 days ago" --top 15 --write-wiki` and `wiki_lint.py --fix` only with `--hotspots` or explicit wiki maintenance. Run `qmd update && qmd embed` when writable outside sandbox. Ensure backtick paths are root-relative and all `[[wikilink]]` targets resolve.

---

## 3. Interactive decision triage (Grill-Me)

Skip straight to Section 4 when `BLOCKING` is 0 and no product-behavior ambiguity remains. Only pause for a decision when a `BLOCKING` fix changes product semantics or Round 2 hits `FAIL` (ask one question at a time with `(Recommended)` first, obeying `.agents/rules/design-spec.md`).

---

## 4. Finish Gate (verification report format)

Self-check (`python3 apps/engine/agent_finish_status.py --status`): acceptance checks green, `verify.sh` passing, and `BLOCKING: 0` is `READY_TO_SHIP` (even uncommitted; no commits without asking). End with this 6-line block + 2-line footer (add `Unverified:` if non-empty):

```text
Changed:        <short file/scope summary> (prod +X/-Y (net ±Z, N files) | tests +T/-U (M files))
Checks:         <verify.sh target> PASS | Acceptance checks: <N/N> PASS | Tier 7: <PASS|WARN|FAIL> ([reviewer](conversation://<id>))
BLOCKING:       0 (or numbered list if >0)
NON-BLOCKING:   <count; max 3 one-liners in this diff, not auto-fixed, or None>
OUT-OF-SCOPE:   <count; sanity-checked, max 3 one-liners queued for wiki/entities/triage-inbox.md on /ship, or None>
Ready to /ship: YES (stop here; reply `/ship` to land, or name any NON-BLOCKING item to fix first) | NO (<blocker or Round 2 escalation>)
State: READY_TO_SHIP | BLOCKED | CODING
Next:  <Reply /ship to land, or the single next action>
```

Include a 1-2 line advisory `SIMPLER DESIGN:` line below only when the reviewer returned one; never loop automatically on it.
