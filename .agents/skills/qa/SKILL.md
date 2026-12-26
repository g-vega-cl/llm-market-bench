---
name: qa
description: Audit frontend routes and UI changes against PRODUCT.md and design-spec.md, then verify live browser behavior at 360px mobile and desktop viewports.
---

# QA & Editorial UI Critique

Use this skill whenever creating or modifying routes, components, or styles in `apps/web/` or `packages/ui-design-system/`.

## 1. Product & design-spec critique

Read root `PRODUCT.md` and `.agents/rules/design-spec.md` first, then audit every touched component:

1. **Product proof ("Show the receipts")**: Does the view foreground verifiable numbers, trade traces, and caveats (such as asset coverage, slippage, or pending settlement) without marketing puffery or `unslop` violations?
2. **Action vs browse hierarchy**: On action surfaces (`/chat`), is the active input and primary CTA immediately visible at the top of a 360px mobile screen with a single `sr-only` `<h1>`?
3. **Editorial geometry & tokens**: Single-theme light warm newsprint palette (`bg-ground` `#FDFCF9`, `bg-parchment` `#FAF6EE`, `bg-stone` `#F5F2EB`, `bg-surface` `#FFFFFF`, `text-ink` `#1E1B2E`, `text-muted` `#5C586E`, `border-rule` `#E5E0D5`, semantic `pine`/`terracotta`/`amber`/`info`). Flat 1px `border-rule` hairlines, zero shadows/glows/gradients, zero `dark:` toggles, zero `backdrop-blur`, zero `voxel-*` bevels, thin `rule` scrollbars (`.scrollbar-hide` for horizontal strips), and `rounded-sm`/`rounded`/`rounded-md`/`rounded-full` radii.
4. **Typography & spacing budgets**: 5-tier editorial typography (`Instrument Serif` 400, `Inter` 400/500/600, `JetBrains Mono` 400/500 `tabular-nums`); prefer `.type-*` utilities and ban `font-light`/`extrabold`/`black`, `text-[9px]`/`text-[10px]`, and `text-5xl`..`text-7xl`. Parent-owned `gap-*` spacing with zero exterior child margins (`mt-auto`/`ml-auto` allowed).
5. **Banned UI patterns**: Zero floating tooltips, popovers, HTML `title` attributes, SVG `<title>` hovers, modals, accordions, `animate-spin` spinners, decorative emojis, decorative eyebrows, static-status dots, curly quotes/pilcrows, prose em dashes, or generic button labels (`Submit`, `OK`, `Confirm`, `Click here`). Secondary inspections sit in-flow inside `bg-stone border border-rule rounded` slots.
6. **Tables & query settlement**: Right-aligned numeric cells and matching `TableHead` headers (`align="right"` or `numeric`, `tabular-nums font-mono`), `Badge` reserved for exceptions/signals, `isInactive` on halted/archived rows, and `isQuerySettled` gating on volatile secondary badges/controls.

## 2. Deterministic static gates

```bash
pnpm biome check
pnpm --filter web typecheck
cd apps/web && pnpm exec vitest run --maxWorkers=4 src/test/page-surface-conventions.test.tsx src/test/contrast-audit.test.tsx src/test/design-variant-budget.test.tsx
```

## 3. Live browser dogfooding & multimodal screenshot review (360px mobile + 1280px desktop)

Using `chromium-devtools` MCP or Playwright against the running dev/preview server:

1. **360px mobile check (`360x800`)**: Navigate to every modified route. Verify `document.documentElement.scrollWidth <= document.documentElement.clientWidth` (zero horizontal overflow), verify meta/timestamp rows wrap cleanly between `whitespace-nowrap` fragments, and confirm primary CTAs require zero horizontal scrolling. Capture a PNG screenshot to `.scratch/qa/<route>-360.png` using `take_screenshot` (or Playwright `page.screenshot`). Name an element by a marker the feature owns before quoting its rect (`document.querySelector('.benchmark-line').closest('svg')`, `thead th`, `.paper-card`). For a table, quote the wrapper's `clientWidth` against `scrollWidth` and the `left` of the first hidden header cell, not just `documentElement.scrollWidth`, which stays clean while the card scrolls 638px internally. The web app's canonical host is `SITE_URL` in `apps/web/src/lib/seo.ts` (currently `benchify.dev`); `llm.clvg.uk` is the LLM gateway and answers `{"detail":"Not Found"}` at `/`, so a 404 there says nothing about whether a route works.
2. **1280px desktop check (`1280x900`)**: Exercise interactive states (tab switches, in-flow `bg-stone` click/keyboard `Enter`/`Space` inspection, empty/error states) and capture `.scratch/qa/<route>-1280.png`.
3. **Two-pass visual polish loop (default on user-facing UI changes)**: Pass 1 gets the working UI rendered and captures `.scratch/qa/<route>-360.png` and `1280.png`, then opens every PNG with `read_file` to inspect rendered pixels against `.agents/rules/design-spec.md` for defects DOM checks miss (off-screen or clipped controls, broken hairlines, overlapping labels, contrast issues, misaligned table headers). Pass 2 hands the PNGs plus diff to a fresh cold reviewer (`.pi/agents/reviewer.md` checklist #8) for decoupled visual critique, then runs one targeted polish pass and re-captures before `/ship` (capped at 2 rounds max).
4. **Annotated-screenshot inputs**: When the user sends a marked-up screenshot with "change only what is marked, keep the same pass list", inspect the pixels with `read_file`, audit marked changes against `.agents/rules/design-spec.md`, report any mismatch between the screenshot and live data, and leave unmarked areas untouched.
5. **Console, network & cleanup**: Confirm zero uncaught console errors, zero React hydration mismatches, zero unexpected `4xx`/`5xx` or `PGRST205` responses, and delete `.scratch/qa/` before committing.

## 4. Auditing a designer's prototype before implementing it

When the user hands over an HTML mock ("here is what my designer sent, follow my design guidelines, I like the concept and placement"), the deliverable is a **triage + rebuild plan**, never an implementation of their CSS. Split the artifact three ways and answer each separately:

1. **Placement — usually keep.** Block order, what sits beside what, which control drives which panel. This is the part the user actually endorsed; port it as structure.
2. **Surface — rewrite.** Prototypes arrive from a different design language (Tailwind CDN, dark gradients, heavy shadows, an 8–10 step type ramp, `sm:`/`md:`/`lg:` switches), so nearly every utility is a spec violation. Count them mechanically instead of eyeballing — `python3 .agents/skills/qa/scripts/mock-audit.py <mock.html>` prints the whole pass in one run (invoke it through `python3`; the file is not executable, so calling it directly returns `Permission denied`), and `references/mock-audit.md` carries the per-rule table, the palette-to-editorial token map, and the 5-tier type-ramp collapse.
3. **Data — discard unless proven.** A prototype dataset is fiction. Check it line by line before any figure reaches a round or the copy: compare each quoted number against the live RPC **at the window the mock claims** (hand-picked values get mixed across windows — 90D returns printed beside 30D win rates), reject any client-side function that manufactures a dimension (a `windowMultiplier` scaling one series into four timeframes), and count the population it assumes against the rows that actually exist (a ranked entity is not automatically a plottable one — check `portfolio_id`/history per row). **Report what reproduced as loudly as what didn't.** A mock assembled from the real product often matches to the decimal — when it does, say so and treat the artifact as a structural spec of the live state, because the rebuild is then layout, not data. The figures to reject are the ones that fail to reproduce (a hand-written "Page 1 of 9" against a 10-per-page pager, a four-series legend against a chart that draws one).

Then state the **visible losses the spec forces** in the same reply — a 36px display headline becoming 18px, a card grid becoming table rows — because "follow my guidelines" was accepted abstractly, not as those specific downgrades.

Render the prototype instead of reading it: open it from `file://` in the browser, screenshot at two scroll positions, and read the pixels (a mock can render unstyled, and the read tells you what the layout actually does at the viewport you serve). Say plainly that a second mobile file is a reference for the collapsed state, not a second layout — one markup must reflow under the no-breakpoint rule.

## 5. Pre-publish flow gate — walk the changed feature's path before it ships

Trigger: "run the new feature path every time we build a new feature" / "test visually before it gets published". The deliverable is a **pass/fail check** on the built app in a real browser, not a video — screenshots and a trace are failure evidence, never the product.

- **The gate runs in the worktree before commit**, because web deploys automatically after merge (`main` → deploy watcher): a broken flow found after the push is already live.
- **What already exists and what it misses**: vitest/jsdom has no layout engine or real navigation; `scripts/render-audit.mjs` measures one route without clicking; §3 screenshots are reviewed by an agent, not asserted. Nothing follows a flow across pages.
- **Minimum shape**: `@playwright/test` as one root devDep + a config pointing `baseURL` at the worktree's served build (same `--serve` pattern as render-audit; page data read-only from PostgREST so nothing can mutate), viewport 1280×900, `retries: 0`, `workers: 1`, `screenshot: 'only-on-failure'`, `trace: 'retain-on-first-failure'`. One spec per changed feature: goto the changed route → click through the steps → each step asserts URL + one visible element, plus **zero console errors and zero failed data requests** (jsdom can't see that pair — a PGRST205-style response renders an empty shell that still passes a text assertion).
- **Fail-closed, no retries**: a failure blocks the commit and prints the screenshot + trace path. A retry-once setting is how a broken flow passes. Wire it into `/verify` whenever the diff touches `apps/web/src/routes/**` or a shared component on the path.
- **No video pipeline for a gate.** Playwright's own best-practices page recommends the trace viewer over video for CI debugging; Playwright video is webm and needs ffmpeg → mp4 if ever attached. Industry pattern reference (Chromatic/Argos/Percy diff preview deployments, Meticulous replays sessions before/after, QA Wolf bug-report videos) is in `references/pre-publish-flow-gate.md`, which also carries the as-built file layout and the traps below.
- **The path is what a visitor can click, not the route list.** Probe the redirects and links of the served build first (`curl -L` / the DOM links) before writing steps: a route that 301s elsewhere (`/leaderboard` → `/`) or an entity with no outgoing link (`/portfolios/<id>` links no `/companies/<ticker>`) makes a spec written from route files fail on step 2.
- **The config must load the env itself.** In a worktree there is no `apps/web/.env`; have `webServer.env` read the main checkout's file via `git rev-parse --git-common-dir` (bash sourcing of `.env` is blocked by the host secret gate). In a repo without `"type": "module"`, use `__dirname`, not `import.meta.url` — Playwright loads `.ts` configs as CJS and `import.meta` throws at load.
- **Allowlocal analytics noise, then prove red.** PostHog's first-party proxy (`/p/flags`, `/p/array/.../config`) 404s on localhost — allowlist `/\/p\/[a-z/]+/` in the failed-response assertion and ignore console `Failed to load resource` echoes. After the green run, temporarily rename a heading the spec asserts, re-run, confirm exit 1 + screenshot + `trace.zip`, restore; a gate never seen red is not a gate.
