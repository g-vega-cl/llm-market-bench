---
name: frontend-change
description: Use when changing web frontend code, routes, components, styles, or design-system primitives under apps/web.
---

# Frontend Change

Follow these rules on every change under `apps/web/` or `packages/ui-design-system/`. Canonical visual rules live in `.agents/rules/design-spec.md`, `PRODUCT.md`, and `apps/web/AGENTS.md`.

## Core Rules

1. **QMD first**: Search `wiki/` via `qmd-wiki` before editing any UI file.
2. **Verify against the real build**: Confirm `dist/` matches the running server before trusting layout measurements; stale builds render unstyled shells.
3. **Topbar chrome**: Keep the sticky `bg-ground border-b border-rule` bar with `Benchify` wordmark (`/`), plain text links (`Portfolios`, `Chat`, `Lab`, `Methodology`), and `Login`/`Logout`. Any nav change updates `-__root.test.tsx`, `-profile-navigation.test.tsx`, and `-routing-migration.test.tsx` in the same edit.
4. **Zero decorative emojis & banned UI patterns**: Use inline SVGs (`w-4 h-4`, `viewBox="0 0 24 24"`, `stroke="currentColor"`, `strokeWidth="2"`, `shrink-0`) with `aria-hidden="true"` and no `<title>` (`no-native-tooltips.test.ts`); label icon-only controls with `aria-label`. No floating tooltips, popovers, HTML `title`, SVG `<title>`, nested modals, accordions, or spinners.
5. **DS primitives & budgets** (`design-variant-budget.test.tsx`, `contrast-audit.test.tsx`, `table-cell-tone.test.tsx`):
   - Always use DS `Button` (`solid | outline`, `sm | md`), `SegmentedControl`, and `InteractiveRow`, never raw `<button>`. Use `<Link>` for page navigation CTAs.
   - Use DS `Select` (body font `Inter`) or `SegmentedControl` in recessed `bg-stone border border-rule rounded` slots.
   - Single-theme light warm newsprint palette (`ground`, `parchment`, `stone`, `surface`, `ink`, `on-ink`, `muted`, `rule`, `pine`, `terracotta`, `amber`, `info`). Zero `voxel-*`, `zinc-*`, `slate-*`, `dark:`, gradients, shadows, or `backdrop-blur`.
   - Use fluid CSS (`flex-wrap`, `repeat(auto-fit, minmax(min(100%, Xrem), 1fr))`, `min-h-svh`), zero JS resize math, and zero `dvh`.
   - Use the 5-tier editorial typography scale (`Instrument Serif` 400, `Inter` 400/500/600, `JetBrains Mono` 400/500 `tabular-nums`) via `.type-*` utilities; ban `font-light`/`extrabold`/`black`, `text-[9px]`/`text-[10px]`, and `text-5xl`..`text-7xl`.
   - Avoid nested `Card` inside `Card`, keep at most one solid primary CTA per view where possible, and disable submitting buttons via `isLoading`.
6. **URL state & zero frontend compute**: Persist browse/audit tabs, filters, sorting, and pagination in route `validateSearch`/`useSearch`. Materialize aggregations/joins in engine pipelines or SQL views; strip `embedding` columns.
7. **TanStack Router parent/child routes**: Parent routes with children MUST render `<Outlet />` (detect child match via `useMatches()` checking `m.routeId`). Never use `parent_.child.tsx` on a leaf parent; use layout `parent.tsx` + `parent.index.tsx` + `parent.child.tsx`.
8. **Soft-delete user-owned rows**: Hide via nullable `archived_at` instead of hard `DELETE`; cancel schedules/enqueues and only clear `archived_at` on explicit restore intent.
9. **Route splits & CWV**: Keep p75 `LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1` with 3-tier JS loading and `Skeleton` states. When splitting hub + detail routes, preserve confirmation/alert renderers alongside moved handlers (`references/route-page-splits.md`).
10. **Sweep reviewer probe files**: After Tier 7 review, check `git status --short --untracked-files=all` and remove stray `__probe*` files before quoting test counts.

## Verification Sequence

1. Fast iteration: `pnpm biome check <files>`, `cd apps/web && pnpm run typecheck`, single-file test via `npx vitest run <path>` (`pnpm test` ignores extra path args).
2. Full verification: `./.agents/skills/verify/scripts/verify.sh --web` (lint, typecheck, build, CDP render audit, coverage).
3. Visual QA: Run `/qa` for desktop (`1280x900`) and mobile (`360x800`) screenshots in `.scratch/qa/` and inspect them directly.
4. Confirm `apps/engine/wiki_lint.py` passes when touching docs or wiki references.

## Curated References

- `references/verification-sequence.md` — ordered web verification, authenticated geometry probes, 390px stack probe.
- `references/component-gates.md` — DS primitive gates and layout constraints.
- `references/page-surface-conventions.md` — page openings, vertical rhythm, stat-bar basis labels, and guard tests.
- `references/ds-primitive-overrides.md` — compiled CSS specificity traps and `tone` props.
- `references/interactive-controls.md` — non-flashing fetches, editorial controls, status surfaces.
- `references/data-backed-public-pages.md` — SQL read models, SSR loaders, SVG charts, fold measurements.
- `references/gated-routes-auth-redirects.md` — `/_authed` guard, redirects, `routeTree.gen.ts`.
- `references/hydration-mismatch-triage.md` — SSR/client mismatch diagnosis.
- `references/implementing-a-mockup.md` — translating mockups to house tokens.
- `references/route-page-splits.md` — safe hub/detail route splits.
- `references/chat-surface-layout.md` — `/chat` layout rules.
- `references/server-fn-transport-debugging.md` — `createServerFn` debugging.
- `references/rpc-metric-plumbing.md` — tracing displayed metrics back to SQL RPCs.
- `references/ui-copy-removal.md` — safe copy cleanup.
- `references/uniform-card-grids.md` — equal-height grid symmetry.
- `references/client-bundle-leaks.md` — preventing server code from leaking into browser bundles.
- `references/icon-implementation.md` — SVG icon recipe.
