# @llm-market-bench/ui-design-system

Shared UI component library for Benchify (`apps/web`). Powered by Tailwind CSS v4 and the single-theme **light warm newsprint** editorial design system (FT Alphaville + The New York Times + Apple product craft).

> [!IMPORTANT]
> Full design rules, 5-tier typography, responsive invariants, and banned UI patterns live in [`.agents/rules/design-spec.md`](../../.agents/rules/design-spec.md), [`PRODUCT.md`](../../PRODUCT.md), and [`wiki/entities/design-system.md`](../../wiki/entities/design-system.md).

## Philosophy

- **Single-theme light paper palette**: `ground` (`#FDFCF9`), `parchment` (`#FAF6EE`), `stone` (`#F5F2EB`), `surface` (`#FFFFFF`), `ink` (`#1E1B2E`), `on-ink` (`#FDFCF9`), `muted` (`#5C586E`), `rule` (`#E5E0D5`), plus semantic `pine`, `terracotta`, `amber`, and `info`. Zero `dark:` toggles, zero gradients, zero shadows, zero `backdrop-blur`, zero `voxel-*` tokens.
- **5-tier editorial typography**: `Instrument Serif` (400 display/headlines), `Inter` (400/500/600 titles, labels, body), `JetBrains Mono` (400/500 `tabular-nums` numbers, timestamps, hashes).
- **CSS-first fluid layout**: Use `grid`, `flex`, `flex-wrap`, `repeat(auto-fit, minmax(min(100%, Xrem), 1fr))`, and `min-h-svh`. Zero JS layout math and zero `dvh`.
- **Parent-owns-spacing**: Prefer parent `gap-*` (`gap-2`, `gap-4`, `gap-6`, `gap-8`). Only `mt-auto` and `ml-auto` are permitted on children.
- **Two-variant budget**: `Button` (`solid | outline`), `Badge` (`solid | soft`), and `Card` (`default | outlined`) expose at most two style variants, enforced by `apps/web/src/test/design-variant-budget.test.tsx`.
- **In-flow evidence**: Secondary details render inside `bg-stone border border-rule rounded` slots. Zero floating tooltips, popovers, HTML `title`, SVG `<title>`, nested modals, accordions, or spinners.

## Exports

### Primitives

| Component | Props & Behavior |
|---|---|
| `Button` | Deep `ink` primary CTA or hairline `outline` (`solid` \| `outline`, `sm` \| `md`), `active:scale-[0.98]`, and `isLoading` pulsing dot (`aria-busy="true"`). |
| `Badge` | Pill tag (`solid` \| `soft`, `rounded-full`, optional `showDot`) reserved for exceptions, alerts, and directional signals (`HALTED`, `BUY`/`SELL`). |
| `Card` | Flat paper container (`default` crisp white surface \| `outlined` recessed stone slot) with 1px `border-rule` hairline. |
| `Table` | Composable suite (`Table`, `TableHeader`, `TableBody`, `TableRow`, `TableHead`, `TableSortHead`, `TableCell`) with right-aligned `font-mono tabular-nums`, `isInactive`, and closed `tone` (`positive` \| `negative` \| `muted`). |
| `Input` / `Label` | Flat `rounded-sm border-rule bg-surface` input focusing to `border-ink` and `Inter` label. |
| `Select` | Flat `rounded-sm border-rule bg-surface` select in `Inter` body font with `isError` state. |
| `SegmentedControl` | Stone track (`role="tablist"`) with crisp white active segment and reserved border for zero shift. |
| `InteractiveRow` | Full-row clickable/keyboard button surface with flat paper hover/selected fill and trailing `›` chevron. |
| `Skeleton` | Geometry-matched placeholder (`text` \| `block` \| `card` \| `row`) with `motion-reduce:animate-none`. |

### Patterns

| Component | Purpose |
|---|---|
| `SectionHeading` | `Instrument Serif` `<h2>` (`.type-headline-md`). |
| `SubHeading` | `Inter` secondary `<h2>` with optional `withDivider` hairline and `rightElement`. |
| `ConfidenceBar` | Discrete segment bar inside a recessed stone slot. |
| `MetricTile` | Recessed `bg-stone border border-rule rounded` metric block. |
| `EmptyState` | Centered zero-data state with `.type-headline-md` title, `.type-body-sm` subtitle, and DS `Button` actions. |
| `LoadingBoundary` | Zero-spinner `Skeleton` loading wrapper (`fallback` slot). |
| `ErrorCard` | Terracotta-tinted error display card with DS `Button` retry. |

### Layouts & Utilities

| Export | Purpose |
|---|---|
| `PageLayout` | Shared content wrapper (`maxWidth`, default `px-6 py-8`; pass `withPadding={false}` to opt out). |
| `cn` | `clsx` helper (no `tailwind-merge`; use closed component props instead of overriding colors via `className`). |

## Usage

```tsx
import {
    Badge,
    Button,
    Card,
    PageLayout,
    SectionHeading,
    SegmentedControl,
} from '@llm-market-bench/ui-design-system';
```

Do not override `Button`, `Badge`, or `TableCell` colors through `className`; use `variant`, `colorScheme`, and `tone`.

## Key Files

- `src/index.ts` — public API barrel file
- `src/primitives/` — low-level UI atoms
- `src/patterns/` — composed UI patterns
- `src/layouts/` — `PageLayout` shell
- `src/lib/cn.ts` — class name helper
