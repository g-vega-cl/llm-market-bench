# Homepage Awe Polish

## Objective
Tighten above-the-fold proof hierarchy, settle the Arena on live standings by default, fix chart scrubbing and hover isolation, simplify the audits toolbar, and eliminate offscreen parallax and legacy CSS debt on `/`.

## Simplest Acceptable Version
Cut duplicate eligibility prose and dot-chained telemetry above the Arena chart, open settled on the latest session with an on-demand `Replay 180D` button, add pointer capture and desktop hover curve isolation to the chart, replace the 5-button verdict filter strip with one `Select`, pause `CedarRidgeBackdrop` offscreen with direct layer transforms, and remove unused banned CSS utilities.

## Non-goals
- No backend, database, RPC, or API changes.
- No glassmorphism, rounded corners, tooltips, modals, or viewport breakpoints.
- No new npm dependencies (`motion` stays uninstalled; pure CSS + SVG).
- No relocation of `CedarRidgeBackdrop` out of the `/` footer.

## Acceptance Criteria
- WHEN `/` mounts on any visit, THE SYSTEM SHALL render the Arena settled on the final live session with a `Replay 180D` button and schedule no mount RAF sweep.
- WHEN a visitor clicks `Replay 180D`, THE SYSTEM SHALL run the 16s one-shot sweep with 900ms swap dwells and settle on the final session.
- WHEN a visitor drags on the Arena SVG chart, THE SYSTEM SHALL capture the pointer so scrubbing continues if the pointer leaves the SVG bounds, and release on pointer up/cancel.
- WHEN a fine-pointer desktop visitor hovers a legend item (with no portfolio selected), THE SYSTEM SHALL isolate that curve and dim sibling curves via `.arena-curve-fade`.
- WHEN a visitor selects a portfolio in the legend, THE SYSTEM SHALL display the active filter inline inside the receipts header without mounting an extra block above the receipt list.
- WHEN `PortfolioTrustAuditsTable` renders, THE SYSTEM SHALL expose verdict-gate filtering via a single accessible `Select` beside the category and sort controls.
- WHEN `CedarRidgeBackdrop` is offscreen or on coarse-pointer touch devices, THE SYSTEM SHALL skip pointer/scroll drift writes; when active on fine pointers, it SHALL update `transform` directly on `.cr-layer` nodes without root CSS-variable recalc.
- WHEN `motion_lint` runs on `apps/web/src/features/leaderboard`, `apps/web/src/features/home`, and `packages/ui-design-system/src`, THE SYSTEM SHALL report 0 errors and 0 warnings.

## Permitted Paths
- `specs/homepage-awe-polish/SPEC.md`
- `MOTION.md`
- `apps/web/src/features/leaderboard/pages/LeaderboardPage.tsx`, `LeaderboardPage.test.tsx`
- `apps/web/src/features/leaderboard/components/ArenaChartPanel.tsx`, `ArenaChartPanel.test.tsx`, `ArenaChartSvg.tsx`
- `apps/web/src/features/leaderboard/components/ArenaReceiptsTape.tsx`, `ArenaReceiptsTape.test.tsx`
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.tsx`, `PortfolioTrustAuditsTable.test.tsx`
- `apps/web/src/features/home/backdrop/CedarRidgeBackdrop.tsx`, `CedarRidgeBackdrop.test.tsx`, `useCedarRidgeDrift.ts`
- `apps/web/src/styles/app.css`, `apps/web/src/styles/cedar-ridge.css`
- `packages/ui-design-system/src/patterns/StatPill.tsx`
- `wiki/entities/leaderboard.md`, `wiki/entities/design-system.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/*`, `.github/workflows/*`, `apps/web/src/routes/*`

## Verification Commands
- `pnpm biome check`
- `pnpm --filter web typecheck`
- `cd apps/web && pnpm exec vitest run --maxWorkers=4 src/features/leaderboard src/features/home/backdrop`
- `./.agents/skills/verify/scripts/verify.sh --web`
- `cd apps/engine && ./.venv/bin/python3 wiki_lint.py`
