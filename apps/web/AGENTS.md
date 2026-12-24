# Web & UI Rules (`apps/web/AGENTS.md`)

Loaded progressively when working inside `apps/web/` or `packages/ui-design-system/`. Read root `PRODUCT.md` ("show the receipts") and `.agents/rules/design-spec.md` before changing UI components or routes so copy and layout match the product spec.

## Zero Compute on Frontend

- `apps/web` is presentation-only: keep heavy portfolio aggregations, rolling Sharpe/drawdown math, and multi-table joins off the client so metrics stay fast and consistent across views.
- Pre-calculate and materialize derived metrics in `apps/engine` background pipelines or PostgreSQL views/RPCs (`[[concepts/zero-frontend-compute]]`), and project explicit scalar columns to strip pgvector `embedding` egress (`[[concepts/vector-egress-stripping]]`).

## Voxel Design System & Layout Invariants

- **Primitives & Theme**: Consume `@llm-market-bench/ui-design-system` primitives (`Button`, `Card`, `Badge`, `SectionHeading`, `Table`, `Skeleton`) in the single **Matcha & Cedar / Cheddar Voxel** dark theme (`rounded-none`, 2px directional bevels, recessed `.voxel-trough` slots).
- **Use X Instead of Y (Layout & Chrome Rules)**:
  | Use this | Instead of | Why |
  | :--- | :--- | :--- |
  | Single dark theme tokens & Tailwind utilities | `dark:` toggles, arbitrary brackets (`w-[240px]`, `bg-[#123]`), inline `style` (except dynamic `%` bar widths) | Keeps the Voxel palette and token audit deterministic |
  | `flex-wrap`, `repeat(auto-fit, minmax(min(100%, Xrem), 1fr))`, `basis-72`/`basis-96`, `min-w-0` | Viewport breakpoints (`sm:`, `md:`, `lg:`), `window.innerWidth`, `ResizeObserver` | Prevents CLS and holds up at 360px without JS layout thrash |
  | Parent `gap-2`, `gap-4`, `gap-6` (`mt-auto`/`ml-auto` only on children) | Child exterior margins (`m-*`, `mt-*`, `mb-*`, `space-y-*`) | Keeps components composable inside any parent container |
  | In-flow recessed `.voxel-trough` slots and single geometry-matched `Skeleton` | Floating tooltips, popovers, HTML `title`, SVG `<title>`, modals (never nested), accordions, `animate-spin`, pre-settlement empty flashes | Zero hidden chrome and zero layout shift on hover or load |
  | Neutral row dividers, plain functional copy, full-row click targets with `>` chevron | Colored left accent stripes (`border-l-2`/`4`/`8`), intro blurbs/helper disclaimers, "View" links, clever marketing labels | Cuts visual noise while keeping `PRODUCT.md` receipts and 2-sided bevels |
- **3-Tier Typography Budget**: Strictly `text-lg font-bold` (Tier 1), `text-sm font-bold` (Tier 2), and `text-xs font-normal` (Tier 3). Action routes (`/chat`) use a single `sr-only` `<h1>` and place the primary CTA above history/roadmaps.
- **Data-Driven Tables & CLS Settlement**: Right-align numeric cells and matching `TableHead` headers (`align="right"` or `numeric`, `tabular-nums font-mono`), reserve `Badge` for exceptions and active directional signals (`HALTED`, `DELAYED`, `BUY`/`SELL`) with plain text for routine defaults (`ACTIVE`, `READY`, `CLOSED`, `HOLD`), make navigable rows full-row click targets (`>` chevron), mark halted/archived rows `isInactive`, reserve media/chart space before load, avoid optimistic `onMutate` writes, and gate volatile secondary controls/badges with `isQuerySettled(queries, isTransitionPending)` from `apps/web/src/lib/query-client.tsx`.

## Web Verification

Run all four checks before marking frontend changes ready:
1. `pnpm biome check` (use `--write` to auto-fix)
2. `pnpm --filter web typecheck` (Vitest and Biome strip types without checking them)
3. `cd apps/web && pnpm test --maxWorkers=4` (including `page-surface-conventions`, `contrast-audit`, and `design-variant-budget`)
4. `/qa` live browser verification with multimodal screenshot capture and visual inspection (`.scratch/qa/` at `360x800` mobile and `1280x900` desktop) when modifying visual layouts or user flows.
