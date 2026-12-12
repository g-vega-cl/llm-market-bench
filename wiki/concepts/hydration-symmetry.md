---
tags: [frontend, ssr, hydration, i18n, rendering]
category: concept
---

# Hydration Symmetry

The web app is server-rendered by TanStack Start and then hydrated on the client. Any value that renders differently on the server than on the client produces a React hydration mismatch. The most common source of these mismatches is locale-dependent formatting: `Number.prototype.toLocaleString()` and `Date.prototype.toLocaleString()` fall back to the *runtime's* default locale, which differs between the SSR Node process and the visitor's browser.

Hydration symmetry is the discipline of making every rendered value deterministic across both environments.

## The Problem

A call like `value.toLocaleString()` with no locale argument produces `"10,582.61"` on a US-locale server but `"10.582,61"` in a browser defaulting to `es-CL` or a European locale. React sees two different strings for the same node and throws a hydration error, forcing a client re-render and a visible flash.

## The Rules

1. **Always pass an explicit locale.** Every `toLocaleString` call in the web app passes `'en-US'` as the first argument, e.g. `value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })`. Never rely on the runtime default (`undefined` or omitted).
2. **Route date/time formatting through `~/utils/date`.** Instead of `new Date(x).toLocaleString()` / `toLocaleTimeString()`, components import helpers such as `formatEasternDateTime`, `formatEasternDateTimeWithYear`, `formatEasternTime`, and `formatEasternShortTime`. These pin both the locale and the timezone (US Eastern), so timestamps render identically on server and client.
3. **Resolve time-sensitive visual state in the route loader.** Anything derived from the wall clock — most notably the market-session atmosphere phase — is computed on the server inside the route `loader` and passed down as a prop, then seeded into client state via lazy `useState` initialization. `apps/web/src/routes/index.tsx` and `apps/web/src/routes/personality.tsx` both return `initialAtmosphere: resolveAtmospherePhase(new Date(), 'market-et')`, which `useDioramaStage(initialAtmosphere)` consumes so the `SceneStage` sky never flashes between SSR and hydration (see [[concepts/living-scene-backdrops]]).
4. **Suppress hydration warnings only where unavoidable.** Third-party or browser-managed nodes (e.g. the async Google Fonts `<link>` and its `<noscript>` fallback in `__root.tsx`) use `suppressHydrationWarning` because the browser mutates them outside React's control.
5. **Never read browser storage in a render path.** `localStorage` / `sessionStorage` exist on the client and not on the server, so a lazy `useState` initializer (or module-scope read) that seeds state from storage renders one tree on the server and another at hydration — React error `#418` (`args[]=HTML` for a structural mismatch, `args[]=text` for a text-node one). If a subtree genuinely depends on stored client state, put it behind `<ClientOnly>` from `@tanstack/react-router` with a **static twin** fallback: the same frame geometry and the same header copy as the live component, so the post-hydration swap costs no layout shift (that twin lives in `apps/web/src/features/chat/ChatFrame.tsx`). The only alternative that keeps the content in SSR HTML is a cookie the route `loader` reads; this repo has none today — `/build` keeps its queued compile in `sessionStorage` (`apps/web/src/features/recipes/builder/queued-compile.ts`), and the parked-idea cookie that once existed there was removed when that CLS fix was reworked.

## Enforcement

The regression suite `apps/web/src/test/hydration.test.tsx` ("SSR Hydration Symmetry Regression Suite") renders each page with `ReactDOMServer.renderToString` and compares against a client render. It spies on `Number.prototype.toLocaleString` to simulate a client browser defaulting to a non-US locale (`es-CL`) and asserts that no hydration errors are produced. Pages covered include Home, Market Overview, Event Chain, Memories, Reasoning, the sitemap of all pages, and the two `SceneStage` surfaces — `HomeCtaPage` and `PersonalityQuizPage` — each rendered with a server-resolved `initialAtmosphere` to prove the zero-flash loader contract. The chat terminal (`ChatPage`) has its own file, `apps/web/src/test/hydration-chat.test.tsx` (inlining the cases took `hydration.test.tsx` to 802 lines, past the 800-line ceiling enforced by `agentic-fitness.test.ts`): its SSR HTML must carry only the skeleton — never the stored conversation, the `<input>`, or the `<form>` that belong to the client-only panel — and the skeleton must be built from the shared `chatFrameClass()` and composer classes, with its controls kept out of the tab order. The payload check is the one that fails if the client-only boundary is removed, because the jsdom helper cannot see `window`'s absence during its own `renderToString` pass, so a hydration-symmetry assertion alone would pass with the bug reintroduced.

## Related

- [[entities/web-app]]
- [[concepts/rendering-strategies]]
- [[concepts/zero-frontend-compute]]
- [[concepts/fluent-responsive-design]]
- [[concepts/living-scene-backdrops]]
- [[concepts/cumulative-layout-shift]]
