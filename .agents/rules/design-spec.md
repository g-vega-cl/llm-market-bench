---
trigger: glob
globs: "**/*.tsx, **/*.ts, **/*.css"
description: Canonical Benchify web design specification and styling rules
---

# Benchify design specification

Canonical UI rules for `apps/web` & `packages/ui-design-system`.

## 1. CSS-first layout

1. **Grid/Flex over JS**: Use `grid`, `flex`, `flex-wrap`, `items-stretch`, `justify-between`. Never use `window.innerWidth`, `matchMedia`, or `ResizeObserver` for layout, except `<canvas>`/WebGL and CSS-px SVG charts reading their own box.
2. **No inline `style` for design**: Use Tailwind grids (`grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))]`) and tokens (`text-success`, `text-danger`, `text-voxel-muted`, `bg-voxel-trough`). `style` only for runtime percentages (`width: `${percent}%``).
3. **CSS pseudo-classes over JS**: Use `:hover`, `:active`, `:focus-within`, `group-hover:`, `.voxel-btn:active` instead of hover state listeners or JS loops.

## 2. Fluent responsive design

1. **No viewport breakpoints**: Ban `sm:`/`md:`/`lg:`/`xl:`/`2xl:` and `@media (min-width: ...)` for layout switches; use `flex-wrap` and `repeat(auto-fit, minmax(min(100%, Xrem), 1fr))`.
2. **Equal-height grids**: Pair `items-stretch` on grid parents with `h-full flex flex-col justify-between` on child `Card`s; ban `items-end` / `min-h-[...]`.
3. **Master-detail**: Wrap `flex flex-wrap gap-6 items-start min-w-0 w-full` around `flex-1 basis-72 min-w-0` + `flex-[3] basis-96 min-w-0 flex flex-col gap-4`.
4. **No pixel widths or `dvh`**: Ban `w-[320px]`, `min-w-72`, `dvh`/`dvb`. Use `rem` tokens (`basis-72`, `basis-96`) and intrinsic height.

## 3. Parent-owns-spacing

1. **No child margins**: Children never use `m-*`, `mt-*`, `mb-*`, `ml-*`, `mr-*`, `space-y-*`, `space-x-*`. Parents own spacing via `gap-*`.
2. **Gap scale**: `gap-2` (8px inline/pairs), `gap-4` (16px stacks/toolbars), `gap-6` (24px grids/sections; `gap-8` on top-level `PageLayout` only).
3. **Edge anchors**: Only `mt-auto` (card footers) and `ml-auto` (trailing toolbar items) allowed.
4. **PageLayout padding**: Default `withPadding` sets `px-6 md:px-12 py-8 md:py-12`. Custom pages pass `withPadding={false}` + explicit padding; never mix `p-*`/`px-*`/`py-*`/`pt-*`/`pb-*` with default `withPadding`.

## 4. Strict 3-combination typography budget

| Tier | Tokens | Scope |
| :--- | :--- | :--- |
| **Tier 1** | `text-lg font-bold`, `.type-heading` | Browse titles (§4a), `h2`, `SectionHeading`, hero metrics (`font-mono tabular-nums`). |
| **Tier 2** | `text-sm font-bold`, `.type-control` | Buttons, card titles, `SubHeading`, `Label`, `Input`, `Select`, `TableHead`, `Badge`. |
| **Tier 3** | `text-xs font-normal`, `.type-body` | Body copy, `TableCell`, timestamps, traces. |

Ban `text-base`, `text-2xl`..`text-7xl`, `text-[9px]`/`text-[10px]`, and `font-medium`..`font-black`.

### 4a. Page titles

- **Action surfaces** (`/chat`): Zero visible title blocks above the first control; one `sr-only` `<h1>` matching `<title>` per branch.
- **Browse surfaces**: One visible `h1`/`SectionHeading` plus at most one description line (`page-surface-conventions.test.tsx`).

### 4b. Primary action front and center

1. **Top slot = task + CTA**: At 360px, only a compact status/banner precedes the primary input/CTA.
2. **Context below**: Roadmaps, chips, history, coverage note, and secondary links sit below the CTA across all sub-states.
3. **Form & commit flows**: Anchor totals/summaries directly above the commit button; match real financial app conventions instead of inventing layouts.

## 5. Tactile Matcha & Cedar / Cheddar Voxel geometry

1. **Sharp Voxel**: `rounded-none` (ban `rounded-md`/`xl`/`2xl`/`full`). `.voxel-card` has 2px bevels (`border-voxel-bevel-hi` top/left, `-lo` bottom/right) + `4px 4px 0` shadow; `.voxel-trough` inverts bevels; `.voxel-btn` presses `translate(2px, 2px)`.
2. **Tonal depth**: Reserve bevels/`4px` shadows for `.voxel-card`/`.voxel-btn`. Use flat fills (`bg-voxel-trough`/`surface`/`elevated`) or hairlines inside; never nest borders. Zero `backdrop-blur`.
3. **Palette**: Canvas `#141c18`, Card `#1d2822`, Elevated `#26362e`, Trough `#101713`, Ink `#f2ead3`, Muted `#9eb0a3`, `accent` `#f0a830`, `success` `#68d391`, `danger` `#e56b55`, `info` `#7ab89e`.
4. **WCAG AAA (`>= 7:1`)**: Solid `bg-accent` uses `text-voxel-trough`; badge dots use `gap-1.5`.
5. **No emojis**: Text and square pixels only.
6. **No colored left borders**: Ban `border-l-2`/`4`/`8` stripes (`design-variant-budget.test.tsx`). Use neutral dividers or `.voxel-trough`; keep 2-sided bevels (`border-t-* border-l-*`).

## 6. Information density & layout budgets

1. **Topbar**: Compact nav (Home, Strategies/Chat, Lab/Portfolios) + `Login`/`Logout` at `h-9`. No sidebars.
2. **Budgets**: Max 3 vertical blocks/page; max 3 stats/row or card slot.
3. **Flat layout**: Never nest `.voxel-card` inside `.voxel-card` (use `.voxel-trough`). Zero collapsibles; move secondary telemetry to `/lab`.
4. **Critique, then delete more**: Run a subtraction pass to cut greetings, decorative KPIs, source subtext, and unused filter tabs; keep `PRODUCT.md` receipts and caveats.

## 7. Loading states, CLS prevention & zero spinners

1. **SSR & `keepPreviousData`**: Prefer `fallback={null}` and `placeholderData: keepPreviousData` on tab/timeframe switches.
2. **One skeleton, zero spinners**: Use `Skeleton`/`LoadingBoundary` (`rounded-none`, `animate-pulse motion-reduce:animate-none`, `aria-hidden="true"`). Match final row/card geometry (no generic bars/mismatched grids) and never flash empty states ("No X yet") before load settles. Ban `LoadingSpinner`/`animate-spin`; use `Button[isLoading]` (`aria-busy="true"`).
3. **No optimistic mutations**: Wait for server confirmation (`Button[isLoading]`, `ErrorCard`); retain last valid payload on transient disconnects.
4. **Stability**: Keep auxiliary tabs below tables/charts; gate volatile CTAs/badges with `isQuerySettled(queries, isTransitionPending)` (`lib/query-client.tsx`).
5. **Core Web Vitals**: p75 `LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1` via 3-tier JS loading (`[[concepts/core-web-vitals]]`).
6. **Fixed controls**: Never reveal controls after first keystroke (mount disabled/omit). One height tier per action group; fixed-height scrollable textareas (`h-24 overflow-y-auto`).
7. **Reserve media/chart space**: Give hero images, media, and charts explicit `aspect-*` or height containers before load so content never shifts.

## 8. Overflow & text wrapping

1. Set `min-w-0` on flex children and `1fr` tracks.
2. `<pre>`: `whitespace-pre-wrap break-words`. Hashes/UUIDs/snake_case: `break-all`.
3. Formula bars: `wordBreak: 'break-word'`, `overflowWrap: 'anywhere'`, `overflowX: 'auto'`.

## 9. Mobile text rows

1. Meta rows use `flex flex-wrap items-baseline gap-x-* gap-y-1` + child `min-w-0`; never pair `justify-between` with `items-center` without `flex-wrap`.
2. Wrap each label, timestamp, and `•` + value in `whitespace-nowrap`; apply `min-w-0 truncate` or `break-words` to handles/emails.
3. Verify touched rows at 360px and assert `flex-wrap` / `whitespace-nowrap` in tests.

## 10. Zero floating tooltips & popovers

1. Ban floating tooltips, poppers, popovers, HTML `title`, and SVG `<title>` hovers.
2. Inspect points in-flow inside `.voxel-trough`, inspector bars, or bottom drawers. Markers need `tabindex="0"`, `role="button"`, `aria-label`, `Enter`/`Space` + click handlers.
3. **Planning gate**: No tooltips, modals (never nested), or accordions; use inline controls inside a single `.voxel-trough`/workspace flow.

## 11. Data-driven tables

1. **Right-align numbers**: Numeric/date cells and matching `TableHead` use `align="right"` (`numeric`) and `tabular-nums font-mono`.
2. **Left-align text**: Tickers, names, handles, prompts use `align="left"` with `min-w-0` + `truncate`/`break-words`.
3. **Badges are for exceptions**: Routine/default states (`ACTIVE`, `READY`, `CLOSED`, `HOLD`, `ON TIME`, `DELIVERED`) render plain text; reserve `Badge` for exceptions/alerts and active signals (`HALTED`, `DELAYED`, `BUY`/`SELL`).
4. **Inactive rows**: Pass `isInactive` on `TableRow` for halted, archived, or disabled rows; keep non-interactive.
5. **Cell clarification**: Click truncated cells/formulas to inspect in-flow below the table.
6. **Full row clickable**: Make navigable rows full-row click/keyboard targets with hover fill and trailing `>` chevron instead of "View" links.

## 12. Living scene backdrops & expressive motion

1. **Layered dioramas**: Split sky, midground, and sprites into layers; ban flat video loops (`[[concepts/living-scene-backdrops]]`).
2. **Containment**: Clip in `SceneStage`/`HeroBackground` (`overflow-hidden isolate`); protect CTAs with `.voxel-btn`, `.scene-scrim`, `.voxel-card`, or sky vignettes (`>= 4.5:1`), never `backdrop-blur`. `backdropMode="page"` uses fixed `z-0 h-lvh` + `z-10` content (no `100vh`/`dvh`).
3. **Atmosphere & motion**: Use `.scene-atmosphere-{dawn|daylight|dusk|after-hours}` + `resolveAtmospherePhase(date, mode)` (`America/New_York` default, SSR `'dusk'`). Declare `data-motion-role` (`background`/`reactive`/`story`); ban WebGL takeovers/scroll-jacking on data routes.
4. **Perf & a11y**: Anchor parallax to container/`window.innerHeight` with resize invalidation, cap `<= 30fps`, add `aria-hidden="true"` + `pointer-events-none`, honor `prefers-reduced-motion`.

## 13. Motivated telemetry, eyebrows & UI microcopy

1. **Motivated pulse**: Limit `animate-pulse` (ban `animate-ping`, `.live-dot`, `pulse-live`) to `Skeleton`, `Button[isLoading]`, and active `isLoading`/`isStreaming`; never static badges.
2. **Exception badges only**: Never show badges/dots for perpetual defaults (`ACTIVE`, `READY`, `DELIVERED`).
3. **No decorative eyebrows**: Reserve `font-mono` for numbers, tickers, timestamps, and code (never `// 01` kickers).
4. **Plain copy & delete extra text**: Use functional labels ("Files", "Backups", "Deleted files"), strip intros, helper blurbs, CTA disclaimers, plumbing jargon, and buzzwords (`design-variant-budget.test.tsx`). Keep `PRODUCT.md` receipts and caveats.
