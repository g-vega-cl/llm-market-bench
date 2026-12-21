# Web Dead-Code Pruning, Design Token Polish, and A11y Fixes

## Objective
Remove ~1,600 LOC of dead post-redesign UI, add `tailwind-merge` to `cn()`, close the `contrast-audit.test.tsx` template-literal blind spot, and fix remaining design-spec and accessibility defects.

## Simplest Acceptable Version
Delete unreferenced legacy components/helpers (`LeaderboardCards`, `LeaderboardPlotLegend`, `LeaderboardSignificanceStrip`, `PortfolioComparisonChart`, `PortfolioComparisonSelector`, `chart-{axes,colors,model}.ts`, `fetch-top-plots.ts`, `ChatWidget`, `StatPill`, unused `comparisonFetchFn` and `user` props, unreachable guest chat path), check if `tailwind-merge` is already installed (only add if present in lockfile — NO unapproved new deps!), fix `contrast-audit.test.tsx` regex, fix `AuditsPage`, `ChatInterface` scrollbar, `app.css` unused `--color-glass-dark`, UUID 8-char fallbacks in Arena chrome, `PositionsTable` keyboard sort/expand, and `MemoryCard` modal semantics/in-flow panel per `design-spec.md`.

## Non-goals
- Do not add new npm dependencies without approval (if `tailwind-merge` is absent from `package.json`/lockfile, fix conflicting button/badge className overrides directly instead and note it in the report).
- Do not touch `apps/engine/`, `wiki/`, or `.agents/`.

## Acceptance Criteria
- WHEN production and test references to deleted dead components are searched, THE SYSTEM SHALL have zero dangling imports and full typecheck/build green.
- WHEN `contrast-audit.test.tsx` scans template-literal `Button`/`Badge` class overrides and `scrollbar-thumb-zinc-*` classes, THE SYSTEM SHALL catch legacy palette escapes.
- WHEN `PositionsTable` headers or expandable rows are operated with keyboard (Enter/Space) or `MemoryCard` detail is opened/closed, THE SYSTEM SHALL be keyboard-operable with `aria-sort`/`aria-expanded` and Escape/in-flow behavior compliant with `.agents/rules/design-spec.md`.
- WHEN `AuditsPage`, `ChatInterface`, `app.css`, and Arena chrome render, THE SYSTEM SHALL eliminate raw `zinc`/`--color-glass-dark`/UUID-slice drift.

## Permitted Paths
- `specs/web-dead-code-and-design-polish/SPEC.md`
- `apps/web/src/**`
- `packages/ui-design-system/src/**`

## Forbidden Red-Line Paths
- `package.json` / `pnpm-lock.yaml` (no unapproved new deps), `db/migrations/*`, `.github/workflows/*`, `apps/engine/*`, `wiki/*`

## Verification Commands
- `./.agents/skills/verify/scripts/verify.sh --web`
