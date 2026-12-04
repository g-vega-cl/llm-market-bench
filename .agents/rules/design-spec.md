---
trigger: glob
globs: "**/*.tsx, **/*.ts, **/*.css"
description: Canonical Benchify web design specification and styling rules
---

# Benchify design specification

Canonical UI, layout, typography, Voxel geometry, color, and motion rules for `apps/web` and `packages/ui-design-system`.

## 1. CSS-first layout

1. **CSS Grid and Flexbox over JS**: Use `grid`, `flex`, `flex-wrap`, `items-stretch`, and `justify-between` for all 1D/2D layouts. Never use `window.innerWidth`, `matchMedia`, or `ResizeObserver` for columns, sizing, or stacking, except `<canvas>`/WebGL pixel buffers.
2. **Zero inline `style={{ ... }}` for design**: Express grids with Tailwind (`grid grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))]`) and colors with tokens (`text-success`, `text-danger`, `text-voxel-muted`, `bg-voxel-trough`). Only dynamic runtime percentages (`style={{ width: `${percent}%` }}`) may use `style`.
3. **CSS pseudo-classes over JS listeners**: Use `:hover`, `:active`, `:focus-within`, `group-hover:`, and `.voxel-btn:active` instead of `onMouseEnter`/`onMouseLeave` state or JS animation loops.

## 2. Fluent responsive design

1. **Zero viewport breakpoints**: Never use `sm:`, `md:`, `lg:`, `xl:`, `2xl:`, or `@media (min-width: ...)` to switch columns or toggle `flex-col`/`flex-row`. Use `flex-wrap` and `repeat(auto-fit, minmax(min(100%, Xrem), 1fr))`.
2. **Equal-height grids (`items-stretch`)**: Pair `items-stretch` on grid parents with `h-full flex flex-col justify-between` on child `Card` components; never use `items-end` or `min-h-[...]`.
3. **Master-detail pattern**:
   ```tsx
   <div className="flex flex-wrap gap-6 items-start min-w-0 w-full">
     <div className="w-full flex-1 basis-72 min-w-0">...</div>
     <div className="w-full flex-[3] basis-96 min-w-0 flex flex-col gap-4">...</div>
   </div>
   ```
4. **Zero pixel widths or `dvh` units**: Ban fixed widths (`w-[320px]`, `min-w-72`) and dynamic viewport units (`dvh`/`dvb`). Use `rem` tokens (`basis-72`, `basis-96`) and intrinsic height.

## 3. Parent-owns-spacing

1. **No exterior child margins**: Children never declare `m-*`, `mt-*`, `mb-*`, `ml-*`, `mr-*`, `space-y-*`, or `space-x-*`. Parents own spacing via `flex gap-*` and `grid gap-*`.
2. **3-step gap scale**: `gap-2` (8px tags/stat pairs), `gap-4` (16px card stacks/toolbars), `gap-6` (24px card grids/sections; `gap-8` on top-level `PageLayout` only).
3. **Flex edge anchors**: Only `mt-auto` (pin card footers) and `ml-auto` (push trailing toolbar items) are allowed.
4. **PageLayout rhythm opt-out**: Default `withPadding` emits `px-6 md:px-12 py-8 md:py-12`. Custom-rhythm pages pass `withPadding={false}` and declare explicit horizontal and vertical padding. Never pass `p-*`/`px-*`/`py-*`/`pt-*`/`pb-*` while `withPadding` is true (`apps/web/src/test/page-surface-conventions.test.tsx`).

## 4. Strict 3-combination typography budget

| Tier | Tokens & Classes | Scope |
| :--- | :--- | :--- |
| **Tier 1** | `text-lg font-bold`, `.type-heading` (18px Bold) | Browse titles (§4a), `h2`, `SectionHeading`, hero metrics (`font-mono tabular-nums`). |
| **Tier 2** | `text-sm font-bold`, `.type-control` (14px Bold) | Buttons, card titles, `SubHeading`, `Label`, `Input`, `Select`, `TableHead`, `Badge`. |
| **Tier 3** | `text-xs font-normal`, `.type-body` (12px Normal) | Body copy, descriptions, `TableCell`, timestamps, thought traces. |

Ban `text-base`, `text-2xl`..`text-7xl`, arbitrary sizes (`text-[9px]`, `text-[10px]`), and `font-black`, `font-extrabold`, `font-semibold`, `font-medium`.

### 4a. Page titles

- **Action surfaces** (`/personality`, `/build`, `/chat`): Zero visible page-title blocks above the first control; keep exactly one `sr-only` `<h1>` matching `<title>` per reachable render branch. Below-the-fold headings may keep one-line subtitles.
- **Browse surfaces**: Keep one visible `h1` or `SectionHeading` plus at most one description line (`apps/web/src/test/page-surface-conventions.test.tsx`).

### 4b. Primary action front and center

1. **Top slot = active task + CTA**: At 360px, only a compact status indicator or active banner precedes the primary input or CTA.
2. **Context below**: Roadmaps, starter chips, prior history, the US-only coverage note and secondary links sit below the primary input/CTA.
3. **All sub-states**: Follow-up questions, alignment rounds and compiled workspaces keep the action above history and roadmaps.

## 5. Tactile Matcha & Cedar / Cheddar Voxel geometry

1. **Sharp Voxel geometry**: Use `rounded-none` (0px; ban `rounded-md`/`xl`/`2xl`/`full`). `.voxel-card` uses 2px bevels (`border-voxel-bevel-hi` top/left, `border-voxel-bevel-lo` bottom/right) + `4px 4px 0px var(--color-voxel-bevel-lo)` shadow. `.voxel-trough` inverts bevels. `.voxel-btn` depresses via `translate(2px, 2px)`.
2. **Palette tokens**: Canvas `bg-voxel-canvas` (`#141c18`), Card `bg-voxel-surface` (`#1d2822`), Elevated `bg-voxel-elevated` (`#26362e`), Trough `bg-voxel-trough` (`#101713`), Ink `text-voxel-ink` (`#f2ead3`), Muted `text-voxel-muted` (`#9eb0a3`), Cheddar `bg-accent`/`text-accent` (`#f0a830`), Signals `text-success` (`#68d391`), `text-danger` (`#e56b55`), `text-info` (`#7ab89e`).
3. **WCAG AAA (`>= 7:1`)**: Solid `bg-accent` tags require `text-voxel-trough` (never white). Badge dots use `gap-1.5` (never `mr-1.5`).
4. **Zero emojis**: Use crisp text and square pixel indicators in UI chrome.

## 6. Information density & layout budgets

1. **Topbar 3-item budget**: Show strictly `B` (Home), `Recipes`, and `Lab` at uniform `h-9 w-9` (`inline-flex items-center justify-center`), plus `Login`/`Logout` at `h-9`. Zero sidebars; Portfolios lives in `/lab`.
2. **Page 3-block budget**: Max 3 major vertical blocks per page.
3. **Row 3-stat budget**: Max 3 data points per row or card slot.
4. **Zero nested cards**: Never nest `.voxel-card` inside `.voxel-card`; use `.voxel-trough` slots inside cards.
5. **Zero collapsibles**: Render primary content flat and visible; move secondary telemetry to `/lab`.

## 7. Loading states, CLS prevention & zero spinners

1. **SSR & `keepPreviousData`**: Prefer SSR pre-hydration (`fallback={null}`) and `placeholderData: keepPreviousData` on tab/timeframe switches.
2. **Voxel skeletons, zero spinners**: Cold feeds use `Skeleton` or `LoadingBoundary` (`rounded-none`, `bg-voxel-trough`/`bg-voxel-elevated`, `animate-pulse motion-reduce:animate-none`, `aria-hidden="true"`). Ban `LoadingSpinner` and `animate-spin`; pending buttons use `Button[isLoading]` (`aria-busy="true"`).
3. **No optimistic mutations**: Wait for server confirmation with `Button[isLoading]` and `ErrorCard` on failure; ban speculative `onMutate` cache rewrites.
4. **In-memory fallback**: Retain last valid server payload on transient disconnects.
5. **Anchor stability**: Keep auxiliary tab panels below primary tables and hero charts.
6. **Query settlement**: Gate secondary action buttons and volatile badges with `isQuerySettled(queries, isTransitionPending)` from `apps/web/src/lib/query-client.tsx`.
7. **Core Web Vitals**: Enforce p75 `LCP <= 2.5s`, `INP <= 200ms`, and `CLS <= 0.1` (`https://web.dev/articles/vitals`) via 3-tier JS loading; see `[[concepts/core-web-vitals]]`.
8. **Controls never materialise**: a control that appears after the first keystroke is a shift: mount it disabled, or leave it out. `/build` has no `Clear`.
9. **One height tier per action group**: never a 36 px button beside a 40 px one; never a control whose label can wrap. A fixed-height caption may share the row with the one control it describes; a third item or a later-mounting sibling breaks it.
10. **Fixed-height inputs that scroll**: multi-line inputs are fixed height and scroll (`h-24` + `overflow-y-auto`); auto-growing textareas move every sibling below.

## 8. Overflow prevention & text wrapping

1. **Shrink tracks**: Set `min-w-0` on every flex child and `1fr` grid track.
2. **Preformatted blocks**: `<pre>` requires `whitespace-pre-wrap break-words`.
3. **Identifiers**: Snake_case tokens, hashes, and UUIDs use `break-all`.
4. **Formula bars**: Set `wordBreak: 'break-word'`, `overflowWrap: 'anywhere'`, and `overflowX: 'auto'`.

## 9. Mobile text rows

1. **Wrap meta rows**: Use `flex flex-wrap items-baseline gap-x-* gap-y-1` + child `min-w-0`; never pair `justify-between` with `items-center` without `flex-wrap`.
2. **Atomic spans**: Give each label, timestamp, and `•` + value span `whitespace-nowrap` so `•` is never stranded.
3. **Handles & emails**: Apply `min-w-0 truncate` or `break-words`.
4. **360px check**: Verify touched text rows at 360px width and assert `flex-wrap` / `whitespace-nowrap` in tests.

## 10. Zero floating tooltips & popovers

1. **Ban floating overlays**: Prohibit floating tooltips, poppers, popovers, HTML `title`, and SVG `<title>` hovers.
2. **In-flow `.voxel-trough` inspection**: Render point inspections inside a `.voxel-trough` slot, inspector bar, or bottom drawer. Interactive markers require `tabindex="0"`, `role="button"`, `aria-label`, and `Enter`/`Space` + click handlers.
3. **Planning gate**: Check UI proposals against this spec before `/plan` or `/grill-me`; never propose tooltips, modals, or accordions.

## 11. Data-driven tables

1. **Right-align numbers**: Numeric/date cells and matching `TableHead` require `align="right"` (`numeric`) and `tabular-nums font-mono`.
2. **Left-align text**: Tickers, names, handles, and prompts use `align="left"` with `min-w-0` + `truncate` or `break-words`.
3. **Enum badges**: Render bounded states (`BUY`/`SELL`, `ACTIVE`/`HALTED`/`CLOSED`, `HIGH`/`MED`/`LOW`) as `Badge`.
4. **Inactive rows**: Pass `isInactive` on `TableRow` for halted, archived, or disabled rows.
5. **Cell clarification**: Inspect truncated cells or formulas via click in an in-flow `.voxel-trough` bar/drawer below the table.

## 12. Living scene backdrops & expressive motion

1. **Layered dioramas**: Split sky, midground, and procedural sprites into layers; ban flat video loops (`[[concepts/living-scene-backdrops]]`).
2. **Containment & zero glassmorphism**: Clip inside `SceneStage`/`HeroBackground` (`overflow-hidden isolate`); protect CTAs with `.voxel-btn`, `.scene-scrim`, `.voxel-card`, or accessible sky vignettes (`>= 4.5:1` AA / `>= 7:1` AAA), never `backdrop-blur`. Exception: `backdropMode="page"` uses fixed `z-0` `h-lvh` world + `z-10` content without `100vh`/`dvh` wrappers (`wiki/concepts/living-scene-backdrops.md`).
3. **Atmosphere phases**: Use `.scene-atmosphere-{dawn|daylight|dusk|after-hours}` + `resolveAtmospherePhase(date, mode)` (`America/New_York` default, optional `'local'`, SSR default `'dusk'`).
4. **Motion roles**: Declare `data-motion-role` (`background`, `reactive`, `story`); ban full-page WebGL takeovers and scroll-jacking on data routes.
5. **Perf & reduced motion**: Anchor parallax to container/`window.innerHeight` with resize invalidation, cap at `<= 30fps`, set `aria-hidden="true"` + `pointer-events-none`, and honor `prefers-reduced-motion`.
