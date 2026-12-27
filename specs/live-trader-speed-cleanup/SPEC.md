# Live Trader Speed & Cleanup

## Goal
Remove the manual refresh and footer-link clutter the user called out on `/live-trader`, loosen the cramped mobile trade ledger, and make SPY↔BTC switching instant with a visible navigating indicator when a navigation is slow.

## Scope
- `LiveAgentConsole.tsx`: remove the `Refresh Tape` button; keep the 5-minute automatic tape refresh and its countdown. Replace the header ribbon control slot with a polite `Loading...` status driven by `isNavigating`. Remove the `Autonomous intraday paper execution.` footer row and the `Memory Vault` / `Lab` links; keep only the memory-grounding note when references exist.
- `LiveTraderLedger.tsx`: give mobile rows breathing room without returning to a table — date/time left with the side badge at the right edge (BTC Agent block beside the badge), an auto-fit three-column grid with `gap-x-3 gap-y-2.5` for quantity, price, and realized P&L, two-line rationale preview, `py-3` row padding, and `Card padding="sm"`. Add an `isLoading` state: `aria-busy` on the ledger, a polite `Loading trades...` status, and disabled pager buttons while loading.
- `HomePage.tsx`: receive `ledgers: { spy, btc }` from the loader, memoize `bars`, select the active ticker's ledger, and delay the navigating indicator by 100ms so instant tab swaps do not flash `Loading...`.
- `routes/live-trader.tsx`: fetch both SPY and BTC/USD market feelings, bar sets, chart trades, and ledger pages in one loader pass. `loaderDeps` carries `asset` only when `page > 1`, so SPY↔BTC switches on page 1 keep the same route match and skip the loader; ticker changes use `replace: true` and `resetScroll: false`. `isNavigating` comes from `useRouterState` (`state.isLoading`).
- `routes/__root.tsx`: reuse the client-hydrated root context across search navigations instead of refetching `fetchRootContext` on every navigation. `RootDocument` wraps `router.invalidate` to clear the cached context before invalidating, so logout/auth changes force a fresh fetch. Server-side requests never read the client cache.
- Tests: update `LiveAgentConsole.test.tsx`, `LiveTraderLedger.test.tsx`, `HomePage.test.tsx`, and `routes/-live-trader.test.tsx` for the removed button/links, loading states, dual-ledger payload, and loaderDeps stability.
- Wiki: update `wiki/entities/live-agent-trader.md` for the new ribbon, footer, ledger layout, dual-asset loader, and root-context caching.

## Invariants
- Web-only: no API, RPC, database, migration, or engine changes.
- Every displayed number remains sourced from existing payloads; no new fields or fabricated data.
- SPY remains the default asset; `?asset=btc` and ledger `?page=N` behavior stay intact.
- `/chat`, `ChatInterface`, and the queue server functions/table remain untouched.
- No palette tokens outside existing surfaces, no shadows/blur/gradients, no viewport-breakpoint layout switches; flex-wrap and auto-fit grid only; no emojis; no HTML/SVG tooltips.

## Acceptance
- No `Refresh Tape` button, no `Autonomous intraday paper execution.` text, and no `/memories` or `/lab` links render on `/live-trader`; the memory-grounding note still renders when memories are consulted.
- On a 360px viewport the ledger row has no horizontal overflow (document `scrollWidth === innerWidth`), date/time and side badge read clearly, the three metrics sit in equal columns with legible labels, and rows without/with realized P&L measure cleanly without clipping.
- SPY↔BTC page-1 tab clicks update the active tab, URL, header, stance, chart, and ledger from preloaded data with no loader `/_serverFn` request and no root-context refetch; clicking during a slow loader shows `Loading...` and `Loading trades...` after 100ms.
- Ledger pagination disables Prev/Next and announces `Loading trades...` while navigating.
- Targeted vitest, `pnpm test --maxWorkers=4`, typecheck, biome, web build, `verify.sh --web`, `wiki_lint.py`, and cold review pass.
