# Gated Routes & Auth Return Paths (TanStack Start)

How an anonymous visitor reaches a gated route, sees the right auth card, and lands back where they
were going. Recipe for `/_authed`-style guards in `apps/web`.

## The shape that works

1. **Guard throws a redirect, not an error.** In `routes/_authed.tsx`:

   ```ts
   beforeLoad: ({ context, location }) => {
       if (!context.user) {
           throw redirect({
               to: '/auth',
               search: buildAuthRedirectSearch(location.pathname, location.searchStr),
               replace: true,
           });
       }
   }
   ```

   `throw new Error('Not authenticated')` renders the route `errorComponent` and SSR answers **500**
   with an error page; `throw redirect(...)` is a real **307** with `Location: /auth?redirect=%2Frecipes`
   and the card renders as a 200. Deep links survive because `pathname + searchStr` is carried.
   Keep the error component's inline `<Login />` as a fallback for other errors.

2. **Sanitise in one place.** Put `buildAuthRedirectSearch(pathname, searchStr)` in
   `shared/auth/redirect.ts` next to `sanitizeRedirectPath`, and add the new auth path (`/auth`) to
   `AUTH_SELF_PATHS`. The guard must never compose a redirect target by hand: a value that starts with
   `//`, `\\`, or a control character must collapse to `/`, or the auth card becomes an open redirect.
   `AUTH_SELF_PATHS` also drives `buildOAuthCallbackUrl`, so a missing `/auth` entry sends the OAuth
   callback back to the auth card instead of the destination.

3. **Auth route validates the param.** `routes/auth.tsx` (`validateSearch` → `sanitizeRedirectPath`) and
   the `/login` alias both pass it into the card as a prop:

   ```ts
   validateSearch: (search: Record<string, unknown>) => ({
       redirect: typeof search.redirect === 'string'
           ? sanitizeRedirectPath(search.redirect)
           : undefined,
   })
   ```

4. **The card takes the path as input, not from `window`.** `Auth` keeps its browser fallback for the
   in-place gate but prefers `redirectPath ?? resolveCurrentReturnPath()`. The value drives three things
   that must all agree: the context panel (e.g. the Recipe Studio beta panel when the path starts with
   `/recipes`), the OAuth `next` param (`buildOAuthCallbackUrl(origin, returnPath)`), and the signup
   `redirectUrl`. `Login` navigates to the same value after success. Reading only `window.location` makes
   the panel disappear on `/auth`, because the auth path is itself an auth self-path.

## Verify it locally before shipping

```sh
pnpm exec vite dev --port 3199 --strictPort          # dev SSR honours the same guard
curl -s -o /dev/null -D - localhost:3199/recipes     # expect 307, location: /auth?redirect=%2Frecipes
curl -s -o /dev/null -D - 'localhost:3199/recipes?recipeId=abc'
                                                     # expect redirect=%2Frecipes%3FrecipeId%3Dabc
curl -s 'localhost:3199/auth?redirect=%2Frecipes' | grep -c 'Free Beta Access'   # 1
curl -s 'localhost:3199/auth' | grep -c 'Free Beta Access'                       # 0
curl -s -L -o /dev/null -w '%{num_redirects} %{url_effective}\n' \
  'localhost:3199/auth/callback?next=%2Frecipes'     # settles on the card, no loop
```

## Pitfalls

- **A new `auth.tsx` re-parents `auth.callback.tsx`.** File-based routing nests `a.b.tsx` under `a.tsx`,
  so adding the parent changes the callback's match chain. It still works when the callback is
  loader-only (its `throw redirect` settles before render), but re-curl `/auth/callback?next=/recipes`
  after adding it. If the child ever gains a component, the parent must render `<Outlet />`.
- **`routeTree.gen.ts` is generated at build time.** `tsc --noEmit` fails with `Argument of type '"/auth"'
  is not assignable to 'keyof FileRoutesByPath'` until you run `pnpm run build` (the vite plugin rewrites
  the tree). Build first, then typecheck; commit the regenerated `routeTree.gen.ts`.
- **Test the guard through its options, not through a router.** Importing the route module is enough:
  call `Route.options.beforeLoad({ context, location })` inside `try/catch`, then assert with
  `isRedirect(thrown)` from `@tanstack/react-router` and read `thrown.status === 307` plus
  `thrown.options.to` / `.options.search`. Mock `~/lib/auth` so the module's `createServerFn` imports stay
  inert.
- **Anonymous 500s on authed routes were the old symptom.** If you still see one after this change, the
  guard is not the code path being hit — check that the route is actually under `_authed` and that the
  redirect helper returns a relative path (an absolute `href` is treated as a full-document navigation).

## Auth card copy (subtitle, gate callout)

The auth card's prose is not inline JSX — it comes from two pure resolvers at the top of
`shared/auth/components/Auth.tsx`, neither exported:

- `resolveAuthSubtitle(isSignup, isRecipesGate)` — one sentence, four variants: signup vs login, each
  narrowed to backtests/live paper sessions when the return path is `/recipes*`.
- `resolveGateCallout(returnPath)` — title + body for the recessed `bg-stone border border-rule rounded` panel, keyed on
  `/recipes*`, `/build?starter=`, plain `/build`, and `null` for everything else.

One card therefore renders up to six different sentences. Change only the variant the user asked for,
and say in the reply which siblings you left alone (the `/recipes` gate variant and the signup copy are
the usual ones) — a wholesale rewrite silently changes the gated-route funnel copy.

### Verify a capability claim before promising it

The card makes product claims, so check the mechanism in the wiki before writing them, then report the
risk rather than resolving it silently in either direction. User recipe bots run on a **daily paper
cadence — 3 live paper turns/day** (`auto-go`); the only real-time intraday trader (1-minute tape,
5-minute turns) is the homepage `live-spy-trader` demo. Copy saying users "run their bots in real time"
so overclaims intraday execution. Surface it, offer an accurate alternative ("run your bots live on
paper", "on live market data"), and let the user pick — they may still want the punchier claim, and that
is their call to make, not yours.

### RED first, even for a one-line string change

No existing test asserted the subtitle, so add one: `render(<Auth />)` plus an exact-string
`screen.getByText(...)` in `shared/auth/components/Auth.test.tsx`, run before the source edit to watch it
fail. Verify from `apps/web`:

```sh
pnpm vitest run src/shared/auth/components/Auth.test.tsx --maxWorkers=4   # RED, then GREEN
pnpm run typecheck                                                        # from apps/web
```

plus `pnpm biome check <changed files>` from the repo root. The wiki page
`concepts/google-only-auth.md` documents the subtitle's behavior without quoting the strings, so a
copy-only change needs no wiki edit — but re-read it before making that claim.

### Choosing wording is not approval

Answering a wording question (a `clarify` pick among candidate sentences) settles the copy, not the
gate. Present the finalized one-line plan — files, lines, what stays untouched, tests to run — and wait
for the explicit "go ahead" before editing. Copy and microcopy are code changes under Plan First.
