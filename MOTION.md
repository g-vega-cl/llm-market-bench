# Motion spec: homepage (`/`)

Intensity: **1 quiet** for the data body; **2 expressive** only for the 16s Arena replay and the footer `CedarRidgeBackdrop` scene.

Project constraints (`.agents/rules/design-spec.md`):
- §5/§12 — no glassmorphism / `backdrop-blur`, no rounded corners; living scenes are clipped inside `SceneStage` (hero/footer only).
- §10 — no floating tooltips, popovers, modals or accordions.
- §7.2 — zero spinners; Voxel skeletons only.
- §12.5 — every motion needs `prefers-reduced-motion`, backdrops `aria-hidden` + `pointer-events-none`.
- `PRODUCT.md` — proof in-flow; primary evidence above history/explainers.
- `awe` `emil/animate` gate — data the user is reading must not move for style; no entrance reveal above the fold.
- Budgets — `transform` / `opacity` / `clip-path` only; state/control motion ≤300ms (the 16s replay and its one-shot 450ms exit ping are explanatory playback inside the swap dwell); no scroll-jacking; no infinite decorative loops near content; one eye-drawing motion at a time.

Easing tokens (`apps/web/src/styles/app.css`, `@theme inline`):
`--ease-out: cubic-bezier(0.23, 1, 0.32, 1)` · `--ease-in-out: cubic-bezier(0.77, 0, 0.175, 1)` · durations `--dur-press: 100ms`, `--dur-fade: 120ms`, `--dur-state: 200ms`.

| # | Name | Trigger | Elements | Properties | Duration / easing | Offset | Reduced motion | Implementation |
| - | ---- | ------- | -------- | ---------- | ----------------- | ------ | -------------- | -------------- |
| 1 | Arena sweep | On-demand via `Replay 180D` / `Play` (opens settled on today's live session; scrubber seeks and pauses with pointer capture) | Playhead, curve clips + head markers, legend, receipts tape | Clip rect position, head markers, state | 16s, linear (constant motion); 900ms pause at each Top-5 swap | 0 | Opens on the final session (same as default); manual `Replay 180D` runs the sweep without exit ping | `LeaderboardPage` RAF clock + `advancePlaybackStep` |
| 2 | Swap dwell | Playhead crosses a Top-5 membership change | Entering/exiting curves, `[IN]`/`[OUT]` labels, exit head ping | Curve opacity (exit 1→0.3→0.7 cycle + 200ms fade), ping opacity 1→0.3→1 | 900ms hold; fade 200ms `--ease-out`; ping 450ms `--ease-in-out`, once | 0 | Ping off; the 200ms curve-opacity fade is kept (opacity-only, comprehension cue) | `advancePlaybackStep` + `.arena-curve-fade` / `.arena-exit-ping` |
| 3 | Legend hover isolation | Mouse hover (`pointerType === 'mouse'`) on an Arena legend item when no portfolio is click-selected | Non-hovered Arena curve groups | Curve group opacity (1→0.25) | 200ms `--ease-out` | 0 | Kept (opacity-only comprehension cue, zero movement) | `ArenaChartPanel` + `.arena-curve-fade` |
| 4 | Receipt card enter | The visible receipt list gains an id it did not have in the previous committed list | Only newly added receipt `<li>` cards | opacity 0→1 | 120ms `--ease-out` | 0 | Off (cards appear instantly) | `.tape-enter` class, computed per id during render (same commit as mount); `ArenaReceiptsTape` |
| 5 | Header stat swap | Visitor switches to a different 1D / 7D / 30D window (clicking the active window does nothing) | Cohort count, Best/Avg/Med, SPY value | opacity 0→1 | 120ms `--ease-out` | 0 | Off (instant swap) | `.header-stat-swap` on remounted spans after the first switch; `HomepageHeaderBar` |
| 6 | Voxel button press | Pointer press (`:active`) | `.voxel-btn`, `.voxel-btn--hero` | transform `translate(2px, 2px)`, box-shadow, background-color | `--dur-press` (100ms) `--ease-out`; colour `--dur-fade` ease; hero hover gated behind `(hover: hover) and (pointer: fine)` | 0 | Unchanged — 2px press feedback (existing behaviour) | `app.css` utilities |
| 7 | Cedar Ridge footer scene | Fine-pointer (`(hover: hover) and (pointer: fine)`) mouse + scroll while visible via `IntersectionObserver` | 6 `.cr-layer` planes | Direct per-layer `transform: translate3d(...)` (`data-depth`, `data-anchor-bottom`); ambient loops | Pointer follow 180ms cubic-bezier; ambient loops 96–168s | 0 | `data-motion="reduced"` freezes loops; transforms clear; coarse/touch pointers and offscreen stages skip drift | `useCedarRidgeDrift` + `cedar-ridge.css` |

## Not animating

- Chart values, header numbers, table cells and receipt text: no count-up/tween/reveal — users compare them at a glance.
- No scroll-reveal or entrance animation above the fold; first paint is the finished state (no LCP/CLS cost).
- No 3D tilt or pointer-tracked light on the chart, tape or audits table — decorative mouse-tracking belongs on a marketing page, not a data graph.
- No layout-property animation (`width`/`height`/`top`/`left`/`margin`/`padding`); no view transitions between data routes.
- No `backdrop-filter`, glass, rounded corners, tooltips, modals or accordions (design-spec §10/§12).

## Proof

- `motion_lint` on `apps/web/src/features/leaderboard`, `apps/web/src/features/home`, and `packages/ui-design-system/src`: 0 errors, 0 warnings (`StatPill.tsx` `transition-all` replaced with `transition-colors`).
- First load settles directly on today's live session with zero mount RAF work; `Replay 180D` runs the 16s sweep on demand, SVG scrub captures the pointer across bounds, mouse legend hover isolates the curve via `.arena-curve-fade`, and `CedarRidgeBackdrop` pauses offscreen via `IntersectionObserver` and writes direct layer transforms only on fine pointers.
- Unit + QA checks: verified via `./.agents/skills/verify/scripts/verify.sh --web` and live Chromium screenshots at `360x800` and `1280x900` (including `prefers-reduced-motion: reduce`).
