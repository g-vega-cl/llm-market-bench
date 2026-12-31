---
name: qa
description: Audit apps/web UI against PRODUCT.md and design-spec.md, then verify 360px/1280px live views.
---

# QA & Editorial UI Critique

Use when creating or editing routes, components, or styles in `apps/web/` or `packages/ui-design-system/`.

## 1. Product & design-spec audit

Read `PRODUCT.md` and `.agents/rules/design-spec.md` first, then check every touched component:

- **Receipts**: Foreground verifiable numbers, trade traces, and caveats with zero `unslop` fluff.
- **Hierarchy & tokens**: `/chat` keeps active input + CTA visible at 360px with one `sr-only` `<h1>`. Use flat warm-newsprint tokens, 1px `border-rule` hairlines, zero shadows/glows/gradients/`dark:`/`backdrop-blur`/`voxel-*`, 5-tier editorial type, and parent-owned `gap-*`.
- **Banned UI**: Zero floating tooltips, popovers, HTML `title` / SVG `<title>` hovers, modals, accordions, `animate-spin`, decorative emojis/eyebrows, static-status dots, prose em dashes, or generic CTA labels. Secondary detail sits in-flow inside `bg-stone border border-rule rounded`.
- **Tables**: Right-align numeric cells and `TableHead` (`numeric`, `tabular-nums font-mono`), reserve `Badge` for exceptions, set `isInactive` on halted rows, gate volatile controls on `isQuerySettled`.

## 2. Static gates

```bash
pnpm biome check
pnpm --filter web typecheck
cd apps/web && pnpm exec vitest run --maxWorkers=4 src/test/page-surface-conventions.test.tsx src/test/contrast-audit.test.tsx src/test/design-variant-budget.test.tsx
```

## 3. Live browser & multimodal screenshot review (`360x800` + `1280x900`)

Use `chromium-devtools` MCP or Playwright against the dev/preview server (canonical host is `SITE_URL` in `apps/web/src/lib/seo.ts`, `benchify.dev`; `llm.clvg.uk` is the LLM gateway):

1. **360px mobile (`360x800`)**: Confirm `document.documentElement.scrollWidth <= clientWidth` AND check internal table/card wrapper `scrollWidth` vs `clientWidth` and hidden header `left`. Capture `.scratch/qa/<route>-360.png` via `take_screenshot`.
2. **1280px desktop (`1280x900`)**: Exercise tabs, keyboard `Enter`/`Space` in-flow inspection, empty/error states; capture `.scratch/qa/<route>-1280.png`.
3. **Two-pass visual polish (max 2 rounds)**: Open every PNG with `read_file` to catch clipped controls, hairline breaks, contrast, or header drift. On user-facing UI changes, hand PNGs + diff to `.pi/agents/reviewer.md` checklist #8 for cold review, polish once, and re-capture. For marked-up user screenshots, change only marked areas and report any live-data mismatch.
4. **Clean exit**: Verify zero console errors, hydration mismatches, or unexpected `4xx`/`5xx`/`PGRST205` responses, then delete `.scratch/qa/` before committing.

## References

- `references/prototype-and-flow-gate.md`: Designer HTML mock triage (`.agents/skills/qa/scripts/mock-audit.py`) and pre-publish Playwright flow gate.
- `references/mock-audit.md` and `references/pre-publish-flow-gate.md`: Detailed tables and configs.
