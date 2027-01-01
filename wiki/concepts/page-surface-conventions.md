---
tags: [web, design-system, layout, page-layout, design-spec, conventions]
category: concept
---

# Page Surface Conventions

Three structural rules from `.agents/rules/design-spec.md` govern how a page owns its outer surface: how it opts into or out of `PageLayout` padding (§3.4), whether it carries a visible page title (§4a), and which viewport unit it sizes a full-height band against. All three decay silently when left as prose, so all three are enforced by `apps/web/src/test/page-surface-conventions.test.tsx`.

## PageLayout rhythm is opted out, never overridden

`PageLayout` (from `@llm-market-bench/ui-design-system`) emits base padding when `withPadding` is true (the default): `px-6 md:px-12 py-8 md:py-12`.

A page with its own vertical rhythm must **opt out** by passing `withPadding={false}` and writing its complete horizontal and vertical padding itself — as `/renko` and `PortfolioDetailPage` already did. It must **never** override the base padding through `className` while `withPadding` is true: `cn` is bare clsx, so both declarations survive and stylesheet order decides the winner (`.py-8` follows `.py-6`, so the base wins and the page's intent is silently lost).

When opting out, the page must re-declare its own horizontal padding (`px-6 md:px-12` or `p-0`), because opting out removes the base `px-6 md:px-12` too.

```tsx
// Correct — owns its rhythm, base padding never emitted
<PageLayout className="px-6 md:px-12 py-6 space-y-6" maxWidth="xl" withPadding={false}>

// Wrong — base py-8/md:py-12 survives and wins
<PageLayout className="py-6 space-y-6" maxWidth="xl">
```

### Pages that opt out

- `apps/web/src/features/autoresearch/pages/AutoresearchPage.tsx` — `px-6 md:px-12 py-12 space-y-12`
- `apps/web/src/features/autoresearch/pages/BacktestAutoresearchPage.tsx` — `px-6 md:px-12 py-12 space-y-12`
- `apps/web/src/features/market-overview/pages/MarketOverviewPage.tsx` — `px-6 md:px-12 pt-8 pb-24 space-y-16`
- `apps/web/src/features/memories/pages/EventChainPage.tsx` — header `px-6 md:px-12 py-6 flex flex-col gap-4`

Pages that keep the default rhythm simply omit padding tokens from `className` (e.g. `CompaniesPage`, `CompanyDossierPage`, `GeneratedNewslettersPage`, `MemoriesPage`).

*(The retired BotSceneShell, BotStageSubNav, and BotSummaryStrip recipe shells were removed in December 2026 along with /build, /personality, and /recipes.)*

## Page titles: action surfaces vs browse surfaces

A page's job decides whether it carries a visible title block.

- **Action surfaces** (`/chat`) carry no page-level title block (no eyebrow, no title, no description above the first control). The page name survives as one `sr-only` `<h1>` matching the route `<title>` in every render branch.
- **Browse surfaces** keep a visible title (`h1` or `SectionHeading`) plus at most one description line.

## Primary action front & center

Putting no visible title on an action surface only works if the user's primary task actually sits at the top. On mobile (`360px`), stacking banners or chip grids above the input pushes the primary CTA below the fold. Section 4b of `.agents/rules/design-spec.md` puts the active input and primary CTA first, with supporting controls and history below.

### Action-surface files

`ACTION_SURFACE_FILES` in `apps/web/src/test/page-surface-conventions.test.tsx` is a literal list containing strictly one file:

- `apps/web/src/features/chat/ChatPage.tsx`

## Proven Layout Flow: Standard Tailwind (`flex-1`, `min-h-svh`), Never Custom CSS or `dvh`

Because `packages/ui-design-system/src/lib/cn.ts` uses plain `clsx` (without `tailwind-merge`), hand-written layout classes in `.css` files silently collide with component Tailwind classes based on selector specificity and stylesheet order. Layout sizing must use standard Tailwind flow and design-system props rather than custom CSS rules:

- **Flex-column page shell (`flex-1`)**: `RootDocument` (`apps/web/src/routes/__root.tsx`) wraps `<body className="min-h-svh flex flex-col">` and `<main id="main-content" className="flex-1 flex flex-col">` above `<SiteFooter />`. Short centered pages like `Auth` (`apps/web/src/shared/auth/components/Auth.tsx`) simply use `flex-1 flex items-center justify-center px-6 py-8` — no `--nav-height` arithmetic, no custom wrapper classes, and zero mobile scroll jumps.
- **Stage height & spacing via closed props**: Full-screen living stages (`HomeCtaPage`, `BuilderChatPanel`) pass `viewport` (and `padding="compact"` for tight mobile vertical spacing) on `SceneStage`, which emits built-in Tailwind utilities (`min-h-svh` / `min-h-80`, `pt-4 pb-6` / `py-12`) instead of `.viewport-below-nav`, `.scene-stage-hero`, or `.build-stage-viewport`.
- **Full-viewport scene pages size with `min-h-svh`**: A page that mounts a `SceneStage` with `backdropMode="page"` (a `fixed top-0 right-0 left-0 h-lvh z-0` world behind the content — `BotSceneShell`, and the leaderboard root wrapper) sizes its outer `div` with `min-h-svh bg-voxel-canvas text-voxel-ink flex flex-col`. `min-h-screen` (and `h-screen` / `w-screen` / `100vh` / `dvh`) re-resolves against the browser-controlled viewport, so the page's canvas background paints taller than the visible area and its bottom edge jumps as the browser toolbars collapse and expand. `svh` is the small viewport, which never changes under the thumb. The world layer itself is the mirror image of that rule: it must cover the *whole* viewport at any chrome state, so it sizes with `lvh` (`h-lvh`) instead of `svh` — see [[concepts/living-scene-backdrops]]. `BotSceneShell.tsx` and the leaderboard page root are the pinned exemplars, and `LeaderboardPage.test.tsx` asserts the root wrapper carries `min-h-svh` and none of `min-h-screen` / `h-screen` / `w-screen` / `100vh` / `dvh`.
- **Custom stylesheets stay non-layout only**: apps/web/src/styles/*.css are restricted to `@theme inline` tokens, `.voxel-*` hardware bevels, multi-stop `.scene-atmosphere-*` gradients, and `@keyframes` animations. Custom layout CSS (`--nav-height`, `min-height:`, `max-height:`, `margin:`, `padding-block:`, `padding-inline:`, `calc(...vh...)`) and dynamic viewport units (`dvh`/`dvb`/`dvi`/`dvmin`/`dvmax`) are banned across `apps/web` and `packages/ui-design-system/src`. See [[concepts/living-scene-backdrops]].

## Enforcement

`apps/web/src/test/page-surface-conventions.test.tsx` walks every non-test `.tsx` file under `apps/web` and asserts:

1. **Padding opt-out** — every `<PageLayout>` opening tag that sets a padding token (`p-*`/`px-*`/`py-*`/`pt-*`/`pr-*`/`pb-*`/`pl-*`, variant prefixes stripped) also passes `withPadding={false}`, and re-declares horizontal padding when it does.
2. **No base-padding collision** — rendering `<PageLayout withPadding={false} className="px-6 md:px-12 py-6">` emits `px-6`/`py-6` and never `py-8`/`md:py-12`.
3. **Action-surface titles** — each file in `ACTION_SURFACE_FILES` contains exactly one `<h1>` and its class tokens include `sr-only` (exact match, so `not-sr-only` cannot pass).
4. **No dynamic viewport units or custom layout CSS** — every non-test `.tsx`/`.ts`/`.css` file under `apps/web` **and** `packages/ui-design-system/src` is scanned (comments stripped) for dynamic viewport units (`dvh`/`dvb`/`dvi`/`dvmin`/`dvmax`), and apps/web/src/styles/*.css is scanned to fail the build on custom layout properties (`min-height`, `max-height`, `margin`, `padding-block`, `padding-inline`, `--nav-height`, `calc(...vh...)`) or legacy custom layout selectors.
5. **No large-viewport sizing on `backdropMode="page"` surfaces** — any non-test `.tsx` file under `apps/web` or `packages/ui-design-system/src` whose source contains `backdropMode="page"` is scanned for `min-h-screen`, `h-screen`, `w-screen`, `100vh`, and `dvh`; a match fails the build. This is what keeps a page-level fixed backdrop's wrapper from re-resolving against a browser-controlled viewport and jumping the canvas background's bottom edge. A companion guard reads `SceneStage.tsx` itself and requires the page-mode world layer to carry `h-lvh` and neither `inset-0` nor `bottom-0`: the layer must cover the large viewport, whose height does not change as mobile browser toolbars collapse.

The source scan reads class strings from `className="..."`, `className={cn(...)}`, and template literals; unquoted identifiers (`styles.shell`) are invisible to it, so the spec forbids composing padding that way.

## Variation selectors and header stat bars

- **Paginate variable-length selectors instead of wrapping pill strips.** Never place an inline row label beside a variable-length flex-wrap control list. Render one item per page with DS `Button` (`variant="outline"`, `size="sm"`) flanking a single `role="status" aria-live="polite"` counter (`← Older` / `3 of 10` / `Newer →` for reverse-chronological lists), omit the pager when total items `<= 1`, and clamp the page index to `Math.min(page, total - 1)` on every render.
- **Bind the metric basis to header stat bars.** Never place relative excess figures beside an absolute benchmark return without stating the basis on the metric group (e.g., `excess vs SPY`), and measure actual row width at 1280px and 360px after copy edits.

## Related

- [[entities/design-system]] — `PageLayout`, `SectionHeading`, and the typography tiers
- [[concepts/cumulative-layout-shift]] — zero-flash hydration and reserved-dimension guarantees
- [[concepts/living-scene-backdrops]] — the `SceneStage` `viewport` and `padding` props using Tailwind `min-h-svh`
- [[entities/web-app]] — the routes these surfaces live on
- [[concepts/fluent-responsive-design]] — the intrinsic grid `BotSummaryStrip` uses instead of a `lg:` breakpoint
