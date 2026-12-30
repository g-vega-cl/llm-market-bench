---
trigger: glob
globs: "apps/web/**/*.tsx, apps/web/**/*.ts, apps/web/**/*.css, packages/ui-design-system/**/*.tsx, packages/ui-design-system/**/*.ts, packages/ui-design-system/**/*.css"
description: Benchify editorial light-paper design specification for apps/web and ui-design-system
---

# Benchify Editorial Design Spec

Canonical UI rules for `apps/web` and `packages/ui-design-system`. Single light newsprint theme.

## 1. Palette, Surfaces & Radii

- **Tokens (zero `dark:`)**: `ground` `#FDFCF9`, `parchment` `#FAF6EE`, `stone` `#F5F2EB`, `surface` `#FFFFFF`, `ink` `#1E1B2E`, `on-ink` `#FDFCF9`, `muted` `#5C586E`, `rule` `#E5E0D5`, `pine` `#166534`, `terracotta` `#B8371F`, `amber` `#92400E`, `info` `#2B5B84`.
- **Flat paper depth**: 1px `border-rule` hairlines and tonal shifts only. Ban drop shadows, glows, gradients, `backdrop-blur`, `voxel-*` bevels, and `border-l-*` stripes.
- **Radii & motion**: `rounded`/`rounded-sm` (4px), `rounded-md` (6px), `rounded-lg` (8px), `rounded-full` (badges). Match nested corners concentrically. Transitions: `100-150ms cubic-bezier(0.23, 1, 0.32, 1)`, disabled under `prefers-reduced-motion`.

## 2. Typography & Headings

- **Fonts**: `Instrument Serif` (400 display/headlines), `Inter` (400/500/600 UI & body), `JetBrains Mono` (400/500 `tabular-nums` numbers/hashes). Prefer `.type-*` classes; ban `font-light`/`extrabold`/`black`, `text-[9px]`/`text-[10px]`, and `text-5xl`..`text-7xl`.
- **Titles**: Action routes (`/chat`) use one `sr-only` `<h1>` above the input. Browse routes use one visible `<h1>` and at most one description line.

## 3. Layout, Spacing & Web Vitals

- **CSS-first fluid layout**: Use `flex-wrap`, `repeat(auto-fit, minmax(min(100%, Xrem), 1fr))`, `basis-72`/`basis-96`, `min-w-0`, and `min-h-svh`. Ban JS layout listeners (`window.innerWidth`, `matchMedia`, `ResizeObserver` except `<canvas>`/SVG chart boxes), viewport breakpoints for layout switches, and `dvh`.
- **Spacing & chrome**: Parents own spacing via `gap-*` (no child exterior margins except `mt-auto`/`ml-auto`). Use `PageLayout` `withPadding={false}` for custom pages; keep `maxWidth` identical across sibling views; persist filters/tabs in route `validateSearch`/`useSearch`.
- **Core Web Vitals**: Enforce p75 `LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1` (`[[concepts/core-web-vitals]]`). Use geometry-matched `Skeleton` and `Button[isLoading]`; ban spinners and `animate-spin`.

## 4. Primitives, Inspection & Charts

- **Design system**: Use `@llm-market-bench/ui-design-system` (`Button`, `Card`, `Badge`, `SectionHeading`, `Table`, `Skeleton`, `SegmentedControl`, `InteractiveRow`). Max-2 variants (`Button` solid/outline, `Badge` solid/soft, `Card` default/outlined); never nest `Card` inside `Card`; at most one solid primary CTA per view.
- **In-flow inspection**: Ban floating tooltips, popovers, HTML `title`, SVG `<title>`, modals, and accordions. Show details in-flow inside `bg-stone border border-rule rounded` slots.
- **Charts**: Dashed `#1E1B2E` SPY baseline, `#166534` leader, `#2B5B84`/`#9B2C2C`/`#B45309`/`#6B3FA0` series on `#E5E0D5` hairlines; always render 1-point series.

## 5. Tables & Copy

- Right-align numbers (`numeric`, `tabular-nums font-mono`), reserve `Badge` for exceptions/signals, pass `isInactive` on halted/archived rows, and set `tone="positive" | "negative" | "muted"` on `TableCell`.
- Plain customer-facing copy grounded in real backend data (`PRODUCT.md`). Ban emojis, sparkle icons, decorative eyebrows/numbers, fake pulsing telemetry, vague button/error text, and invented numbers. Reserve `—` for empty table cells.
