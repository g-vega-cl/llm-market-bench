---
trigger: glob
globs: "apps/web/**/*.tsx, apps/web/**/*.ts, apps/web/**/*.css, packages/ui-design-system/**/*.tsx, packages/ui-design-system/**/*.ts, packages/ui-design-system/**/*.css"
description: Benchify editorial light-paper design specification for apps/web and ui-design-system
---

# Benchify Editorial Design Spec

Single light newsprint theme for `apps/web` and `packages/ui-design-system` (banned tokens and surface rules are enforced by `design-variant-budget.test.tsx` and `page-surface-conventions.test.tsx`).

## 1. Palette & Flat Paper

- Tokens: `ground` `#FDFCF9`, `parchment` `#FAF6EE`, `stone` `#F5F2EB`, `surface` `#FFFFFF`, `ink` `#1E1B2E`, `on-ink` `#FDFCF9`, `muted` `#5C586E`, `rule` `#E5E0D5`, `pine` `#166534`, `terracotta` `#B8371F`, `amber` `#92400E`, `info` `#2B5B84`.
- Depth via 1px `border-rule` hairlines and tonal shifts only (no shadows, glows, gradients, or `voxel-*`). Concentric radii (`rounded` 4px, `rounded-md` 6px, `rounded-lg` 8px); transitions `100-150ms cubic-bezier(0.23, 1, 0.32, 1)` under `prefers-reduced-motion`.

## 2. Typography

- `Instrument Serif` (400 display/headlines), `Inter` (400/500/600 UI/body), `JetBrains Mono` (400/500 `tabular-nums`). Prefer `.type-*` utilities; `/chat` uses one `sr-only` `<h1>`; browse routes use one visible `<h1>`.

## 3. Layout & Web Vitals

- CSS Grid/Flex only (`flex-wrap`, `repeat(auto-fit, minmax(min(100%, Xrem), 1fr))`, `basis-72`/`basis-96`, `min-w-0`, `min-h-svh`; no JS layout math except canvas/SVG boxes).
- Parents own spacing via `gap-*` (`mt-auto`/`ml-auto` ok); pass `withPadding={false}` on custom `PageLayout` pages; keep `maxWidth` stable across sibling tabs; persist filters in `validateSearch`/`useSearch`.
- Core Web Vitals p75: `LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1` (`[[concepts/core-web-vitals]]`). Use geometry-matched `Skeleton` and `Button[isLoading]`.

## 4. Primitives & Charts

- Use `@llm-market-bench/ui-design-system` (`Button`, `Card`, `Badge`, `SectionHeading`, `Table`, `Skeleton`, `SegmentedControl`, `InteractiveRow`); never nest `Card`s; at most one solid primary CTA per view.
- Zero floating tooltips, popovers, modals, or accordions: show details in-flow inside `bg-stone border border-rule rounded` slots.
- Print-ink charts: dashed `#1E1B2E` SPY baseline, `#166534` leader, `#E5E0D5` hairlines; always render 1-point series.

## 5. Tables & Copy

- Right-align numbers (`numeric`, `tabular-nums font-mono`), reserve `Badge` for exceptions/signals, mark halted/archived rows `isInactive`, set `tone="positive" | "negative" | "muted"` on `TableCell`.
- Plain factual copy from backend receipts (`PRODUCT.md`); reserve `—` for empty cells.
