---
trigger: glob
globs: "**/*.tsx, **/*.ts, **/*.css"
description: Canonical Benchify editorial web design specification and styling rules
---

# Benchify editorial design specification

Canonical UI rules for `apps/web` and `packages/ui-design-system`. Single-theme light warm newsprint palette blending FT Alphaville, The New York Times, and Apple product craft.

## 1. CSS-first layout

1. **Grid/Flex over JS**: Use `grid`, `flex`, `flex-wrap`, `items-stretch`, `justify-between`. Never use `window.innerWidth`, `matchMedia`, or `ResizeObserver` for layout, except `<canvas>`/WebGL and CSS-px SVG charts reading their own box.
2. **No inline `style` for design**: Use Tailwind grids (`grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))]`) and editorial tokens (`text-pine`, `text-terracotta`, `text-muted`, `bg-stone`). `style` only for runtime percentages (`width: `${percent}%``).
3. **CSS pseudo-classes over JS**: Use `:hover`, `:active`, `:focus-within`, `group-hover:`.

## 2. Fluent responsive design

1. **No viewport breakpoints for layout switches**: Use `flex-wrap` and `repeat(auto-fit, minmax(min(100%, Xrem), 1fr))`.
2. **Equal-height grids**: Pair `items-stretch` on grid parents with `h-full flex flex-col justify-between` on child `Card`s.
3. **Master-detail**: Wrap `flex flex-wrap gap-6 items-start min-w-0 w-full` around `flex-1 basis-72 min-w-0` + `flex-[3] basis-96 min-w-0 flex flex-col gap-4`.
4. **No pixel widths or `dvh`**: Ban `dvh`/`dvb`/`dvi`/`dvmin`/`dvmax`. Use `rem` tokens (`basis-72`, `basis-96`) and intrinsic height (`min-h-svh`). Verify fluid reflow across `360px`/`390px` through `1440px` (default `/qa` captures: `360x800` and `1280x900`).

## 3. Parent-owns-spacing

1. **No child margins**: Prefer parent `gap-*` (`gap-2`, `gap-4`, `gap-6`, `gap-8` on top-level `PageLayout`).
2. **Edge anchors**: `mt-auto` (card footers) and `ml-auto` (trailing toolbar items) are permitted.
3. **PageLayout padding**: Default `withPadding` sets `px-6 py-8`. Custom pages pass `withPadding={false}` + explicit padding.
4. **Exact edge alignment**: Snap headings, labels, inputs, and controls to shared edges with consistent `gap-*` rhythm; avoid slight horizontal or vertical offsets.

## 4. 5-tier editorial typography

Loaded fonts: `Instrument Serif` (400), `Inter` (400, 500, 600), `JetBrains Mono` (400, 500).

| Tier | Token / Class | Spec | Scope |
| :--- | :--- | :--- | :--- |
| **Display** | `.type-display` | `Instrument Serif` `clamp(30px, 4vw, 44px)` / `1.1` / `400` | Broadsheet masthead `<h1>` on `/` |
| **Headline** | `.type-headline`, `.type-headline-md` | `Instrument Serif` `28px/34px` or `22px/28px` / `400` | `SectionHeading`, card/dossier `<h2>` |
| **Title / Label** | `.type-title`, `.type-label`, `.type-label-sm` | `Inter` `16px/600` · `13px/500` · `12px/500` | Buttons, nav links, `Label`, `TableHead`, `Badge` |
| **Body** | `.type-body`, `.type-body-sm` | `Inter` `15px/24px` · `13px/20px` / `400` | Prose, descriptions, methodology |
| **Mono** | `.type-mono-lg`, `.type-mono`, `.type-mono-sm` | `JetBrains Mono` `18px/500` · `13px/400` · `12px/400` (`tabular-nums`) | Returns, metrics, timestamps, hashes |

Ban `font-light`/`extrabold`/`black`, `text-[9px]`/`text-[10px]`, and `text-5xl`..`text-7xl`. Prefer `.type-*` editorial utilities over ad-hoc Tailwind size classes so pages stay on the 5-tier scale.

### 4a. Page titles

- **Action surfaces** (`/chat`): Zero visible title blocks above the first control; one `sr-only` `<h1>` matching `<title>`.
- **Browse surfaces**: One visible `h1` / broadsheet masthead plus at most one description line (`page-surface-conventions.test.tsx`).

## 5. Warm newsprint palette and Apple craft geometry

1. **Palette (single light theme, zero `dark:`)**:
   - Ground `#FDFCF9` (`bg-ground`), Parchment `#FAF6EE` (`bg-parchment`), Stone `#F5F2EB` (`bg-stone`), Surface `#FFFFFF` (`bg-surface`)
   - Ink `#1E1B2E` (`text-ink`, `bg-ink` primary CTAs), On-Ink `#FDFCF9` (`text-on-ink`), Muted `#5C586E` (`text-muted`), Rule `#E5E0D5` (`border-rule`)
   - Pine `#166534` / `#ECFDF5` (`pine` / `pine-tint`), Terracotta `#B8371F` / `#FEF2F2` (`terracotta` / `terracotta-tint`), Amber `#92400E` / `#FFFBEB` (`amber` / `amber-tint`), Info `#2B5B84` / `#EFF6FF` (`info` / `info-tint`)
2. **Flat paper depth**: 1px `border-rule` hairlines, quiet tonal shifts (`surface` / `parchment` / `stone`), zero drop shadows (`shadow-*`, `drop-shadow*`), zero glows, zero gradients (`bg-gradient-*`, `linear-gradient`, `radial-gradient`), zero decorative grid backgrounds, zero `backdrop-blur`, zero `voxel-*` bevels, zero Cedar Ridge backdrops.
3. **Radii & nested corners**: Tailwind v4 scale is `rounded` / `rounded-sm` (`4px` inputs/segments), `rounded-md` (`6px` buttons/panels), `rounded-lg` (`8px` large containers), `rounded-full` (exception badges and rank circles). Match nested corners concentrically (`inner ≈ max(0, outer - padding)`).
4. **Motion**: `100-150ms` `cubic-bezier(0.23, 1, 0.32, 1)` transitions and `active:scale-[0.98]` button feedback, disabled under `prefers-reduced-motion`. Do not use slow staggered fade-ins that delay content; reserve brief fades for state changes only.
5. **No colored left borders**: Ban new `border-l-2`/`4`/`8` stripes (`design-variant-budget.test.tsx`).
6. **Hairline scrollbars**: Never show wide classic scrollbar tracks with arrow buttons. Scrollable panes inherit the thin `rule`-colored scrollbar in `app.css`; horizontal chip/tab strips use `.scrollbar-hide`. Do not use undefined classes like `scrollbar-thin` or `scrollbar-none`.

## 6. Global chrome and layout budgets

1. **Topbar**: Sticky `bg-ground border-b border-rule` with `Benchify` serif wordmark (`/`), plain text links (`Portfolios`, `Chat`, `Lab`, `Methodology`), and `Login`/`Logout`.
2. **Max-2 variants**: `Button` (`solid | outline`), `Badge` (`solid | soft`), `Card` (`default | outlined`).
3. **Segmented controls, interactive rows & arrows**: Use `SegmentedControl` (stone track + white active segment) and `InteractiveRow` (full-row clickable/keyboard target with subtle `hover:bg-parchment` wash and trailing `›` chevron) instead of raw `<button>` tags. Reserve `›` for drill-down rows and `↗` for external links; omit decorative `→` arrows on standard action buttons.
4. **Anti-clutter, width & action discipline**: Do not nest `Card` inside `Card`, and prefer whitespace, alignment, and light `border-rule` dividers over boxed-in outlines (use flat `bg-stone border border-rule rounded` slots only when containment is needed). Keep `PageLayout` `maxWidth` identical across sibling tabs/views so layouts never shift during navigation (intentional class widths: `xl` tables, `md` reading/composer views, `sm` legal). Keep at most one solid primary CTA per view where possible, distinguish destructive actions with `colorScheme="danger"`, and prevent duplicate submissions via `Button[isLoading]`/disabled state.
5. **URL state**: Persist browse/audit tabs, filters, sorting, and pagination in route `validateSearch`/`useSearch` so refreshes and shared links restore the same view.

## 7. Loading states, CLS prevention & zero spinners

1. Use `Skeleton` (`text | block | card | row`, `animate-pulse motion-reduce:animate-none`, `aria-hidden="true"`) and `LoadingBoundary`.
2. Ban `LoadingSpinner` and `animate-spin`; use `Button[isLoading]` (`aria-busy="true"`).
3. Enforce Core Web Vitals p75 `LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1` ([[concepts/core-web-vitals]]).

## 8. Zero floating tooltips & print-ink charts

1. Ban floating tooltips, popovers, HTML `title`, SVG `<title>`, nested modals, accordions, and toast popups for obvious, immediate state changes (like toggles). Inspect points in-flow inside `bg-stone border border-rule rounded` slots.
2. Charts use the editorial print-ink palette: dashed `#1E1B2E` SPY baseline, `#166534` leader, `#2B5B84` / `#9B2C2C` / `#B45309` / `#6B3FA0` series inks on `#E5E0D5` hairlines. Prefer straight line segments and square markers where discrete points matter, and always render isolated single-value points instead of dropping 1-point series.

## 9. Data-driven tables & anti-slop microcopy

1. Right-align numbers (`align="right"` / `numeric`, `tabular-nums font-mono`) with matching decimal places within each column. Left-align text. Write dates and numbers one uniform way across every row (e.g. `Jan 4, 2027` and `$1,250.00`).
2. Reserve `Badge` for exceptions/alerts and directional signals (`HALTED`, `DECAYING`, `BUY`/`SELL`). Routine defaults render plain text.
3. Ban decorative emojis, AI sparkle icons (`✨` or SVG sparkles), illustrated/vector photo placeholders (use real photographs when media is needed), decorative eyebrow labels (pill eyebrows, `// 01` monospace tags, or uppercase tracking-wider labels above self-explanatory headings), decorative numbering (`01`, `02`, `03`) on unordered feature lists (number only real sequential steps), fake pulsing telemetry (`animate-ping`, `.live-dot`, dots on static statuses like `LIVE TRACKING`), and startup marketing buzzwords (`seamlessly`, `effortless`, `game-changing`, `supercharge`, `unlock`, `elevate`, `cutting-edge`).
4. **Action labels, errors & punctuation**: Buttons name the concrete verb-noun action (never `Submit`, `OK`, `Confirm`, or `Click here`). Error states name the exact cause and a direct recovery action (avoid vague `Oops`, `Something went wrong`, or generic `Try again`). Use straight quotes/apostrophes (`"`/`'`) and avoid pilcrows (`¶`) and em dashes (`—`) in prose and titles; reserve `—` strictly for empty table cells.
5. **No invented numbers**: Never use ticking counters, placeholder vanity stats, or fabricated metrics. Every number must trace to backend data, receipts, or disclosed formulas (`PRODUCT.md`).
6. **Consistent plain terms & icon names**: Use plain customer-facing language (no internal plumbing or robotic jargon) and one term per concept across sibling routes, avoid unnecessary `uppercase` styling on prose/headings, and keep accessible names on brand logos and icon-only controls (`aria-label`).
