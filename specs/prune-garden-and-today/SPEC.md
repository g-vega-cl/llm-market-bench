# Prune GardenBackdrop and Legacy Today Feature

## Objective
Remove dead `GardenBackdrop` voxel diorama code and unused `apps/web/src/features/today/` modules after relocating the two symbols still used by live routes and portfolio components.

## Simplest Acceptable Version
Relocate `fetchLatestMarketFeeling` into `apps/web/src/features/home/api/fetch-barometer.ts` and `ExecutionTraceView` into `apps/web/src/features/portfolios/components/ExecutionTraceView.tsx`, delete dead `features/today/` and `GardenBackdrop` modules and their tests, keep `/today` -> `/` redirect intact, and update stale test/lint/wiki path references.

## Non-goals
- No changes to `/today` redirect in `apps/web/src/routes/today.tsx`.
- No removal of active `CedarRidgeBackdrop`, `PersonalityBackdrop`, or `SceneStage` code.
- No unrelated changes in `.agents/skills/ship/SKILL.md`.

## Acceptance Criteria
- WHEN `/live-trader` or `TradesTable` runs, THE SYSTEM SHALL import `fetchLatestMarketFeeling` from `~/features/home/api/fetch-barometer` and `ExecutionTraceView` from `~/features/portfolios/components/ExecutionTraceView` with identical runtime behavior.
- WHEN searching `apps/web/src`, THE SYSTEM SHALL have zero references to `GardenBackdrop` or `~/features/today`.
- WHEN running `wiki_lint.py`, Biome, TypeScript, Vitest, and `build:web`, THE SYSTEM SHALL pass with zero broken code references.

## Permitted Paths
- `specs/prune-garden-and-today/SPEC.md`
- `apps/web/src/features/home/**`
- `apps/web/src/features/portfolios/components/**`
- `apps/web/src/features/today/**`
- `apps/web/src/routes/live-trader.tsx`
- `apps/web/src/test/{hydration.test.tsx,agentic-fitness.test.ts}`
- `biome.json`
- `wiki/**`

## Forbidden Red-Line Paths
- `db/migrations/*.sql`, `apps/engine/autoresearch/evaluator.py`, `.github/workflows/*`

## Verification Commands
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `cd apps/web && pnpm test --maxWorkers=4`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
