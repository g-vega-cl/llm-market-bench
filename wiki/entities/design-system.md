---
tags: [design-system, component-library, ui]
category: entity
---

# Design System

The `@llm-market-bench/ui-design-system` package provides the shared UI component library for Benchify. As of Phase 1 of the editorial overhaul (`specs/editorial-design-system/SPEC.md`), it implements a **single-theme light warm newsprint** aesthetic combining FT Alphaville, The New York Times, and Apple product craft.

## Warm Newsprint Palette (`apps/web/src/styles/app.css`)

- `ground` `#FDFCF9` — page canvas
- `parchment` `#FAF6EE` — subtle hover wash and secondary strip
- `stone` `#F5F2EB` — recessed slot, segmented control track, footer band
- `surface` `#FFFFFF` — card and table surface
- `ink` `#1E1B2E` — primary text, primary CTA fill (`bg-ink`), masthead rule
- `on-ink` `#FDFCF9` — text/icons on dark solid fills
- `muted` `#5C586E` — secondary text and metadata
- `rule` `#E5E0D5` — 1px hairline borders and dividers
- `pine` `#166534` / `pine-tint` `#ECFDF5` — positive returns, promoted, buy
- `terracotta` `#B8371F` / `terracotta-tint` `#FEF2F2` — negative returns, halted, sell
- `amber` `#92400E` / `amber-tint` `#FFFBEB` — threshold warnings
- `info` `#2B5B84` / `info-tint` `#EFF6FF` — slate print-ink informational accent

Print-ink chart palette: dashed `#1E1B2E` SPY baseline, `#166534` leader, `#2B5B84`, `#9B2C2C`, `#B45309`, `#6B3FA0`, `#A39E93` muted series.

## 5-Tier Editorial Typography

Loaded via Google Fonts in `apps/web/src/routes/__root.tsx`: `Instrument Serif` (400), `Inter` (400, 500, 600), and `JetBrains Mono` (400, 500).

- **Display** (`.type-display`): `Instrument Serif` `clamp(30px, 4vw, 44px)` / `1.1` / `400`
- **Headline** (`.type-headline`, `.type-headline-md`): `Instrument Serif` `28px/34px` or `22px/28px` / `400`
- **Title / Label** (`.type-title`, `.type-label`, `.type-label-sm`): `Inter` `16px/600` · `13px/500` · `12px/500`
- **Body** (`.type-body`, `.type-body-sm`): `Inter` `15px/24px` · `13px/20px` / `400`
- **Mono** (`.type-mono-lg`, `.type-mono`, `.type-mono-sm`): `JetBrains Mono` `18px/500` · `13px/400` · `12px/400` (`tabular-nums`)

## Exported Primitives, Patterns, and Layouts

- **Layouts**: `PageLayout` (default `px-6 py-8`; `withPadding={false}` for custom rhythm). Retired: `SceneStage`, `HeroBackground`, `GlobalBackground`, `resolveAtmospherePhase` (see [[concepts/living-scene-backdrops]] and [[entities/global-background]]).
- **Primitives**:
  - `Button` (`variant: 'solid' | 'outline'`, `size: 'sm' | 'md'`, deep `ink` primary fill, `active:scale-[0.98]`, `isLoading` pulsing dot + `aria-busy`)
  - `Badge` (`variant: 'solid' | 'soft'`, `rounded-full` exception pills with `pine-tint`/`terracotta-tint`/`amber-tint`)
  - `Card` (`variant: 'default' | 'outlined'`, crisp white surface or recessed stone slot)
  - `Input`, `Label`, `Select` (flat `border-rule` `rounded-sm` controls focusing to `border-ink`)
  - `Table` suite (`TableHeader`, `TableBody`, `TableRow`, `TableHead`, `TableCell` with `TABLE_CELL_TONES`: `positive` -> `text-pine`, `negative` -> `text-terracotta`, `muted` -> `text-muted`)
  - `Skeleton` (`text | block | card | row`, reduced-motion pulse, zero spinners)
  - `SegmentedControl` (Apple-style `role="tablist"` stone track with crisp white active segment)
  - `InteractiveRow` (full-row clickable/keyboard button surface with trailing `›` chevron)
- **Patterns**: `ConfidenceBar`, `EmptyState`, `ErrorCard` (uses DS `Button`), `LoadingBoundary`, `MetricTile`, `SectionHeading` (`Instrument Serif`), `SubHeading`.

## Governance & Tests

Enforced by `contrast-audit.test.tsx`, `design-variant-budget.test.tsx`, `design-standardization.test.tsx`, `page-surface-conventions.test.tsx`, `table-cell-tone.test.tsx`, and `no-native-tooltips.test.ts`. Zero `voxel-*`, zero `dark:`, zero `backdrop-blur`, zero `dvh`, zero floating tooltips, zero raw `<button>` in `apps/web`.

## Related

- [[entities/web-app]]
- [[concepts/design-variant-budget]]
- [[concepts/living-scene-backdrops]]
- [[concepts/in-flow-inspection]]
- [[concepts/page-surface-conventions]]
- [[concepts/homepage-live-arena]]
