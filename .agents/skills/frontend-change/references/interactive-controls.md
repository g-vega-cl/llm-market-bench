# Interactive Controls: Non-Flashing Fetches, Pending Links & Voxel Primitives

Three rules govern any page control whose selection drives data or navigation: the
fetch must not remount the page, a navigating control must look and behave pending
(§4), and the control chrome must be Voxel, never OS-drawn (§5).

## 1. Why a selection change can blank the whole page

Chain, verified in this repo's stack (`@tanstack/react-router` 1.170.x):

1. The page (not the route) calls `useSuspenseQuery` with a key built from state,
   e.g. `portfolioQueries.benchmarks.history({ tickers: [selected], startDate, endDate })`.
2. A new selection produces an unseen key, so the hook throws a promise.
3. `apps/web/src/router.tsx` sets no `defaultPendingComponent`, and no route sets
   `pendingComponent`.
4. `Match.js` renders the root `<Outlet>` children as
   `<Suspense fallback={renderPending(router)}>`, and `renderPending()` returns
   `null` when both `route.pendingComponent` and `router.options.defaultPendingComponent`
   are unset.
5. React unmounts the entire route subtree and paints `null`. Symptoms the user
   reports: white flash, "the page reloads", scroll position lost, chart redrawn
   from scratch (d3 effects `selectAll('*').remove()`), tables disappearing briefly.

Confirm it before changing code:

```sh
grep -rn "useSuspenseQuery" apps/web/src/features/<feature>
grep -rn "pendingComponent\|defaultPendingComponent" apps/web/src   # empty = null fallback
```

`staleTime: Number.POSITIVE_INFINITY` does not prevent this — a new key is a new
cache entry regardless of staleness.

## 2. Fix patterns (in preference order)

| Situation | Pattern |
| :--- | :--- |
| Control picks one slice of data the page already has | Fetch **all** variants once under a fixed key, then treat the selection as a pure client-side index. Zero fetch, zero suspense on flip. This is what `/portfolios` does. |
| Data is genuinely per-selection and cheap to keep | `useQuery` (not suspense) + `enabled: Boolean(selection)` + `placeholderData: keepPreviousData`, and tolerate `data === undefined` in children. |
| Selection changes only the window of the same payload | Precompute every window during render (`precomputeAllTimeframes`-style) instead of refetching. |

`keepPreviousData` is the established marker of the correct pattern in this repo —
`grep -rn "keepPreviousData" apps/web/src/features` to find a working example before
inventing one.

Do not "fix" the flash by adding a `pendingComponent` or a spinner above the page:
the page should never have suspended. A Suspense boundary at the route only makes
the blast radius visible instead of removing it.

## 3. Regression test for a flash bug

The observable contract is "the page content stays mounted". Wrap the page under
test in a real boundary and hold the fetch unresolved:

```tsx
render(
  <Suspense fallback={<div>FALLBACK</div>}>
    <Page ... benchmarkFetchFn={() => new Promise(() => {})} />
  </Suspense>,
);
// change the selection, then:
expect(screen.queryByText('FALLBACK')).not.toBeInTheDocument();
expect(screen.getByText(/Total Equity/)).toBeInTheDocument();
```

The failing version renders `FALLBACK` and loses the header — that is the RED state.
Do not mock `useSuspenseQuery`/`useQuery` away in this test; the suspension behaviour
is the thing under test.

## 4. Navigation-pending affordances for a link inside a card

A row/card whose title navigates needs two things that are easy to forget: a signal
that it is clickable at all, and a signal that the click is being handled.

**Affordance.** `hover:text-accent` alone fails on touch (no hover state exists) and
fails a11y review (colour-only). Render an always-visible chevron inside the link and
let CSS carry the motion:

```tsx
<Link to="/build" search={{ recipeId: item.id }} disabled={isActionDisabled}
  aria-disabled={isActionDisabled || undefined}
  aria-label={`${item.name} (open recipe workspace)`}
  onClick={guardDuplicateClick}
  className="group/open inline-flex min-w-0 items-center gap-1.5 text-sm font-bold text-voxel-ink hover:text-accent hover:underline underline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">
  <span className="min-w-0 break-words">{item.name}</span>
  <svg aria-hidden="true" /* decorative: no <title>, per SKILL rule 4 */
    className="w-4 h-4 shrink-0 text-voxel-muted transition-transform group-hover/open:translate-x-0.5 group-hover/open:text-accent">
    <polyline points="9 6 15 12 9 18" />
  </svg>
</Link>
```

The group must be **named** (`group/open` / `group-hover/open:`): DS `Card` already
renders an unnamed `group`, so plain `group-hover:` fires on whole-card hover and the
chevron animates when the pointer is nowhere near the link.

Name the link with an explicit `aria-label` (`"<name> (open recipe workspace)"`) rather
than appending an `sr-only` span to its text. The accessible-name algorithm joins
adjacent element contributions with its own whitespace, so a link built as
`<span>{name}</span><span class="sr-only"> — open recipe workspace</span>` renders a name
that matches neither the exact string nor a one-space regex, while each half matches
alone — an un-writable assertion that reads like a broken component. The explicit label
also covers the a11y half of the ask: with the chevron `aria-hidden`, the affordance was
otherwise visual-only for screen-reader users.

**Pending, derived from the router.** `router.state.location` is the *in-flight*
target while `router.state.status === 'pending'`, so one selector gives a state that
clears itself:

```tsx
const pendingRecipeId = useRouterState({
  select: (s) => pendingRecipeTarget(s.status, s.location)?.recipeId ?? null,
});
const pendingDestination = useRouterState({
  select: (s) => pendingRecipeTarget(s.status, s.location)?.destination ?? null,
});
```

Two selectors returning primitives, not one returning an object: `useRouterState`
subscribes through `useSyncExternalStore`, so a selector that allocates a fresh
`{ recipeId, destination }` on each notification is a new snapshot every time.

Keep the extractor pure and defensive (the pending `search` can arrive as an object or
a raw string, depending on the route's `validateSearch`), and return *which* link was
clicked so the copy stays honest — one shared id makes the LIVE badge announce the
workspace text:

```ts
export type PendingRecipeTarget = { recipeId: string; destination: 'workspace' | 'live' };

export function pendingRecipeTarget(
  status: 'pending' | 'idle',
  location: { pathname?: string; search?: unknown },
): PendingRecipeTarget | null {
  if (status !== 'pending') return null;
  // Path shape wins over the query: `/recipes/live/<id>?recipeId=other` is a live nav.
  const m = /^\/recipes\/live\/([^/?#]+)/.exec(location.pathname ?? '');
  if (m) return { recipeId: decodeURIComponent(m[1]), destination: 'live' };
  const search = typeof location.search === 'string'
    ? Object.fromEntries(new URLSearchParams(location.search))
    : (location.search as Record<string, unknown> | undefined);
  if (typeof search?.recipeId === 'string' && search.recipeId.trim()) {
    return { recipeId: search.recipeId.trim(), destination: 'workspace' };
  }
  return null;
}
```

Do **not** mirror this in `useState` set from `onClick`: a blocked or aborted
navigation never unmounts the page, so the card stays disabled forever. A timeout to
re-enable is the same bug with extra jitter. `Link`'s children render-prop exposes
`{ isActive }` only in 1.170 — there is no per-link transition flag.

`disabled` on a TanStack `Link` sets `aria-disabled` itself and drops `href`, so the
anchor loses its implicit `link` role while pending — assert the pending state through
`data-testid` and the `aria-disabled` attribute, not `getByRole('link')` (that query
stops matching the instant the card goes busy). Setting `aria-disabled` explicitly is
still worth it: it keeps the intent readable in the component and in a mocked anchor.

**While pending**: `aria-busy="true"` on the **actions row**, never on the card that also
contains the `role="status"` line — ARIA lets AT withhold a busy subtree's updates, so an
ancestor `aria-busy` can suppress the exact announcement it was meant to accompany.
**Both** links disabled (`href` gone) so neither destination can be re-fired; name muted;
chevron swapped for the `Button` pending
dot (`data-slot="button-pending-dot"`, `inline-block w-2 h-2 rounded-none bg-current animate-pulse motion-reduce:animate-none` — reuse the primitive's classes, never a spinner)
inside a fixed `w-4 h-4` slot, otherwise the 16 px → 8 px swap reflows the name;
one Tier-3 line naming the destination (`Opening bot…` / `Opening live view…`) carrying
`role="status"` on its own node — `role="status"` already implies the polite live region,
so a duplicate `aria-live="polite"` is noise and `aria-busy` on a plain `div` is not
announced at all.

**Two locks, not one.** The card's own navigation disables that card; a live-toggle or
removal in flight must disable the links too, or the user clicks through, the page
unmounts, and the mutation's in-flow success/error message dies with it. Give the page
a non-navigation lock (`isActionLocked`) and let the card own its own pending:
`isActionDisabled = isLocked || pendingDestination !== null`. Do **not** extend that lock
to sibling cards while a navigation is in flight: nothing is lost when one navigation
replaces another, and greying every other card's buttons with no status line of their own
reads as a broken page.

**`disabled` alone does not stop a double click.** It takes effect after React commits
the router's pending state, and `commitLocation` dedupes against the *committed*
location, so two clicks in one frame push `/build?recipeId=X` twice and Back then needs
two presses. Read the router synchronously instead of arming a latch of your own —
`navigate()` sets `status = 'pending'` inside the first click's call stack
(`router.batch(() => stores.status.set('pending'))`, `router-core/dist/esm/load-client.js`),
so the duplicate click already sees it:

```tsx
const router = useRouter();

const guardDuplicateClick = (event: ReactMouseEvent<HTMLAnchorElement>) => {
  // A modified/aux click opens a tab or a browser path and never navigates in-app:
  // swallowing it would both break that gesture and arm a latch nothing clears.
  if (
    isActionDisabled || event.defaultPrevented || event.button !== 0 ||
    event.metaKey || event.ctrlKey || event.shiftKey || event.altKey
  ) {
    if (isActionDisabled) event.preventDefault();
    return;
  }
  if (router.state.status === 'pending') event.preventDefault();
};
```

A `useRef` latch cleared by `useEffect(() => { if (!isOpening) ref.current = false })`
looks equivalent and is not: nothing flips `isOpening` when the click never navigates
(ctrl/cmd-click, or a click on an `aria-disabled`, `href`-less anchor), so the latch stays
armed and the card — `href` restored, chevron back, no `aria-disabled` — swallows every
subsequent click until the component remounts. Regression-test both gestures: a modified
click then a plain click must each reach the browser, and a click on the locked link must
be prevented.

**Test shape.** The page suite's hand-rolled router mock has to export the new hook —
mutable fixture, so one test can flip it:

```tsx
let mockRouterState = { status: 'idle', location: { search: {}, pathname: '/recipes' } };
vi.mock('@tanstack/react-router', () => ({
  Link: ({ to, children, disabled, ...rest }) => (
    <a href={disabled ? undefined : hrefFor(to)} aria-disabled={disabled || undefined} {...rest}>{children}</a>
  ),
  useRouterState: ({ select }) => select(mockRouterState),
  useRouter: () => ({ state: mockRouterState }),
}));
// pending test:
mockRouterState = { status: 'pending', location: { search: { recipeId: 'bot-2' }, pathname: '/build' } };
render(<RecipeDashboardPage initialUserRecipes={sampleBots} />);
expect(screen.getByTestId('bot-actions-bot-2')).toHaveAttribute('aria-busy', 'true');
expect(screen.getByTestId('bot-open-bot-2')).not.toHaveAttribute('href');
// the card that is NOT navigating stays live
expect(screen.getByTestId('bot-open-bot-1')).toHaveAttribute('href', '/build?recipeId=bot-1');
```

The failing-first assertion for the affordance half is simply that the idle card
exposes the chevron (`getByTestId('bot-open-chevron')`) — it does not exist before the
change, so that is the RED state; do not settle for asserting the `<a href>` that
already worked.

## 5. Voxel control primitives

| Control | Use when | Notes |
| :--- | :--- | :--- |
| DS `Select` | many options, low visual weight, popup acceptable | Import from `@llm-market-bench/ui-design-system`; wrapper already applies `.voxel-trough`, `rounded-none`, focus ring. The option list itself is still OS-drawn — only the trigger is themed. |
| In-flow chip / toggle grid | selection is a primary interaction or must be fully themed | `.voxel-trough` slot containing equal-width chips (`grid-cols-[repeat(auto-fit,minmax(min(100%,11rem),1fr))] gap-2`), `aria-pressed` on each, active = solid accent / rest ghost. Matches the 7D/30D/90D/ALL row and the comparison-agent chips. Zero popovers, so it also satisfies the no-floating-popover rule. |
| Native `<select>` with custom classes | never | `bg-white`/`border-zinc-*`/`focus:ring-sky-*` are pre-design-system leftovers; the popup stays OS-white no matter what the trigger looks like. |

Chips need an explicit clear affordance (a leading `None` chip) when the underlying
state is a nullable single selection — a radio-like grid with no unselect path traps
the user.

Theming checklist while in the component: boxel tokens only (`boxel-canvas`,
`boxel-surface`, `boxel-trough`, `boxel-bevel-hi/lo`, `boxel-ink`, `boxel-muted`),
zero `sm:`/`md:`/`lg:` breakpoints (use `flex-wrap` + `auto-fit` + `min-w-0`),
zero inline `style` objects, no `mb-*`/`m-*` (parent owns `gap-2`/`gap-4`), and
Tier 2 typography (`text-sm font-bold`) for control labels.

## 6. Status surfaces: one axis per block

A page that already renders a work-status strip (`draft not saved`, `backtest running`,
`prompt needed`) and then gains a *schedule* state has two independent axes. Render them
separately; the temptation to fold the new state into the existing strip produces a
badge that contradicts itself.

| Axis | Owner | Values |
| :--- | :--- | :--- |
| Schedule / live | new first block (`BuilderBotLiveStatus` on `/build`) | `PAUSED` · `LIVE ON (30m)` · `SCHEDULE UNKNOWN` (tri-state source; no Turbo label — Turbo appears only in the next-run line) |
| Work | `BuilderStatusStrip` (`WorkspaceStatus` union) | `PROMPT NEEDED` · `RUN IN FLIGHT` · `FALLBACK` · `LIVE RECOMMENDED` · `SAVED BOT` · `BOT READY` |

Rules that survived review:

- **Do not relabel the existing strip to absorb the new axis.** Renaming the union's
  `live_active` label to `BOT READY` so the new block could own "LIVE" made a bot whose
  live turns were failing report `BOT READY`; the state was true on one axis and false on
  the other. Delete the member instead of re-purposing it.
- **Deleting a precedence member relocates every guard it implied.** `live_active`
  short-circuited the branches below it, so removing it made `fallback_template` reachable
  *for scheduled bots* — and that branch alone returned `showLiveWarning: hasLiveWarning`,
  which would render "Enable Live (30m)" directly under a `LIVE ON` badge. After such a
  deletion, walk each remaining branch and make its guard explicit
  (`args.hasLiveWarning && args.isCurrentlyScheduledLive === false` in both branches —
  *known paused*, never `!== true`, see the tri-state bullet below), then write a
  test that renders the newly reachable combination.
- **The badge is the live region; the countdown is not.** `role="status" aria-live="polite"`
  on the badge only. A label like `TURBO (5m) · 3m left` changes every minute (`Math.ceil`
  on the remaining window) and announces ~60 times per turbo window; keep the stable state
  word in the badge and put the remaining time in the adjacent next-run line, outside the
  region. Same split as the elapsed-seconds counter in `BuilderStatusStrip`.
- **Unknown is not empty.** A loader that `.catch(() => null)` collapses "unauthorized",
  "not found" and "network blip" into one value; the block must not translate that into
  `No live turns yet`. Thread `known` through the formatter —
  `Boolean(snapshot) && Array.isArray(snapshot.runs)` — so an unread block reads
  `Live history not loaded`, and only a successful read with zero rows may claim an empty
  history. Prefer "not loaded" to "unavailable": the block also mounts with no read at all
  (saving from the chat panel stamps `strategy.id`, so `snapshot` is `null` on a bot that
  was never fetched), and "unavailable" asserts a failure that never happened. Log before
  degrading — `console.error('[build] live snapshot read failed; degrading', err)` — so an
  outage is not indistinguishable from an empty history. A `switch` on a status enum must
  not end in `default: 'cancelled'`: print the raw status, because a future
  `skipped`/`expired` is not a cancellation.
- **A user-facing state flag comes from the payload, not from a paginated list.**
  `isCurrentlyScheduledLive` derived from `userRecipes.find(...)` (`fetchUserRecipes` is
  `.limit(20)`) reported `PAUSED / Next run Paused` for a live bot that fell outside the
  window — beside that same bot's live equity — and the `!isCurrentlyScheduledLive` guards
  then re-armed `Enable Live (30m)` and `LIVE RECOMMENDED` on a bot that was already live.
  Model it as `boolean | null` instead, resolved in one pure helper
  (`resolveScheduledLive`): an **owned** snapshot (`liveMeta.isOwner === true`) wins unless
  this page mutated the row (then the local list is fresher), else the list record, else
  `null` → `SCHEDULE UNKNOWN` / `Next run unknown`. The `??` fix
  (`currentSavedRecord?.is_live ?? snapshot.liveMeta.isLive`) still collapses "neither read
  resolved" into `false`, i.e. a confident `PAUSED` for a bot whose snapshot read failed;
  and a snapshot with `isOwner: false` is someone else's schedule, so ignore it — and gate
  the ledger and run-history lines on the same flag, not just the badge. Every downstream
  guard then tests `isCurrentlyScheduledLive === false` (known paused), never `!flag` or
  `!== true`: both of those are true for `null`, so the round that introduced the tri-state
  still rendered `LIVE RECOMMENDED` plus "Enable Live (30m)" directly under a
  `SCHEDULE UNKNOWN` badge. An **unsaved draft** (no `id`) is known-paused, not unknown —
  return `false` there, because `null` flips every existing "advise live after a compile"
  test and hides the CTA on exactly the bots that need it. Gate the loader's heavy live read
  on the *owned* id (`initialStrategy?.id`; `fetchRecipeById` leaves it undefined for
  non-owners) rather than on `deps.recipeId`, or a shared public-recipe URL pays a
  service-role read of a ledger the block never renders. Extract the helper rather
  than inlining — three sources in the component pushed biome's cognitive complexity to 19
  (cap 15) — and unit-test the matrix: unknown, snapshot-only, not-owned, mutated-here, and
  list-only. The fixture that seeds `initialUserRecipes` cannot
  catch this — add one with an empty list and `liveMeta.isLive: true`.
- **A return percentage needs a stored anchor.** `paper_cash` is *current* cash; only fork
  resets it to 10 000 and restore deliberately preserves the ledger, so `(equity - 10000)`
  is invented arithmetic (zero-hardcoded-fallbacks rule). Print the stored figures —
  `Equity $10,412.49 · Cash $4,120.00`, two decimals so a sub-dollar move is not rounded
  into `$0` — and name the missing `start_cash` in the report instead of guessing it.
- **Align the clock to the boundary you display.** A free-running `setInterval(30_000)`
  started at mount advertises a slot that has already passed for up to a full tick, and
  the tests hide it by advancing exactly one tick. Chain a `setTimeout` to the next
  wall-clock minute (`60_000 - Date.now() % 60_000 + 100`, re-armed after each fire) so
  `getNextLiveSlotLabel(now)` flips within ~100 ms of the :00/:30 boundary; a test that
  mounts at `14:29:00` and advances 120 s then proves the flip. Two companions: re-read the
  clock in the mount effect (`setNow(new Date())` before arming the timeout) because
  `suppressHydrationWarning` only hides the SSR/client skew — the server's label otherwise
  survives until the first tick, up to a minute later — and wrap the whole thing in
  `act(() => { vi.advanceTimersByTime(120_000); })` in tests, since React batches the
  state update outside it and the assertion otherwise runs against the pre-tick DOM.
- **A one-shot loader snapshot is stale by the time it is interesting.** Ship it (it is
  the same read the detail page uses), but say so in the report: nothing refetches after a
  toggle or a 30-minute turn, so the money line is loader-time truth. Offer the follow-ups
  explicitly — a narrow `{ isLive, totalEquity, cash, lastRun }` server fn to take the
  heavy live read off the route's critical path, and a poll/invalidations for the ledger.
  This user keeps the minimal shape and wants the alternatives stated, not pre-built.
