---
name: qa
description: Audit frontend routes and UI changes against PRODUCT.md and design-spec.md, then verify live browser behavior at 360px mobile and desktop viewports.
---

# QA & Impeccable Voxel UI Critique

Use this skill whenever creating or modifying routes, components, or styles in `apps/web/` or `packages/ui-design-system/`.

## 1. Product & design-spec critique (Impeccable pass)

Read root `PRODUCT.md` and `.agents/rules/design-spec.md` first, then audit every touched component:

1. **Product proof ("Show the receipts")**: Does the view foreground verifiable numbers, trade traces, and caveats (such as asset coverage, slippage, or pending settlement) without marketing puffery or `unslop` violations?
2. **Action vs browse hierarchy**: On action surfaces (`/build`, `/personality`, `/chat`), is the active input and primary CTA immediately visible at the top of a 360px mobile screen with a single `sr-only` `<h1>`?
3. **Voxel geometry & tokens**: Strictly `rounded-none`, 2px directional bevels (`.voxel-card`, `.voxel-trough`, `.voxel-btn`), Matcha & Cedar / Cheddar Voxel dark tokens, WCAG AAA contrast (`text-voxel-trough` on `bg-accent`), and zero `dark:` toggles or arbitrary square-bracket escapes.
4. **Typography & spacing budgets**: Strictly 3 typography tiers (`text-lg font-bold`, `text-sm font-bold`, `text-xs font-normal`), parent-owned `gap-2`/`gap-4`/`gap-6` spacing with zero exterior child margins, max 3 major vertical blocks per page, and zero nested `.voxel-card` inside `.voxel-card`.
5. **Banned UI patterns**: Zero floating tooltips, popovers, HTML `title` attributes, SVG `<title>` hovers, modals, accordions, or `animate-spin` spinners. Secondary inspections sit in-flow inside recessed `.voxel-trough` slots.
6. **Tables & query settlement**: Right-aligned numeric cells and matching `TableHead` headers (`align="right"` or `numeric`, `tabular-nums font-mono`), `Badge` for bounded enums, `isInactive` on halted/archived rows, and `isQuerySettled` gating on volatile secondary badges/controls.

## 2. Deterministic static gates

```bash
pnpm biome check
pnpm --filter web typecheck
cd apps/web && pnpm exec vitest run --maxWorkers=4 src/test/page-surface-conventions.test.tsx src/test/contrast-audit.test.tsx src/test/design-variant-budget.test.tsx
```

## 3. Live browser dogfooding & multimodal screenshot review (360px mobile + 1280px desktop)

Using `chromium-devtools` MCP or Playwright against the running dev/preview server:

1. **360px mobile check (`360x800`)**: Navigate to every modified route. Verify `document.documentElement.scrollWidth <= document.documentElement.clientWidth` (zero horizontal overflow), verify meta/timestamp rows wrap cleanly between `whitespace-nowrap` fragments, and confirm primary CTAs require zero horizontal scrolling. Capture a PNG screenshot to `.scratch/qa/<route>-360.png` using `take_screenshot` (or Playwright `page.screenshot`). Name an element by a marker the feature owns before quoting its rect (`document.querySelector('.benchmark-line').closest('svg')`, `thead th`, `.voxel-card`) — never by size: on any `SceneStage` route the widest SVG is the cedar backdrop, so ranking `svg` elements by width reports the scene as a chart overflowing its card. For a table, quote the wrapper's `clientWidth` against `scrollWidth` and the `left` of the first hidden header cell, not just `documentElement.scrollWidth`, which stays clean while the card scrolls 638px internally. The web app's canonical host is `SITE_URL` in `apps/web/src/lib/seo.ts` (currently `benchify.dev`); `llm.clvg.uk` is the LLM gateway and answers `{"detail":"Not Found"}` at `/`, so a 404 there says nothing about whether a route works.
2. **1280px desktop check (`1280x900`)**: Exercise interactive states (tab switches, `.voxel-trough` click/keyboard `Enter`/`Space` inspection, empty/error states) and capture `.scratch/qa/<route>-1280.png`.
3. **Multimodal visual inspection & fix loop**: Open every captured PNG with `read_file` and inspect the rendered pixels against `.agents/rules/design-spec.md` for defects DOM checks miss (off-screen or clipped controls, broken bevels, overlapping labels, contrast issues, misaligned table headers). Feed any visual defect back into the coding loop and re-capture after fixing (capped at the standard 2-round budget).
4. **Decoupled visual critique on major UI diffs**: When adding new routes or refactoring page layouts, pass the `.scratch/qa/*.png` screenshot paths to the Tier 7 cold reviewer subagent alongside the diff so generation and visual critique stay decoupled.
5. **Console, network & cleanup**: Confirm zero uncaught console errors, zero React hydration mismatches, zero unexpected `4xx`/`5xx` or `PGRST205` responses, and delete `.scratch/qa/` before committing.

## 4. Auditing a designer's prototype before implementing it

When the user hands over an HTML mock ("here is what my designer sent, follow my design guidelines, I like the concept and placement"), the deliverable is a **triage + rebuild plan**, never an implementation of their CSS. Split the artifact three ways and answer each separately:

1. **Placement — usually keep.** Block order, what sits beside what, which control drives which panel. This is the part the user actually endorsed; port it as structure.
2. **Surface — rewrite.** Prototypes arrive from a different design language (Tailwind CDN, Material-ish rounded surfaces, an 8–10 step type ramp, `sm:`/`md:`/`lg:` switches), so nearly every utility is a spec violation. Count them mechanically instead of eyeballing — `python3 .agents/skills/qa/scripts/mock-audit.py <mock.html>` prints the whole pass in one run (invoke it through `python3`; the file is not executable, so calling it directly returns `Permission denied`), and `references/mock-audit.md` carries the per-rule table, the palette-to-voxel token map and the type-ramp collapse.
3. **Data — discard unless proven.** A prototype dataset is fiction. Check it line by line before any figure reaches a round or the copy: compare each quoted number against the live RPC **at the window the mock claims** (hand-picked values get mixed across windows — 90D returns printed beside 30D win rates), reject any client-side function that manufactures a dimension (a `windowMultiplier` scaling one series into four timeframes), and count the population it assumes against the rows that actually exist (a ranked entity is not automatically a plottable one — check `portfolio_id`/history per row). **Report what reproduced as loudly as what didn't.** A mock assembled from the real product often matches to the decimal — when it does, say so and treat the artifact as a structural spec of the live state, because the rebuild is then layout, not data. The figures to reject are the ones that fail to reproduce (a hand-written "Page 1 of 9" against a 10-per-page pager, a four-series legend against a chart that draws one).

Then state the **visible losses the spec forces** in the same reply — a 36px display headline becoming 18px, a card grid becoming table rows — because "follow my guidelines" was accepted abstractly, not as those specific downgrades.

Render the prototype instead of reading it: open it from `file://` in the browser, screenshot at two scroll positions, and read the pixels (a mock can render unstyled, and the read tells you what the layout actually does at the viewport you serve). Say plainly that a second mobile file is a reference for the collapsed state, not a second layout — one markup must reflow under the no-breakpoint rule.
