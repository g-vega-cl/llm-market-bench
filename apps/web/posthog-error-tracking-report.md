# PostHog Error Tracking

> **Deploy path:** production is **local Docker**, not Netlify.
> `docker/archive/watch_web_deploy.sh` polls `origin/main` and runs `docker/archive/deploy_web.sh`,
> which builds `docker/archive/Dockerfile.web` and serves the site from the `market-bench-web-app`
> container. `apps/web/netlify.toml` is retained only for the `@netlify/vite-plugin-tanstack-start`
> dev plugin and its config test — **Netlify is not the production deploy path**, so Netlify
> environment variables are never read by the deployed build.

## Source-map upload (what makes stack traces readable)

`apps/web/vite.config.ts` enables the `@posthog/rollup-plugin` source-map upload only when
`process.env.POSTHOG_API_KEY` starts with `phx_` **and** `POSTHOG_PROJECT_ID` is set. The Docker
build must forward those variables into the `builder` stage for the upload to run:

| Variable | Where it is set | Purpose |
|---|---|---|
| `POSTHOG_API_KEY` | `~/.config/benchify/web.env` (build env) | `phx_…` personal API key with **Error Tracking write** (`error_tracking:write`) scope — build-time only, never in the client bundle |
| `POSTHOG_PROJECT_ID` | `~/.config/benchify/web.env` | PostHog project id (`359142`) |
| `POSTHOG_HOST` | `~/.config/benchify/web.env` | PostHog host for the upload (e.g. `https://us.i.posthog.com`, or the `/p` reverse-proxy origin) |
| `VITE_PUBLIC_POSTHOG_PROJECT_TOKEN` | `~/.config/benchify/web.env` | `phc_…` **public** project token baked into the browser bundle so the SDK can send events |
| `VITE_PUBLIC_POSTHOG_HOST` | `~/.config/benchify/web.env` | Ingestion host used by the server-side `posthog-node` client |

The plumbing is wired in:

- `docker/archive/Dockerfile.web` — `builder` stage declares `ARG`/`ENV` for `POSTHOG_API_KEY`,
  `POSTHOG_PROJECT_ID`, `POSTHOG_HOST` (the builder stage is discarded, so the secret never
  reaches the runtime image).
- `docker/archive/docker-compose.yml` and `docker/archive/docker-compose.secondary.yml` — the
  `web-app` build forwards those three as build args from the environment.

## What you still need to do

1. Create a personal API key at https://us.posthog.com/source-maps-key using the **Source map
   upload** preset (grants `error_tracking:write`).
2. In `~/.config/benchify/web.env` (the file `deploy_web.sh` sources), set
   `POSTHOG_API_KEY` to that `phx_…` key, `POSTHOG_PROJECT_ID=359142`, and `POSTHOG_HOST` to the
   PostHog host. Confirm `VITE_PUBLIC_POSTHOG_PROJECT_TOKEN` and `VITE_PUBLIC_POSTHOG_HOST` are
   present.
3. Redeploy (push a web change, or run `docker/archive/deploy_web.sh` directly). The build log
   should print `PostHog sourcemaps uploaded`.

## What is wired now

Uncaught server exceptions and unhandled promise rejections are captured by the server-side
`posthog-node` client with exception autocapture enabled (`src/start.ts`). Browser-caught render
errors go through the root error boundary in `src/routes/__root.tsx` and
`src/components/ui/DefaultCatchBoundary.tsx`; browser initialization already has exception capture
enabled. No duplicate global error listeners were added.

Production builds emit hidden source maps and delete local maps after a successful upload. The
deploy build is `pnpm build:web` (client + SSR + `tsc --noEmit`).

## How to verify

1. `docker/archive/deploy_web.sh` build log prints `PostHog sourcemaps uploaded` (and no
   "`POSTHOG_API_KEY` must be a personal API key" warning).
2. PostHog → Error Tracking → Configuration → **Symbol sets** shows a new release.
3. Trigger an error and inspect https://us.posthog.com/project/359142/error_tracking — captured
   stack traces resolve to real source files instead of minified `index-*.js` frames.