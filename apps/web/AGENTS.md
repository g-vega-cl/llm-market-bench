# Web & UI Rules (`apps/web/AGENTS.md`)

Loaded progressively when working inside `apps/web/` or `packages/ui-design-system/`. Read root `PRODUCT.md` ("show the receipts") and `.agents/rules/design-spec.md` before changing UI components or routes so copy and layout match the product spec.

## Zero Compute on Frontend

- `apps/web` is presentation-only: keep heavy portfolio aggregations, rolling Sharpe/drawdown math, and multi-table joins off the client so metrics stay fast and consistent across views.
- Pre-calculate and materialize derived metrics in `apps/engine` background pipelines or PostgreSQL views/RPCs (`[[concepts/zero-frontend-compute]]`), and project explicit scalar columns to strip pgvector `embedding` egress (`[[concepts/vector-egress-stripping]]`).

## Editorial Design System & Layout Invariants

- **Primitives & Theme**: Consume `@llm-market-bench/ui-design-system` primitives (`Button`, `Card`, `Badge`, `SectionHeading`, `Table`, `Skeleton`, `SegmentedControl`, `InteractiveRow`) in the single-theme **light editorial paper palette** (`ground` `#FDFCF9`, `parchment` `#FAF6EE`, `stone` `#F5F2EB`, `surface` `#FFFFFF`, `ink` `#1E1B2E`, `muted` `#5C586E`, `rule` `#E5E0D5`, `pine` `#166534`, `terracotta` `#B8371F`, `amber` `#92400E`).
- **Use X Instead of Y**:
  | Use this | Instead of | Why |
  | :--- | :--- | :--- |
  | Editorial light paper tokens (`ground`, `stone`, `ink`, `pine`, `terracotta`) | `voxel-*`, `zinc-*`, `slate-*`, `dark:` toggles, `backdrop-blur` | Single-theme light paper palette with deterministic contrast audits |
  | `flex-wrap`, `repeat(auto-fit, minmax(min(100%, Xrem), 1fr))`, `basis-72`/`basis-96`, `min-w-0` | JS layout listeners, `window.innerWidth`, `ResizeObserver` for layout, `dvh` | Prevents CLS and holds up at 360px |
  | Parent `gap-2`, `gap-4`, `gap-6` (`mt-auto`/`ml-auto` only on children) | Child exterior margins (`m-*`, `mt-*`, `mb-*`, `space-y-*`) | Keeps components composable |
  | In-flow `bg-stone border border-rule rounded` slots and geometry-matched `Skeleton` | Floating tooltips, popovers, HTML `title`, SVG `<title>`, modals, accordions, `animate-spin` | Zero hidden chrome and zero layout shift |
  | `SegmentedControl` and `InteractiveRow` primitives | Raw `<button>` tags or underlined "View" links | Consistent keyboard semantics and Apple-craft polish |
- **5-Tier Editorial Typography**: `Instrument Serif` (400 display/headlines), `Inter` (400/500/600 UI and 15px/13px body), `JetBrains Mono` (400/500 `tabular-nums` numbers and hashes). Action routes (`/chat`) use one `sr-only` `<h1>` above the prompt input.
- **Data-Driven Tables**: Right-align numeric cells and headers (`numeric`, `tabular-nums font-mono`), reserve `Badge` pills for exceptions/signals, mark halted/archived rows `isInactive`, and pass `tone="positive" | "negative" | "muted"` on `TableCell`.

## Web Verification

Run all four checks before marking frontend changes ready:
1. `pnpm biome check` (use `--write` to auto-fix)
2. `pnpm --filter web typecheck`
3. `cd apps/web && pnpm test --maxWorkers=4` (including `page-surface-conventions`, `contrast-audit`, `design-variant-budget`, `table-cell-tone`)
4. `/qa` live browser verification with screenshot capture (`.scratch/qa/` at `360x800` mobile and `1280x900` desktop) when modifying visual layouts or user flows.
