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
| 1 | Arena sweep | Mount autoplay, **once per browser session** (`sessionStorage` `benchify:homepage-sweep-played`); Play/Replay restarts, scrubber seeks and pauses | Playhead, curve clips + head markers, legend, receipts tape | Clip rect position, head markers, state | 16s, linear (constant motion); 900ms pause at each Top-5 swap | 0 | **Autoplay** skipped entirely — opens on the final session; no flag consumed. A manual Play/Replay still runs the sweep | `LeaderboardPage` RAF clock + `advancePlaybackStep` |
| 2 | Swap swap-dwell | Playhead crosses a Top-5 membership change | Entering/exiting curves, `[IN]`/`[OUT]` labels, exit head ping | Curve opacity (exit 1→0.3→0.7 cycle + 200ms fade), ping opacity 1→0.3→1 | 900ms hold; fade 200ms `--ease-out`; ping 450ms `--ease-in-out`, once | 0 | Ping off; the 200ms curve-opacity fade is kept (opacity-only, comprehension cue) | `advancePlaybackStep` + `.arena-curve-fade` / `.arena-exit-ping` |
| 3 | Receipt card enter | The visible receipt list gains an id it did not have in the previous committed list | Only newly added receipt `<li>` cards | opacity 0→1 | 120ms `--ease-out` | 0 | Off (cards appear instantly) | `.tape-enter` class, computed per id during render (same commit as mount); `ArenaReceiptsTape` |
| 4 | Header stat swap | Visitor switches to a different 1D / 7D / 30D window (clicking the active window does nothing) | Cohort count, Best/Avg/Med, SPY value | opacity 0→1 | 120ms `--ease-out` | 0 | Off (instant swap) | `.header-stat-swap` on remounted spans after the first switch; `HomepageHeaderBar` |
| 5 | Voxel button press | Pointer press (`:active`) | `.voxel-btn`, `.voxel-btn--hero` | transform `translate(2px, 2px)`, box-shadow, background-color | `--dur-press` (100ms) `--ease-out`; colour `--dur-fade` ease | 0 | Unchanged — 2px press feedback (existing behaviour) | `app.css` utilities |
| 6 | Cedar Ridge footer scene | Pointer + scroll inside footer | 6 `.cr-layer` planes | `--cr-px` / `--cr-py` × `--cr-depth` translate; ambient loops | Pointer follow 180ms cubic-bezier; ambient loops 96–168s | 0 | `data-motion="reduced"` freezes loops; drift settles to centre | `useCedarRidgeDrift` + `cedar-ridge.css` (unchanged) |

## Not animating

- Chart values, header numbers, table cells and receipt text: no count-up/tween/reveal — users compare them at a glance.
- No scroll-reveal or entrance animation above the fold; first paint is the finished state (no LCP/CLS cost).
- No 3D tilt or pointer-tracked light on the chart, tape or audits table — decorative mouse-tracking belongs on a marketing page, not a data graph.
- No layout-property animation (`width`/`height`/`top`/`left`/`margin`/`padding`); no view transitions between data routes.
- No `backdrop-filter`, glass, rounded corners, tooltips, modals or accordions (design-spec §10/§12).

## Proof

- `motion_lint` on `apps/web/src` + `packages/ui-design-system/src`: 0 errors; homepage files carry 0 warnings.
- Perf trace over the 16s sweep at 1280×900: 60fps (p95 16.7ms frame time), 0 long tasks, 0 frames >33.4ms.
- Built-app checks (local `pnpm start`, headless Chromium, `benchify.dev` data):
  - Fresh visit: sweep runs from Session 1, dwells on swaps (`.arena-exit-ping` present), receipt cards enter with `.tape-enter`, settles at Session 80 / 80 with `Replay` ~36s after load (16s sweep + a 900ms dwell per Top-5 swap; live `benchify.dev` measurement), then stays put for a further 3s.
  - Reload in the same tab (`sessionStorage` flag set): opens on Session 80 / 80 with `Replay`; no rAF scheduled.
  - `prefers-reduced-motion: reduce` (fresh tab): opens on the final session, no flag written, no rAF scheduled; the CSS state fades report `animation: none`.
  - Header switch to 1D adds `.header-stat-swap` (`animation-name: state-fade-in`); clicking the active window does not; under reduced motion the class is present with `animation: none`.
  - Zero console errors or unhandled rejections; 360px viewport has `scrollWidth == clientWidth` (no horizontal overflow).
- Unit: `LeaderboardPage.test.tsx` covers one-shot settle, Replay restart, repeat visit, reduced motion, blocked storage; `ArenaReceiptsTape.test.tsx` covers only-newly-added cards; `HomepageHeaderBar.test.tsx` covers the fade-after-switch (not on first paint, not on the active window).
- Full verification log: `./.agents/skills/verify/scripts/verify.sh --web` → 211 test files / 1200 tests passed, render audit clean (320–1280px).
