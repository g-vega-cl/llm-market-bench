# Verification Tiers Reference (Detailed Checklists)

Detailed checklists for all eight tiers moved out of `verify/SKILL.md` so the main skill stays under 5 KB.

## Tiers 1-2. Static Hygiene, Build & Parity

- Ruff rules: `E`, `F`, `I`, `UP`, `B`, `SIM`, `C901` (McCabe `<= 15`), `DTZ`, `S110`, `S112`, `S307`, `S602`, `S605`; Biome: `pnpm biome check`; TypeScript: `pnpm run typecheck`.
- LOC ceilings: soft `< 400`, hard `<= 800` (`test_architecture_fitness.py`, `agentic-fitness.test.ts`); colocate tests (`foo.py` + `test_foo.py`, `Foo.tsx` + `Foo.test.tsx`).
- Worker caps: `-n 4` (engine pytest), `--maxWorkers=4` (web Vitest), `--sequential` (1-worker escape hatch on low RAM).
- `specs/**.py` sits outside Ruff/Biome: grep `specs/` manually after engine-wide renames.
- Never run multiline `python3 -c` (blocked by `apps/engine/agent_pre_tool_gate.py`); write scratch `.py` scripts.
- New env vars in `apps/engine/core/config.py` must have matching `env:` keys in `.github/workflows/*.yml`.

## Tiers 3-6. Testing, Domain, UI & Observability

- Hermetic tests run `< 100ms`, zero sockets/DNS (`conftest.py`), zero unmocked sleep (`[[concepts/test-latency-guards]]`). Engine coverage `>= 70%`, Web `>= 40%`.
- High-stakes security, lock, or financial changes: run `.agents/skills/verify/references/mutation-harness.md`.
- Engine & DB schema parity (`apps/engine/AGENTS.md`): neutral baseline prompts, Red-Line files, IV/spot/VIX bounds, `MarketCalendar` `09:15 ET`, idempotent FIFO ledger, RLS + PostgREST `GRANT`s + MiniPC `PGRST205`, 4-way `tools.json` parity.
- UI (`apps/web/AGENTS.md`, `PRODUCT.md`, `.agents/rules/design-spec.md`): zero frontend compute, `[[concepts/vector-egress-stripping]]`, `[[concepts/core-web-vitals]]`, `/qa` screenshots (`.scratch/qa/` at `360x800` and `1280x900`).
- Observability: log tracebacks with `logger.exception("Context")`; never swallow exceptions.

## Tier 7. Principal / Distinguished Engineer / Technical Fellow Review

- **System Design rubric**: check append-only financial mutability, index alignment + `.limit()`/date bounds, write -> PostgREST -> TanStack Query invalidation, single points of failure (SPOFs) + graceful degradation on `429`/`500`, `C901 <= 10`, timeouts + `asyncio.Semaphore`.
- **State-Space Minimization**: follow "Make Illegal States Unrepresentable" (`StrEnum`/discriminated unions over boolean sprawl; `[[concepts/state-machines]]`).
- **10/10 Agentic Debugging Protocol**: 1. Locate & Reproduce (failing test) -> 2. Formulate Hypotheses -> 3. Gather Evidence (`.scratch/`) -> 4. Isolate State/Invariant -> 5. Minimal Fix & Proof.
- **Throwaway Adversarial Probe**: on trading, risk, API, migration, or safety-gate diffs, run a temporary edge-case/fault-injection probe in `.scratch/` against `SPEC.md` and `git diff`, then delete it before commit.
- **Format & 2-round cap**: `VERDICT`, `BLOCKING`, `NON-BLOCKING` (max 5), `OUT-OF-SCOPE` (max 3 for `wiki/entities/triage-inbox.md`), `SIMPLER DESIGN` (advisory). Round 1 fixes verified `BLOCKING` only; Round 2 verifies Round 1 fixes.

## Tier 8. Wiki and documentation synchronization

- Update affected `wiki/` pages and `wiki/concepts/state-machines.md` when formulas, tools, models, schemas, or lifecycle enums change.
- Run strict `wiki_lint.py` (`auto_wiki` config parity across `packages/config/models.json` and `packages/config/tools.json`), `hotspots.py --write-wiki` (for explicit wiki refresh), and `qmd update && qmd embed` when updating wiki pages.
