---
tags: [design-system, ui, animation, performance, accessibility, voxel, atmosphere]
category: concept
---

# Living Scene Backdrops & Expressive Motion

Expressive animated backdrops are permitted across **major page heroes and parallax footers** while preserving legibility, Voxel geometry, and performance. The architecture separates sky, midground scenery, and independent procedural micro-entities into discrete layers, clips them inside contained stages, and protects foreground CTAs with opaque Matcha scrims — never glassmorphism blur — or with extended top atmospheric sky vignettes. This concept is codified in `.agents/rules/design-spec.md` §12 and implemented by the `SceneStage` / `HeroBackground` layouts plus the `atmosphere` utility in `packages/ui-design-system`.

## Core Principles

1. **Modular layered dioramas + ambient life** — Separate sky, midground scenery, and independent procedural micro-entities (clouds, fauna, footer sprites) into discrete layers. Never flat looping videos or static baked clips.
2. **Containment & CTA legibility (zero glassmorphism)** — Clip animated stages inside `SceneStage` / `HeroBackground` (`overflow-hidden isolate`) with hard scroll ceilings so motion never bleeds into data tables. Protect foreground UI either with opaque/semi-opaque Matcha surfaces (`.voxel-btn`, `.scene-scrim` / `.voxel-card`, never `backdrop-blur`) or with extended top atmospheric sky vignettes maintaining accessible contrast (`>= 4.5:1` AA / `>= 7:1` AAA) with central diorama sightlines clear of bright cloud slabs.
3. **Zero SSR/CSR flash & CLS invariance** — Route loaders (`apps/web/src/routes/index.tsx`, plus formerly the personality, builder, and recipe routes removed during the homepage consolidation) resolve the US Eastern market atmosphere (`resolveAtmospherePhase(new Date(), 'market-et')`) server-side and pass `initialAtmosphere` into `useDioramaStage(initialAtmosphere)`. CSS `.scene-atmosphere-*` gradients match `ATMOSPHERE_PALETTES` stops pixel-for-pixel, and `<canvas>` cross-fades in cleanly once the first frame paints so SSR and CSR never produce layout shifts or sky flashes. See [[concepts/cumulative-layout-shift]].
4. **Motion roles & bans** — Declare `data-motion-role`: `background` (calm ambient depth), `reactive` (bounded pointer/hover), or `story` (bounded scroll hero/footer). Full-page WebGL takeovers and scroll-jacking are prohibited on data routes.
5. **Resize resilience, perf & reduced motion** — Anchor parallax travel to container/`window.innerHeight` with resize invalidation (never document `maxScroll`). Use offscreen-baked canvas capped at `<= 30fps`, mark backdrops `aria-hidden="true"` + `pointer-events-none`, and honor `prefers-reduced-motion`.
6. **Small viewport height, never dynamic** — Full-height stages size against `svh` via the `SceneStage` `viewport` prop (`min-h-svh`), never `dvh`. A dynamic unit re-resolves as mobile browser toolbars collapse and expand, so the stage grows and shrinks under the user's thumb. `dvh`/`dvb`/`dvi`/`dvmin`/`dvmax` are banned across `apps/web` and `packages/ui-design-system/src` and enforced by `apps/web/src/test/page-surface-conventions.test.tsx` (see [[concepts/page-surface-conventions]]).

## SceneStage Layout Primitive

`packages/ui-design-system/src/layouts/SceneStage.tsx` is a spatially contained Voxel stage for multi-layered living-scene heroes and parallax footers. It enforces strict foreground/background separation.

### Props

| Prop | Type | Default | Behavior |
|---|---|---|---|
| `variant` | `'hero' \| 'footer'` | `'hero'` | Renders a `<section>` for heroes or a `<footer>` landmark for parallax footers. |
| `backdropMode` | `'stage' \| 'page'` | `'stage'` | Clips the world inside the stage band, or mounts it as a fixed full-viewport layer behind the page. |
| `viewport` | `boolean` | `false` | Hero-only. Emits `min-h-svh` plus `data-stage-viewport="true"` **instead of** the default `min-h-80`, so a full-viewport stage never resizes when mobile browser toolbars collapse. |
| `padding` | `'default' \| 'compact'` | `'default'` | Hero vertical spacing preset. `default` emits `px-6 py-12`; `compact` emits `px-6 pt-4 pb-6` so a hero CTA stays above the fold on a phone. |
| `atmosphere` | `AtmospherePhase` | `'dusk'` | Applies the matching `.scene-atmosphere-*` sky gradient. |
| `motionRole` | `'background' \| 'reactive' \| 'story'` | `'background'` | Emitted as `data-motion-role` for the motion taxonomy. |
| `scrim` | `'none' \| 'panel'` | `'none'` | When `'panel'`, wraps children in a `.scene-scrim .voxel-card` CTA protection panel. |
| `backdrop` | `React.ReactNode` | — | Rendered in a dedicated `aria-hidden` `pointer-events-none` layer behind children. Backdrops implement the shared `SceneBackdropProps` contract (`atmosphere`, `motion`, `className`) so a surface picks a world instead of inventing a prop shape. |
| `controls` | `React.ReactNode` | — | Accessible foreground HUD controls (`data-slot="scene-controls"`) anchored to the bottom-right stage corner outside `aria-hidden`. |
| `children` | `React.ReactNode` | — | Foreground content. |

### Exported Contracts

`SceneStage.tsx` also owns the types every backdrop and HUD shares, all re-exported from `packages/ui-design-system/src/index.ts`:

- **`SceneMotion`** — `'running' | 'paused' | 'reduced'`. The single derived motion state a scene has. `reduced` means the operating system asked for reduced motion, so the UI must never offer to un-freeze the scene.
- **`SceneBackdropProps`** — `{ atmosphere: AtmospherePhase; motion: SceneMotion; className?: string }`. The contract every `SceneStage` backdrop implements, so a new surface picks a world rather than inventing a third prop shape. `CedarRidgeBackdrop` extends it with its own `fauna` axis (`'walking' | 'standby'`), which keeps it assignable to the contract while letting the world read its surface schedule. (The earlier Garden and Personality backdrops were retired and deleted along with the personality, builder, and recipe routes.)
- **`SceneStagePadding`** — `'default' | 'compact'`, the closed set accepted by the `padding` prop.

### Structural Guarantees

- Root element carries `data-slot="scene-stage"`, `data-stage-variant`, `data-stage-viewport` (only when `viewport` is `true`), `data-backdrop-mode`, `data-atmosphere`, and `data-motion-role`, plus `relative isolate overflow-hidden rounded-none`.
- A hero stage emits `min-h-svh` when `viewport` is true and `min-h-80` otherwise, plus the `padding` preset (`px-6 py-12` for `default`, `px-6 pt-4 pb-6` for `compact`). A footer stage emits `min-h-44 px-6 py-8 border-t-2 border-voxel-bevel-hi`. Every one of these is a standard Tailwind utility — no custom stylesheet layout class exists.
- Backdrop layer (`data-slot="scene-backdrop"`) is `aria-hidden="true"`, `pointer-events-none`, `absolute inset-0 z-0 overflow-hidden`, and only rendered when `backdrop` is supplied.
- Foreground content sits in a `relative z-10 mx-auto w-full max-w-7xl min-w-0` wrapper.
- The scrim panel (`data-slot="scene-scrim"`) uses `scene-scrim voxel-card rounded-none p-6 min-w-0` and never `backdrop-blur`.
- The controls slot (`data-slot="scene-controls"`) is `pointer-events-auto absolute right-3 bottom-3 left-3 z-20 flex flex-wrap items-center justify-end gap-2`, rendered **outside** the `aria-hidden` backdrop layer so HUD buttons stay keyboard- and screen-reader-accessible.
- **`backdropMode="page"`** changes three of the four: the stage drops `isolate overflow-hidden` and the viewport band for `relative z-10` + padding only; the backdrop wrapper becomes `fixed top-0 right-0 left-0 h-lvh z-0 overflow-hidden` and carries the `.scene-atmosphere-*` sky (the stage must not paint one); and the controls slot becomes an in-flow `flex … justify-end` row inside the stage, under the card, so a floating HUD can never sit on top of the tab's own content. The host page is then responsible for putting its content in `relative z-10` layers. Bot detail pages do exactly this through `BotSceneShell`, which renders the world, a back link and the sub-nav, and deliberately passes no `controls` slot — the HUD sits in its header row so it does not create a separate band between the sub-nav and the panel.
- **The page-mode layer is pinned to the large viewport, never `inset-0`.** A fixed layer tracks the *layout* viewport, so every time a mobile browser hides or reveals its bottom toolbar (mid-scroll, on every fling) the layer changed height and every `%`-anchored plane in the world rescaled with it — measured on `/leaderboard` as a 20–35 px shift of the mountains, horizon and moon plus a 7 px growth of the floor band per 52 px of viewport change. `h-lvh` (large viewport) is stable per device and always at least as tall as the visible viewport, so it covers without a seam; `svh` is equally stable but leaves an uncovered band once the bar hides (measured 52 px of bare canvas), and `dvh` is the defect itself. A pinned height freezes every plane (rects identical across the same 52 px change). Because the layer is `fixed z-0`, anything static under it is painted over: the shared `SiteFooter` therefore carries `relative z-10`, without which the legal and analytics notices are unreadable at the end of every page-mode route.

## HeroBackground Layout

`packages/ui-design-system/src/layouts/HeroBackground.tsx` is a spatially contained Voxel hero stage built strictly from Matcha & Cedar semantic tokens with sharp 0px geometry, fluid padding (zero viewport breakpoints), a CSS dot-matrix horizon texture, and an optional living-scene backdrop slot.

### Props

| Prop | Type | Default | Behavior |
|---|---|---|---|
| `gradient` | `'electric' \| 'success' \| 'catalyst' \| 'ai'` | `'electric'` | Selects the semantic accent edge (`border-voxel-bevel-hi`, `border-success/40`, `border-accent/40`, `border-info/40`). |
| `atmosphere` | `AtmospherePhase` | — | When set, applies the matching `.scene-atmosphere-*` gradient and suppresses the gradient overlay. |
| `backdrop` | `React.ReactNode` | — | Rendered in a `data-slot="hero-backdrop"` `aria-hidden` layer. |
| `children` | `React.ReactNode` | — | Hero content. |

## Atmosphere Phases

`packages/ui-design-system/src/lib/atmosphere.ts` resolves the Matcha & Cedar atmospheric sky phase for a timestamp.

### Exports

- `ATMOSPHERE_PHASES` — `['dawn', 'daylight', 'dusk', 'after-hours'] as const`.
- `AtmospherePhase` — union type of the four phases.
- `AtmosphereClockMode` — `'market-et' | 'local'`.
- `resolveAtmospherePhase(date = new Date(), mode = 'market-et')` — returns the phase.

### Thresholds

**`market-et` (default, US Eastern via `Intl.DateTimeFormat` with `America/New_York`):**

| Phase | Window |
|---|---|
| `dawn` | 04:00–09:29 ET (pre-market) |
| `daylight` | 09:30–15:59 ET (regular session) |
| `dusk` | 16:00–19:59 ET (close & golden-hour twilight) |
| `after-hours` | 20:00–03:59 ET (overnight) |

**`local` (visitor timezone):**

| Phase | Window |
|---|---|
| `dawn` | 05:00–08:59 |
| `daylight` | 09:00–16:59 |
| `dusk` | 17:00–20:59 |
| `after-hours` | 21:00–04:59 |

Invalid `Date` values fall back deterministically to `'dusk'` in both modes. The ET formatter respects EST/EDT transitions.

### Atmosphere Palettes (`ATMOSPHERE_PALETTES`)

`packages/ui-design-system` exports `resolveAtmospherePhase`, synchronized with `.scene-atmosphere-*` in `apps/web/src/styles/app.css` for the four market-session atmospheres (`dawn`, `daylight`, `dusk`, `after-hours`).

## Retired Canvas & Quiz Backdrops

The earlier panoramic Cedar Sanctuary canvas diorama (Garden backdrop) and the quiz-specific compass silhouette diorama (Personality backdrop) were retired and deleted alongside the personality, builder, and recipe routes. Historical contract: both implemented `SceneBackdropProps` (`atmosphere`, `motion`, `className`) with no backdrop-owned pause toggle, settling whenever `motion !== 'running'` or OS `prefers-reduced-motion` was set.

## Cedar Ridge Layered Backdrop (`CedarRidgeBackdrop`)

`/` (`LeaderboardPage`) mounts a canvas-free world inside the `SceneStage` backdrop slot: `apps/web/src/features/home/backdrop/CedarRidgeBackdrop.tsx` renders six stacked DOM/CSS/SVG planes, so the page pays for no canvas, no GL context, and no offscreen baking while still reading as a living landscape. Its composition is horizon-first, with a ground plane pinned to the stage bottom edge and fauna walking along it.

### Composition

| Plane | Contents | `--cr-depth` |
|---|---|---|
| 0 | seven twinkling stars + `CedarMoon` stepped pixel disc | `0.05` |
| 1 | three drifting cloud slabs + a gliding bird | `0.12` |
| 2 | far mountain range with amber horizon haze | `0.20` |
| 3 | pine ridge + lookout tower (ladder, railings, lit cabin) | `0.36` |
| 4 | forest floor: lit band, dot matrix, near-fade gradient, swaying grass | `0.56` |
| 5 | meadow fauna via `CedarMeadowFauna`: lantern-bot, fox, four fireflies | `0.74` |

### Component decomposition

- `CedarRidgeBackdrop.tsx` — the `data-testid="cedar-ridge-backdrop"` root (`data-world="cedar-ridge"`) with the six `.cr-layer` planes, the `RIDGE` paint constant, and `SceneBackdropProps` plus this world's own `fauna?: 'walking' | 'standby'` (default `'walking'`), emitted as `data-fauna` alongside `data-atmosphere` and `data-motion`. Geometry lives in the component; surface colour comes from tokens (`--color-accent`, `--color-voxel-ink`, `--color-voxel-bevel-hi`, `--color-voxel-muted`, `--color-voxel-trough`, `bg-voxel-surface`).
- `CedarMoon.tsx` — a stepped 14×14 pixel moon drawn as `<rect>` rows (not a circle, so the silhouette matches the pixel-art world) with three craters in `--color-accent-dark`, wrapped in a `.cr-moon-halo` soft radial halo; root is `.cr-celestial`, which the atmosphere rules move vertically.
- `CedarMeadowFauna.tsx` — the plane-5 fauna: a left-patrolling lantern-bot (`cr-bot` + `cr-bot-glow`), a right-patrolling fox (`cr-fox` + `cr-fox-glow`), and four `.cr-firefly` dots (two solid `bg-accent`, two `cr-firefly--pale` at `bg-accent/70`) with staggered negative `animation-delay`s. Both SVGs are `aria-hidden` + `focusable="false"`.

### Drift and ambient loops

- `useCedarRidgeDrift.ts` samples pointer position and `window.scrollY` once per `requestAnimationFrame` and writes `transform: translate3d(dx, dy, 0)` directly onto each `.cr-layer` node (reading `data-depth` and `data-anchor-bottom` from the element) instead of mutating CSS custom properties on the backdrop root, avoiding full-subtree style recalculation on every frame. Constants: `POINTER_PX = 56` (pointer travel at depth 1, y at half strength), `SCROLL_PX = 18` (extra downward drift at full scroll), `SCROLL_RANGE_PX = 400` (scroll distance to reach full strength). It derives each offset from the last mouse pointer sample plus the current `scrollY` instead of accumulating it. Drift stops and transforms clear on coarse/touch pointers (`(hover: hover) and (pointer: fine)` is required), while offscreen via `IntersectionObserver`, while paused (`motion !== 'running'`), on `prefers-reduced-motion`, and when `document.hidden` is true on `visibilitychange`.
- **Plane 4 (forest floor) is anchored to the stage bottom** via `data-anchor-bottom="true"`. `applyLayerTransforms` pins `dy` to `0` for bottom-anchored layers while preserving horizontal pointer parallax, so the floor never lifts off the stage bottom during scroll to reveal a bright sky seam. The plane also overhangs the stage by 1px (`-bottom-px` + `h-[calc(14%+1px)]`) for device-pixel snapping, and the stage clips the overhang.
- Ambient loops and plane transition rules live in `apps/web/src/styles/cedar-ridge.css` (imported by `app.css` directly after Tailwind, wrapped in `@layer utilities` so the global sheet stays under the 800-line ceiling and the scene rules still outrank generated utilities): `cr-drift` (clouds, 96s/132s/168s with negative delays so the bank never starts bunched), `cr-glide` (bird), `cr-patrol-bot` / `cr-patrol-fox` (opposed patrols with a `scaleX` turn) plus their shared `cr-bob` gait, `cr-twinkle`, `cr-firefly`, `cr-sway`.
- Scene paint is token-derived, not retyped: `.cr-horizon-haze`, `.cr-moon-halo`, `.cr-bot-glow`, `.cr-fox-glow` build their radial/linear gradients with `color-mix(in oklab, var(--color-accent) …%, transparent)`; `.cr-near-fade` uses a fixed dark fade; `.cr-firefly` adds a `box-shadow` glow from `--color-accent` and `cr-firefly--pale` from `--color-accent-light`; `.cr-ground` paints the 24px radial dot matrix.
- `data-motion` on the root (`running` / `paused` / `reduced`) sets `animation-play-state: paused` for the whole subtree, so the HUD control freezes the world without unmounting it; the same state also resets `.cr-layer { will-change: auto }` so a frozen scene holds no compositor backing store. `@media (prefers-reduced-motion: reduce)` still kills the loops through the shared `.scene-backdrop` rule (and drops `will-change` on `.cr-layer`).
- `data-fauna` (`walking` / `standby`) is the **bot's own schedule read as motion**, not a second status surface: `standby` pauses the two patrols and their shared `.cr-bob` gait (the `steps(2, end)` hop the bot and fox walk with — it is not a separate ambient loop), drops the two `.cr-beacon` rects (tower window and the bot's antenna light) to `0.35` opacity, and leaves the rest of the world running — clouds, bird, stars, fireflies, grass. A paused bot still reads as a world with weather; only the walk and the beacon stop. No words are rendered here, so the header badge stays the single status owner. The beacon's 600ms opacity fade is itself suppressed under `[data-motion="paused"]`/`reduced`, so a visitor who froze the scene never sees the beacon animate underneath them.
- Atmosphere changes **exposure only** — star opacity (`0.65` default, `0.35` dawn, `0` daylight, `1` after-hours) and moon height (`-2.625rem` after-hours, `-4.5rem` daylight) via `.cedar-ridge[data-atmosphere=…]`, never geometry — so a sky cycle cannot reshuffle the composition.
- `cedar-ridge.css` also retains the `.build-stepper` container query rules (`container-type: inline-size` and `@container (max-width: 22rem)` hiding `.build-step-subtitle` visually while keeping it accessible).

## Motion Ownership (`useDioramaStage`)

`useDioramaStage` owns the only motion state a scene has: it derives `motion: SceneMotion` (`'running' | 'paused' | 'reduced'`) from the visitor's toggle and `prefers-reduced-motion` (via `useSyncExternalStore`, with a `false` server snapshot so hydration matches), and `SceneHudControls` renders from that. `reduced` means the OS asked for it, so the HUD reads "Motion: reduced" and the toggle is inert — offering "Pause motion" over an already-frozen scene is the bug this state removes. The query lives in the hook rather than in a backdrop because every host renders the same HUD; a backdrop that owned it could only fix its own page.

`toggleMotion()` cannot un-freeze a scene the OS froze: when `reduced` is true the setter returns the previous value, so the two sources can never disagree about whether the scene is moving.

`SceneHudControls` (`apps/web/src/features/home/backdrop/SceneHudControls.tsx`) takes `{ atmosphere, motion, onCycleAtmosphere, onTogglePaused }` and renders the sky switcher plus a motion toggle carrying `data-testid="motion-toggle"`, `data-motion={motion}`, and `aria-pressed={motion === 'paused'}`. Its label is `Pause motion` while running, `Play motion` while paused, and `Motion: reduced` (with `disabled`) under the OS preference.

`CedarRidgeBackdrop` reads `motion` from that prop and sets `data-motion` so CSS freezes its loops and `useCedarRidgeDrift` clears layer transforms. Its `fauna` axis is a surface input rather than a motion state; `motion` still outranks it because a frozen scene pauses everything.

## CSS Foundations (`apps/web/src/styles/app.css`)

- `.voxel-dot-matrix` — radial-gradient dot texture at 20px spacing.
- `.scene-atmosphere-dawn` / `-daylight` / `-dusk` / `-after-hours` — layered Matcha & Cedar CSS backgrounds combining the extended top contrast vignette (to ~86% height), bottom radial horizon glow, and linear sky stops matching `ATMOSPHERE_PALETTES`.
- `.scene-scrim` — semi-opaque Matcha backing (`rgba(20, 28, 24, 0.88)`), zero `backdrop-blur`.
- Hero & footer sizing live directly on `SceneStage` as Tailwind utilities (`min-h-80` default vs `viewport` -> `min-h-svh`, `padding="default" | "compact"` -> `px-6 py-12` vs `px-6 pt-4 pb-6`, footer `min-h-44`) — no custom CSS height/padding classes exist in `app.css` or `cedar-ridge.css`. The bot header omits `viewport` and runs `backdropMode="page"` so the world stays fixed (`fixed top-0 right-0 left-0 h-lvh z-0`) and the tab panel starts 24 px under the card.
- **No dynamic viewport units or custom layout CSS** — `dvh`/`dvb`/`dvi`/`dvmin`/`dvmax` utilities are banned repo-wide, and apps/web/src/styles/*.css cannot declare layout sizing rules (`min-height`, `max-height`, `margin`, `padding-block`, `padding-inline`, `--nav-height`, `calc(...vh...)`); enforced by `apps/web/src/test/page-surface-conventions.test.tsx`. See [[concepts/page-surface-conventions]].
- `.cedar-ridge .cr-layer` carries a `180ms cubic-bezier(0.2, 0, 0, 1)` transform transition and `will-change: transform`; `useCedarRidgeDrift` writes `translate3d(dx, dy, 0)` directly onto each plane, keeping `dy` at `0` when `data-anchor-bottom="true"`. `.cedar-ridge[data-motion="paused"] *` and `[data-motion="reduced"] *` pause every ambient loop and reset `.cr-layer { will-change: auto }`.
- `@media (prefers-reduced-motion: reduce)` disables animation/transition on `.scene-backdrop` and descendants and drops `will-change` on `.cr-layer`.

## Testing & Verification

- `packages/ui-design-system/src/lib/atmosphere.test.ts` — verifies all four phases, EST/EDT boundaries, local-mode thresholds, and `NaN` fallback to `dusk`.
- `apps/web/src/test/scene-stage.test.tsx` — verifies hero/footer landmarks, default `dusk` atmosphere, `data-motion-role`, `aria-hidden` backdrop, scrim panel without `backdrop-blur`, `HeroBackground` atmosphere/backdrop slots, wrapped `controls` slot, and the `viewport` / `padding="compact"` Tailwind props (`data-stage-viewport="true"`, `min-h-svh`, `pt-4 pb-6`, no `min-h-80` or `py-12`).
- `apps/web/src/test/page-surface-conventions.test.tsx` — verifies `PageLayout` padding opt-out, action-surface `sr-only` `<h1>` conventions, zero dynamic viewport units (`dvh`/`dvb`/`dvi`/`dvmin`/`dvmax`), and zero custom layout CSS in apps/web/src/styles/*.css.
- `apps/web/src/features/home/backdrop/useDioramaStage.test.tsx` — verifies the derived motion state: starts `running`, toggles to `paused` and back, the OS preference outranks the visitor toggle (`reduced` survives `toggleMotion()`), and `cycleAtmosphere()` advances the SSR-resolved atmosphere (`dusk` → `after-hours`).
- `apps/web/src/features/home/backdrop/SceneHudControls.test.tsx` — verifies the HUD motion toggle per state: `Pause motion` with `aria-pressed="false"` while running, `Play motion` with `aria-pressed="true"` while paused, and `Motion: reduced` + `disabled` + `data-motion="reduced"` under the OS preference; also asserts the sky switcher label (`Sky: After-Hours`).
- `apps/web/src/features/home/backdrop/CedarRidgeBackdrop.test.tsx` — verifies the six `.cr-layer` planes, `data-world="cedar-ridge"` / `data-atmosphere` / `data-motion`, the moon plus bot, fox and four fireflies, atmosphere passthrough for all four phases, motion passthrough (`running` / `paused` / `reduced`), the fauna axis (defaults to `walking`, flips to `standby`, two `.cr-beacon` rects present), direct `translate3d(...)` layer transforms on fine pointers, bottom-anchored `dy = 0`, zero drift while paused/reduced/offscreen, and settle on `visibilitychange` while hidden.
- Note: the former HomeCtaPage, PersonalityQuizPage, and BuilderChatPanel tests were removed along with the retired personality, builder, and recipe routes.
- `apps/web/src/shared/auth/components/Auth.test.tsx` — verifies the sign-in card sits on `flex-1` with no `dvh`-derived height and no fixed overlay.

## Related

- [[entities/design-system]] — the shared UI design system and its component inventory
- [[concepts/cumulative-layout-shift]] — zero SSR/CSR divergence and visual stability rules
- [[concepts/page-surface-conventions]] — the `svh`-only viewport rule and its enforcement test
- [[concepts/rendering-strategies]] — SSR, Hybrid SSR, and CSR architecture
- [[concepts/fluent-responsive-design]] — fluid, breakpoint-free layout conventions
- [[entities/web-app]] — the TanStack Start client dashboard
- [[concepts/homepage-live-arena]] — `/` Arena composition hosting `CedarRidgeBackdrop`
