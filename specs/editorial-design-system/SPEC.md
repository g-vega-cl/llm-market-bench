# Editorial Design System Overhaul (Phase 1)

## Objective
Replace the Matcha/Cedar Voxel dark theme and Cedar Ridge scene backdrop with a single-theme light editorial system (FT Alphaville + NYT + Apple) across tokens, primitives, global chrome, docs, and Vitest guards.

## Metric
- `pnpm biome check` exits 0
- `pnpm --filter web typecheck` and `pnpm build:web` exit 0
- `cd apps/web && pnpm test --maxWorkers=4` exits 0 with updated light-paper guards green
- `grep -rn "voxel-\|cedar-ridge\|SceneStage\|HeroBackground\|GlobalBackground" packages/ui-design-system/src apps/web/src` returns 0 hits
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py` exits 0

## Invariants
- Single-theme light paper (`ground` `#FDFCF9`, `ink` `#1E1B2E`); zero `dark:`, zero `backdrop-blur`, zero `dvh`.
- Keep zero floating tooltips/SVG `<title>`, zero spinners/fake pulsing telemetry, parent-owns-spacing (`gap-*`), breakpoint-free fluid grids, max-2 primitive variants, `sr-only h1` on `/chat`, and zero frontend financial compute.
- Keep `PRODUCT.md` receipts, caveats, and all existing live homepage mechanics intact.

## Simplest Acceptable Version
Define the warm newsprint palette, 5-tier typography (`Instrument Serif` + `Inter` + `JetBrains Mono`), and `4-8px` Apple-craft utilities in `app.css`; update `packages/ui-design-system` (retiring `SceneStage`/`HeroBackground`/`GlobalBackground`, adding `SegmentedControl` and `InteractiveRow`); migrate all ~115 `voxel-*` and ~36 legacy-ramp files; update `__root.tsx` topbar/footer, light-paper Vitest guards, and canonical docs/wiki (`[[entities/design-system]]`, `[[concepts/design-variant-budget]]`, `[[concepts/living-scene-backdrops]]`, `[[concepts/homepage-live-arena]]`).

## Non-goals
- Phase 2 flagship layout redesigns (`/`, `/portfolios/$portfolioId`, `/lab`, `/chat`) beyond token/primitive/chrome parity
- Dark mode toggle or `backdrop-blur` glass chrome
- Backend API, engine, or database changes

## Acceptance Criteria
- WHEN any route renders, THE SYSTEM SHALL load `Instrument Serif`, `Inter`, and `JetBrains Mono` on `#FDFCF9` ground with `#1E1B2E` ink and 0 `voxel-*` or Cedar Ridge classes.
- WHEN `Button`, `Badge`, `Card`, `Input`, `Select`, `Table`, `Skeleton`, `SegmentedControl`, or `InteractiveRow` renders, THE SYSTEM SHALL use flat paper surfaces, `1px` `border-rule`, `4-8px` radii (or `rounded-full` exception pills), deep `ink` primary CTAs, and pine/terracotta/amber strictly for financial/statistical states.
- WHEN the global topbar renders in `__root.tsx`, THE SYSTEM SHALL display the `Benchify` serif wordmark (`/`), text links (`Portfolios`, `Chat`, `Lab`, `Methodology`), and Login/Account in a sticky `bg-ground border-b border-rule` bar.
- WHEN `contrast-audit.test.tsx`, `design-variant-budget.test.tsx`, `design-standardization.test.tsx`, `page-surface-conventions.test.tsx`, and `table-cell-tone.test.tsx` run, THE SYSTEM SHALL enforce light-paper WCAG contrast, the 5-tier editorial type scale, max-2 primitive variants, and zero `voxel-*`/legacy-ramp residue.
- WHEN `wiki_lint.py` runs, THE SYSTEM SHALL pass with `.agents/rules/design-spec.md`, `apps/web/AGENTS.md`, `PRODUCT.md`, `MOTION.md`, and affected `wiki/` pages reconciled.

## Permitted Paths
- `packages/ui-design-system/src/**`
- `apps/web/src/**`
- `.agents/rules/design-spec.md`, `apps/web/AGENTS.md`, `PRODUCT.md`, `MOTION.md`
- `wiki/**`, `specs/editorial-design-system/**`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/*`, `.github/workflows/*`, `packages/config/*`

## Verification Commands
- `pnpm biome check`
- `pnpm --filter web typecheck && pnpm build:web`
- `cd apps/web && pnpm test --maxWorkers=4`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
