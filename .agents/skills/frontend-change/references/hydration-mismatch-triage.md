# Hydration Mismatch (#418) Triage

React #418 means the server HTML and the client's first render disagree, so React discards the hydrated tree and re-renders from scratch. In production the message is minified: the `args[]` values are the giveaway.

| `args[]` | Meaning | Usual origin here |
| --- | --- | --- |
| `text` | A text node differs | Unpinned locale/timezone in formatted numbers and dates |
| `HTML` | A whole element/child list differs | Client-only state (storage, clock, media query) read during render |

## The rule

**Never read browser state inside a render path** — a lazy `useState` initializer, a module-level read, or derived render math. SSR has no `localStorage`, no visitor clock, no `matchMedia` result, so it renders the default while the client renders the stored value: different tree, guaranteed #418. Seed the value after mount instead, or resolve it in the route `loader` and pass it down as a prop.

Three consequences that cost time if missed:

1. **An unconditional persist effect clobbers what you are about to load.** `useEffect(() => localStorage.setItem(key, JSON.stringify(state)), [state])` fires on mount with the default state, before the load effect runs — the saved value is gone on the very page that was supposed to restore it. Load in the first effect declared, and gate the write behind a `hasLoadedRef` that the load effect sets.
2. **A module-level constant is no longer identical to a restored copy.** Guards like `msg !== INITIAL_GREETING` or `value !== DEFAULT_CONFIG` are reference comparisons; a value parsed back out of JSON is a new object, so the restored default takes the "user-created" branch (e.g. a promote/save action appears on the untouched greeting). Compare a stable field (`role` + content) instead of identity.
3. **Loading after mount means one frame of the default.** Say so when proposing the fix, and expect this user to reject a visible swap outright — "no flash, no CLS" — so lead with the `ClientOnly` + static-twin panel below instead of proposing flash-and-replace and being sent back. Do not reach for a cookie mirror to avoid the frame unless the value genuinely must be in the SSR HTML — a `/build` draft cookie works because a parked-idea card must exist server-side for CLS; a chat transcript is per-browser, large, and does not.

## Decide the origin from data first

1. Group `$exception` by `properties.$exception_fingerprint` + `$pathname` over 7–10 days, then pull one `$exception_list` per fingerprint. The stack is symbolicated: `throwOnHydrationMismatch` plus the caller frames name the component.
2. One route only, and a route whose UI holds per-browser state, is the storage shape. Many routes with dates/numbers is the locale shape.
3. Search the app for the pattern before theorising — `search_files` for `useState` in `apps/web/src`, then filter the hits for `localStorage|sessionStorage|window\.`; that finds every render-path browser read in one shot. A single hit is a single fix.

## Reproduce it on demand (live page, no deploy)

Hydration only runs on a real document load, so a client-side navigation proves nothing. Install a capture hook, then reload:

```python
hook = """
(() => {
  window.__errs = [];
  const orig = console.error;
  console.error = function (...a) {
    try { window.__errs.push(a.map(x => (x && x.message) ? x.message : String(x)).join(' | ')); } catch (e) {}
    return orig.apply(this, arguments);
  };
  window.addEventListener('error', e => window.__errs.push('WINDOWERR: ' + (e.message || '')));
})();
"""
cdp('Page.addScriptToEvaluateOnNewDocument', source=hook)   # then goto_url(...) and read window.__errs
```

Run three loads and quote the results — this is what turns a guess into a diagnosis:

- **control** — storage key absent → `[]` (proves the hook is not producing noise)
- **seeded** — write the key with a short value → `args[]=text`
- **real** — the key as an actual visitor would have it (long history) → `args[]=HTML`

The same hook settles the timezone theory: `Emulation.setTimezoneOverride` plus a reload reproduces a date-driven `text` mismatch identically.

## Guard it in the sitemap suite

`apps/web/src/test/hydration.test.tsx` renders each page with `ReactDOMServer.renderToString`, hydrates it into JSDOM, and asserts zero captured mismatch messages via `assertHydrationSymmetry` from `test/hydration-test-helper.tsx`.

- **It is a hand-maintained sitemap.** A page that is not listed is unguarded — which is how a page-level mismatch ships green. Add the page you are fixing to the suite in the same commit.
- **JSDOM cannot reproduce a storage-driven mismatch, so "no hydration errors" proves nothing on its own.** The helper's own SSR pass runs in JSDOM, where `window` exists, so an unguarded component reads `localStorage` during `renderToString` too — it renders the identical tree twice and stays "symmetric". Verified by mutation: remove the fix and the hydrate-and-assert-zero test still passes. Say this in the test's comment so nobody later reads it as coverage.
- **Assert the SSR payload instead — that is the assertion that fails when the fix is removed.** Seed the storage key, `renderToString` the page, and assert the HTML does **not** contain the seeded marker, and does not contain the live chrome (`<input`, `<form`) — while the fallback's own label (`Loading conversation`) is present. Also assert the restored conversation appears after the client mount, so "no error by never loading anything" cannot pass either.
- Seed and clear the storage key inside `try/finally`: a leaked key makes every later test in the file hydrate against the wrong state.
- **Keep the file under the repo's 800-LOC ceiling** (`agentic-fitness.test.ts` enforces it on `apps/web/src/**`). A page's worth of new fixtures pushes the sitemap file over; move the new page's checks into a sibling `test/hydration-<topic>.test.tsx` rather than trimming assertions to fit.

## When the SSR default is unacceptable: `ClientOnly` + a static twin

Use this shape when the storage-dependent value is per-browser, too large for a cookie, and a post-mount load would flash the default (a chat transcript, a saved draft, a device-specific view). `@tanstack/react-router` exports `ClientOnly` and `useHydrated` (a `useSyncExternalStore` whose `getServerSnapshot` is constantly `false`): children render only after hydration, so **the fallback is painted for the whole JS-load window — it is a real loading state, not a one-frame flash**. Price it against LCP before promising it.

1. Wrap only the storage-dependent panel; leave the page shell, meta and `PageLayout` on the server.
2. **Make the fallback a static twin, not a bar sketch.** Export the frame's class string (`chatFrameClass(isFullPage)`) and the header as a shared component used by both sides, and render the live primitives (`Button`, `Skeleton`) with the real labels inside `<span className="text-transparent select-none">`. Checked-in copy then cannot desync the two sides. Keep the invisible controls out of the tab order with `tabIndex={-1}` plus `pointer-events-none` — **not `disabled`**: `disabled:` styles dim the button (`opacity-50` in this design system), so every cold load ends with the Clear/chip/Send boxes popping to full contrast at the swap. A focusable node inside an `aria-hidden` subtree is still the bug to avoid, so `tabIndex={-1}` is what does that work. Give the skeleton prop the same required/optional shape as the real one; a default that differs (`isFullPage = true` vs `false`) silently ships a twin of the wrong size.
3. **A single-line `<input>` clips where a `div` twin wraps.** Put `block truncate` on the placeholder span, or the twin grows a line and the message area reflows at 360px (~16px measured).
4. Mirror overflow/scrollbar classes as well (`overflow-y-auto scrollbar-thin`), or bubble widths shift the moment restored history is tall enough to scroll.
5. Announce from a single `sr-only` `role="status"` span. Do **not** put `aria-busy` on the fallback node: it is removed wholesale at the swap, so the busy flag never flips and assistive tech may defer the announcement forever.
6. Keep pulse inside the design-system primitive. The repo's `design-variant-budget.test.tsx` allowlists `animate-pulse` per file (it includes `Skeleton.tsx`, not your new component), so build skeleton bars from `Skeleton` and size them with a wrapper `<div>` — do not add your file to the allowlist when a primitive already exists.

**A jsdom hydration-symmetry helper cannot catch the storage case, and a test that cannot fail is worse than no test.** The helper calls `renderToString` inside jsdom, where `window` exists, so an unguarded storage read renders the stored tree in *both* passes and the assertion stays green with the bug reintroduced — prove it by deleting the `ClientOnly` wrapper (or the `isInitialGreeting` guard) and watching the test pass anyway. Guard the properties that do discriminate instead: the SSR HTML must not contain the stored marker, the `<input>`, or the `<form>`; the twin's frame `className` must equal `chatFrameClass(true)`; its placeholder span must carry `truncate`; every twin `<button>` must have `tabIndex === -1`. Then run those mutations one at a time in a `cp -a` scratch copy and confirm each one turns a specific test red before trusting the suite. Geometry equality itself is browser-measured, not asserted — say so rather than implying coverage.

**Verify with measurements, never with eyes.** Disable JS (`Emulation.setScriptExecutionDisabled`) and load the HTTPS/build server: measure `getBoundingClientRect()` for the frame, the header and the composer; re-enable JS, reload, measure the same three at the same viewport. Quote all six numbers for 360px **and** 1280px — they must match. A vision pass comparing two screenshots invents layout shifts that are not in the box model; only the rects settle it. Then sum `layout-shift` entries from a `PerformanceObserver` (`{type: 'layout-shift', buffered: true}`, ignoring `hadRecentInput`) on the JS-enabled load and expect `0`, and re-run the storage-seeded repro for `window.__errs === []` plus the restored content actually on screen.
