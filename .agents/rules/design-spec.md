---
trigger: glob
globs: "**/*.tsx, **/*.ts, **/*.css"
description: Canonical Benchify web design specification and styling rules
---

# Benchify design specification

Canonical UI rules for `apps/web` & `packages/ui-design-system`.

## 1. CSS-first layout

1. **CSS Grid and Flexbox over JS**: Use `grid`, `flex`, `flex-wrap`, `items-stretch`, and `justify-between` for all 1D/2D layouts. Never use `window.innerWidth`, `matchMedia`, or `ResizeObserver` for columns, sizing, or stacking, except `<canvas>`/WebGL pixel buffers and SVG charts drawn in CSS px, which may read their own box (a scaled `viewBox` cannot hold 12px type).
2. **Zero inline `style={{ ... }}` for design**: Use Tailwind grids (`grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))]`) and tokens (`text-success`, `text-danger`, `text-voxel-muted`, `bg-voxel-trough`). `style` only for runtime percentages (`width: `${percent}%``).
3. **CSS pseudo-classes over JS listeners**: Use `:hover`, `:active`, `:focus-within`, `group-hover:`, and `.voxel-btn:active` instead of `onMouseEnter`/`onMouseLeave` state or JS animation loops.

## 2. Fluent responsive design

1. **Zero viewport breakpoints**: Ban `sm:`/`md:`/`lg:`/`xl:`/`2xl:` and `@media (min-width: ...)` for column or `flex-col`/`flex-row` switches. Use `flex-wrap` and `repeat(auto-fit, minmax(min(100%, Xrem), 1fr))`.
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
4. **PageLayout rhythm opt-out**: Default `withPadding` sets `px-6 md:px-12 py-8 md:py-12`. Custom pages pass `withPadding={false}` + explicit padding; never pass `p-*`/`px-*`/`py-*`/`pt-*`/`pb-*` with default `withPadding` (`page-surface-conventions.test.tsx`).

## 4. Strict 3-combination typography budget

| Tier | Tokens & Classes | Scope |
| :--- | :--- | :--- |
| **Tier 1** | `text-lg font-bold`, `.type-heading` (18px Bold) | Browse titles (§4a), `h2`, `SectionHeading`, hero metrics (`font-mono tabular-nums`). |
| **Tier 2** | `text-sm font-bold`, `.type-control` (14px Bold) | Buttons, card titles, `SubHeading`, `Label`, `Input`, `Select`, `TableHead`, `Badge`. |
| **Tier 3** | `text-xs font-normal`, `.type-body` (12px Normal) | Body copy, descriptions, `TableCell`, timestamps, thought traces. |

Ban `text-base`, `text-2xl`..`text-7xl`, `text-[9px]`/`text-[10px]`, and `font-medium`..`font-black`.

### 4a. Page titles

- **Action surfaces** (`/personality`, `/build`, `/chat`): Zero visible page-title blocks above the first control; keep exactly one `sr-only` `<h1>` matching `<title>` per reachable render branch. Below-the-fold headings may keep one-line subtitles.
- **Browse surfaces**: Keep one visible `h1` or `SectionHeading` plus at most one description line (`apps/web/src/test/page-surface-conventions.test.tsx`).

### 4b. Primary action front and center

1. **Top slot = active task + CTA**: At 360px, only a compact status indicator or active banner precedes the primary input or CTA.
2. **Context below**: Roadmaps, chips, history, coverage note, and secondary links sit below the primary input/CTA.
3. **All sub-states**: Follow-ups, alignment, and compiled workspaces keep action above history/roadmaps.

## 5. Tactile Matcha & Cedar / Cheddar Voxel geometry

1. **Sharp Voxel geometry**: `rounded-none` (ban `rounded-md`/`xl`/`2xl`/`full`). `.voxel-card` uses 2px bevels (`border-voxel-bevel-hi` top/left, `border-voxel-bevel-lo` bottom/right) + `4px 4px 0px` shadow. `.voxel-trough` inverts bevels; `.voxel-btn` depresses `translate(2px, 2px)`.
2. **Palette tokens**: Canvas `bg-voxel-canvas` (`#141c18`), Card `bg-voxel-surface` (`#1d2822`), Elevated `bg-voxel-elevated` (`#26362e`), Trough `bg-voxel-trough` (`#101713`), Ink `text-voxel-ink` (`#f2ead3`), Muted `text-voxel-muted` (`#9eb0a3`), Cheddar `bg-accent`/`text-accent` (`#f0a830`), Signals `text-success` (`#68d391`), `text-danger` (`#e56b55`), `text-info` (`#7ab89e`).
3. **WCAG AAA (`>= 7:1`)**: Solid `bg-accent` tags require `text-voxel-trough` (never white). Badge dots use `gap-1.5` (never `mr-1.5`).
4. **Zero emojis**: Crisp text and square pixel indicators.

## 6. Information density & layout budgets

1. **Topbar 3-item budget**: Show strictly `B` (Home), `Recipes`, and `Lab` at uniform `h-9 w-9`, plus `Login`/`Logout` at `h-9`. No sidebars; Portfolios in `/lab`.
2. **Page 3-block budget**: Max 3 major vertical blocks per page.
3. **Row 3-stat budget**: Max 3 data points per row or card slot.
4. **Zero nested cards**: Never nest `.voxel-card` inside `.voxel-card`; use `.voxel-trough` slots inside cards.
5. **Zero collapsibles**: Render primary content flat and visible; move secondary telemetry to `/lab`.

## 7. Loading states, CLS prevention & zero spinners

1. **SSR & `keepPreviousData`**: Prefer SSR pre-hydration (`fallback={null}`) and `placeholderData: keepPreviousData` on tab/timeframe switches.
2. **Voxel skeletons, zero spinners**: Use `Skeleton`/`LoadingBoundary` (`rounded-none`, `bg-voxel-trough`/`bg-voxel-elevated`, `animate-pulse motion-reduce:animate-none`, `aria-hidden="true"`). Ban `LoadingSpinner`/`animate-spin`; pending buttons use `Button[isLoading]` (`aria-busy="true"`).
3. **No optimistic mutations**: Wait for server confirmation (`Button[isLoading]`, `ErrorCard` on failure); ban speculative `onMutate` rewrites.
4. **In-memory fallback**: Retain last valid server payload on transient disconnects.
5. **Anchor stability**: Keep auxiliary tab panels below primary tables and hero charts.
6. **Query settlement**: Gate secondary CTAs/volatile badges with `isQuerySettled(queries, isTransitionPending)` (`lib/query-client.tsx`).
7. **Core Web Vitals**: Enforce p75 `LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1` via 3-tier JS loading (`[[concepts/core-web-vitals]]`).
8. **Controls never materialize**: Don't reveal controls after first keystroke (mount disabled or omit; `/build` has no `Clear`).
9. **One height tier per action group**: Never mix 36px/40px controls or wrapping labels; at most one fixed-height caption paired with its control.
10. **Fixed-height inputs**: Scroll multi-line inputs (`h-24 overflow-y-auto`); never auto-grow textareas.

## 8. Overflow & text wrapping

1. **Shrink tracks**: Set `min-w-0` on flex children and `1fr` tracks.
2. **Preformatted blocks**: `<pre>` needs `whitespace-pre-wrap break-words`.
3. **Identifiers**: Snake_case, hashes, and UUIDs use `break-all`.
4. **Formula bars**: Set `wordBreak: 'break-word'`, `overflowWrap: 'anywhere'`, `overflowX: 'auto'`.

## 9. Mobile text rows

1. **Wrap meta rows**: Use `flex flex-wrap items-baseline gap-x-* gap-y-1` + child `min-w-0`; never pair `justify-between` with `items-center` without `flex-wrap`.
2. **Atomic spans**: Give each label, timestamp, and `•` + value span `whitespace-nowrap` so `•` is never stranded.
3. **Handles & emails**: Apply `min-w-0 truncate` or `break-words`.
4. **360px check**: Verify touched text rows at 360px width and assert `flex-wrap` / `whitespace-nowrap` in tests.

## 10. Zero floating tooltips & popovers

1. **Ban floating overlays**: Prohibit floating tooltips, poppers, popovers, HTML `title`, and SVG `<title>` hovers.
2. **In-flow `.voxel-trough` inspection**: Render point inspections inside a `.voxel-trough` slot, inspector bar, or bottom drawer. Interactive markers require `tabindex="0"`, `role="button"`, `aria-label`, and `Enter`/`Space` + click handlers.
3. **Planning gate**: Check proposals against this spec before `/plan`/`/grill-me`; no tooltips, modals, or accordions.

## 11. Data-driven tables

1. **Right-align numbers**: Numeric/date cells and matching `TableHead` require `align="right"` (`numeric`) and `tabular-nums font-mono`.
2. **Left-align text**: Tickers, names, handles, and prompts use `align="left"` with `min-w-0` + `truncate` or `break-words`.
3. **Enum badges**: Render bounded states (`BUY`/`SELL`, `ACTIVE`/`HALTED`/`CLOSED`, `HIGH`/`MED`/`LOW`) as `Badge`.
4. **Inactive rows**: Pass `isInactive` on `TableRow` for halted, archived, or disabled rows.
5. **Cell clarification**: Inspect truncated cells or formulas via click in an in-flow `.voxel-trough` bar/drawer below the table.

## 12. Living scene backdrops & expressive motion

1. **Layered dioramas**: Split sky, midground, and procedural sprites into layers; ban flat video loops (`[[concepts/living-scene-backdrops]]`).
2. **Containment & zero glassmorphism**: Clip in `SceneStage`/`HeroBackground` (`overflow-hidden isolate`); protect CTAs with `.voxel-btn`, `.scene-scrim`, `.voxel-card`, or sky vignettes (`>= 4.5:1`), never `backdrop-blur`. `backdropMode="page"` uses fixed `z-0` `h-lvh` + `z-10` content without `100vh`/`dvh`.
3. **Atmosphere phases**: Use `.scene-atmosphere-{dawn|daylight|dusk|after-hours}` + `resolveAtmospherePhase(date, mode)` (`America/New_York` default, optional `'local'`, SSR default `'dusk'`).
4. **Motion roles**: Declare `data-motion-role` (`background`, `reactive`, `story`); ban full-page WebGL takeovers and scroll-jacking on data routes.
5. **Perf & reduced motion**: Anchor parallax to container/`window.innerHeight` with resize invalidation, cap at `<= 30fps`, set `aria-hidden="true"` + `pointer-events-none`, and honor `prefers-reduced-motion`.

## 13. Motivated telemetry, eyebrows & UI microcopy

1. **Motivated pulse only**: Limit `animate-pulse` (ban `animate-ping`, `.live-dot`, `pulse-live`) to `Skeleton`, `Button[isLoading]`, and active `isLoading`/`isStreaming` states; never static badges.
2. **Reserve badges for state**: Show status badges/dots only for non-default, critical, or changing states (not perpetual idle `READY`).
3. **Zero decorative eyebrows**: Use `font-mono` only for numbers, tickers, timestamps, and code — never decorative `// 01` kickers.
4. **Zero UI context leakage/fluff**: Describe user tasks/receipts (`PRODUCT.md`), never internal plumbing (`worker`, stack), redundant CTAs, or startup buzzwords (`design-variant-budget.test.tsx`).
