# Live Trader Root-Context Resilience

## Objective
Remove the root `publicConfig` RPC and the focus-refresh full-router invalidation that make `/live-trader` throw `Failed to fetch` / `publicConfig` errors on mobile and during deploys.

## Metric
`pnpm --filter web typecheck`, `pnpm build:web`, and the colocated vitest suites pass; an independent browser QA run of built `/live-trader` shows zero `$exception`/console errors across load, ticker/filter/page interaction, and focus refresh, with no `fetchRootContext` RPC after boot.

## Invariants
- Authenticated nav (Login/Logout) and logout context reset keep working.
- Google OAuth and browser Archive DB reads still resolve credentials when only runtime env (not `VITE_*`) is set.
- Hydration symmetry: SSR and client render the same tree with no hydration warnings.
- Window focus refresh still refetches fresh live-trader data (5s throttle, visibility guard, PostHog flag reload).
- Other `Failed to fetch` exceptions (real API outages) and chained real errors still reach PostHog.

## Simplest Acceptable Version
Inline public runtime config in the SSR document, make root `beforeLoad` fail soft to guest (never caching a degraded lookup), scope focus invalidation to the `/live-trader` match, and drop only `/live-trader` error-boundary captures of server-fn fetch aborts in `posthogBeforeSend` using the boundary capture contract (raw pre-symbolication frames carry only minified names, so frame-name matching is not reliable in production).

## Non-goals
- No database, engine, trading, or auth-provider changes.
- No redesign of HomePage data fetching or TanStack Query migration.

## Acceptance Criteria
- WHEN `fetchRootContext` rejects or returns undefined, THE SYSTEM SHALL render the root route with `user: null` instead of throwing.
- WHEN SSR renders the document, THE SYSTEM SHALL embed `PublicRuntimeConfig` in `script#benchify-public-config[type="application/json"]` with `<` escaped; the client SHALL hydrate runtime archive/auth config from it at boot.
- WHEN focus refresh fires on `/live-trader`, THE SYSTEM SHALL call `router.invalidate({ filter })` accepting only the `/live-trader` match and not the root match.
- WHEN `router.invalidate` runs with a filter excluding root, cached client root user context SHALL be retained; unfiltered/root-accepting invalidate SHALL clear it.
- WHEN `fetchRootContext` fails (Auth-service error or thrown error), `beforeLoad` SHALL mark the context degraded and SHALL NOT cache it; `RootDocument` SHALL clear any stale cached context when hydrated with a degraded context.
- WHEN a `$exception` is captured by `DefaultCatchBoundary` with `route_id: '/live-trader'`, `source: 'DefaultCatchBoundary'`, and every chained entry is `TypeError: Failed to fetch` with raw stack frames, `posthogBeforeSend` SHALL drop it (client abort of the server-function loader); failures from other routes/application code, frameless/non-TypeError entries, and chained errors SHALL pass.

## Permitted Paths
- `apps/web/src/lib/public-config.ts`, `apps/web/src/lib/public-config.server.ts`, `apps/web/src/lib/public-config.test.ts`
- `apps/web/src/routes/__root.tsx`, `apps/web/src/routes/-__root.test.tsx`, `apps/web/src/routes/-__root-config.test.tsx`, `apps/web/src/routes/-auth-routes.test.tsx`
- `apps/web/src/routes/live-trader.tsx`, `apps/web/src/routes/-live-trader.test.tsx`
- `apps/web/src/utils/posthog-filter.ts`, `apps/web/src/utils/posthog-filter.test.ts`
- `specs/live-trader-resilience/SPEC.md`
- `wiki/concepts/window-focus-refresh.md`, `wiki/concepts/auth-db-client-separation.md`, `wiki/concepts/posthog-stealth-proxy.md`, `wiki/entities/live-agent-trader.md`

## Forbidden Red-Line Paths
- `db/migrations/*`, `.github/workflows/*`, `apps/engine/**`

## Verification Commands
- `cd apps/web && pnpm exec vitest run src/lib/public-config.test.ts src/utils/posthog-filter.test.ts src/routes/-__root.test.tsx src/routes/-live-trader.test.tsx`
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `./.agents/skills/verify/scripts/verify.sh --web`
