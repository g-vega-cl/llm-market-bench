# Homepage Awe Audit Fixes

## Objective
Apply all quiet-intensity `awe` audit fixes to `/` so typography, chart gutters, concentric surfaces, controls, press transitions, layout stability, mobile touch targets, and trade-side labels pass an independent cold `awe` review with zero remaining issues.

## Metric
- `motion_lint.mjs`: 0 errors, 0 warnings.
- `./.agents/skills/verify/scripts/verify.sh --web` and `wiki_lint.py` pass.
- Live Chromium QA at `1280x900` and `360x800`: zero document overflow, zero clipped SVG axis labels, concentric radii (`8px` card / `6px` slot / `4px` small button), >= 44px coarse-pointer touch targets on homepage controls, zero faux-bold 700 weights on loaded 400/500/600 fonts, and independent cold `awe` reviewer returns `PASS` with 0 `BLOCKING` issues.

## Invariants
- Presentation-only edits under `apps/web/` and `packages/ui-design-system/`; zero API, RPC, DB, or engine changes.
- Every displayed number comes from existing payloads; keep `SpBenchmarkStrip` below `HomepageHeaderBar` and keep `ArenaLegendGrid` single-row fixed height (`h-10` on fine pointers) to prevent replay CLS.
- Grounded in `wiki/concepts/homepage-live-arena.md`, `PRODUCT.md`, and `.agents/rules/design-spec.md`: single light warm newsprint palette, zero shadows/gradients/blur/glass/tooltips, `1 quiet` intensity.

## Simplest Acceptable Version
Fix the 9 audited defects across `Button.tsx`, `app.css`, and the homepage leaderboard components with colocated TDD assertions, then verify in real Chromium and loop with a cold `awe` reviewer until clean.

## Non-goals
- No redesign of chart data model, cohort eligibility rules, or trust-table default ranking.
- No scroll-reveal animations, hover lift, or glass/parallax effects.

## Acceptance Criteria
- WHEN viewing `/`, `180D All Portfolios vs SPY` and `Trade Receipts` headings render `type-headline-md` (400 Instrument Serif, never faux-bold 14px).
- WHEN rendering the 180D chart, `PAD_LEFT = 54` keeps `+10.5%` / `-10.5%` Y-axis labels inside `x >= 0`.
- WHEN interacting with `SideFilterToggle` and `All`/`LLMs`/`System`, each uses `SegmentedControl` (`role="tablist"`); the Trade Receipts `Playhead`/`Latest` control is removed because the tape follows the chart playhead.
- WHEN pressing `Button`, `transform` is included in `transition-[...]` at `150ms` `ease-out` (`motion-reduce:active:scale-100`).
- WHEN nesting `.paper-slot` inside `.paper-card` and `Button size="sm"` inside `.paper-slot`, radii step down concentrically (`8px` card -> `6px` slot -> `4px` small button).
- WHEN hydrating `CohortDistributionPlot`, skeleton height matches `PLOT_HEIGHT` (`140px`); toggling `Replay 180D`/`Pause` keeps stable button and readout widths.
- WHEN viewing `SpBenchmarkStrip` and `HomepageHeaderBar`, no `sm:` breakpoint or uppercase tracking-wider eyebrow appears, and SPY Today/Week use 2-decimal `tabular-nums` without raw `|` pipes.
- WHEN `COVER` fills appear in `ArenaReceiptsTape`, they render `info` badges and are counted separately from sells.
- WHEN viewing `/` on coarse pointers (`360x800`), homepage action controls/links meet 44px hit height (`pointer-coarse:min-h-11`), and the non-interactive `›` span next to the legend is removed.

## Permitted Paths
- `packages/ui-design-system/src/primitives/Button.tsx`
- `packages/ui-design-system/src/primitives/SegmentedControl.tsx`
- `packages/ui-design-system/src/primitives/Select.tsx`
- `apps/web/src/styles/app.css`
- `apps/web/src/features/leaderboard/components/*`
- `apps/web/src/features/leaderboard/pages/LeaderboardPage.tsx`
- `apps/web/src/features/leaderboard/pages/LeaderboardPage.test.tsx`
- `apps/web/src/test/design-standardization.test.tsx`
- `specs/homepage-awe-audit/SPEC.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `apps/engine/*`, `.github/workflows/*`

## Verification Commands
- `cd apps/web && pnpm exec vitest run --maxWorkers=4 src/features/leaderboard src/test/design-standardization.test.tsx src/test/design-variant-budget.test.tsx src/test/page-surface-conventions.test.tsx src/test/contrast-audit.test.tsx`
- `./.agents/skills/verify/scripts/verify.sh --web`
