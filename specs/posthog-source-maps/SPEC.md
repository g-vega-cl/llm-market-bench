# Source-map upload plumbing for PostHog Error Tracking (local Docker deploy)

**Objective** Make the production web build upload hidden source maps to PostHog Error Tracking so minified stack traces (e.g. `r.find is not a function`) symbolicate to real source files instead of raw minified chunks.

**Root cause** The production deploy is **local Docker** (`docker/archive/deploy_web.sh` → `Dockerfile.web`), NOT Netlify. `Dockerfile.web` and `docker-compose.yml(.secondary)` only pass `VITE_*` public args to `pnpm build:web`; they never forward `POSTHOG_API_KEY`, `POSTHOG_PROJECT_ID`, or `POSTHOG_HOST`. So `vite.config.ts` computes `posthogUploadEnabled = false` and the `@posthog/rollup-plugin` skips upload (0 symbol sets ever uploaded). The valid `phx_` personal key already exists in `~/.config/benchify/web.env` under `POSTHOG_PERSONAL_API_KEY` but `POSTHOG_API_KEY` still holds the rejected `phc_` key.

**Permitted Paths**
- `docker/archive/Dockerfile.web` — add builder-stage `ARG`/`ENV` for `POSTHOG_API_KEY`, `POSTHOG_PROJECT_ID`, `POSTHOG_HOST`.
- `docker/archive/docker-compose.yml` — add matching build args.
- `docker/archive/docker-compose.secondary.yml` — add matching build args.
- `apps/web/posthog-error-tracking-report.md` — rewrite to document the local-Docker deploy path.
- `docker/archive/README.md` — add "Netlify is not the production deploy path" note.
- `apps/web/netlify.toml` — add header comment (file is kept for the `@netlify/vite-plugin-tanstack-start` dev plugin + tests).
- `apps/web/src/features/legal/legal-content.ts` — remove Netlify from subprocessor list (factual correction).
- `apps/web/src/test/netlify-config.test.ts` — unchanged (netlify.toml content assertions still hold).
- Out-of-repo: `~/.config/benchify/web.env` — set `POSTHOG_API_KEY` to the valid `phx_…` key.

**Forbidden Red-Line Paths**
- `supabase/migrations/*.sql`
- `apps/engine/autoresearch/evaluator.py`
- `apps/engine/local_autoresearch/single_prompt_ratchet.py`
- `.github/workflows/*`
- New package / lockfile dependencies

**Mechanical Acceptance Criteria** (`WHEN ... THE SYSTEM SHALL ...`)
1. WHEN `Dockerfile.web` builder stage is inspected, THEN it declares `ARG POSTHOG_API_KEY`, `ARG POSTHOG_PROJECT_ID`, `ARG POSTHOG_HOST` and exports them as `ENV`.
2. WHEN `docker-compose.yml`/`docker-compose.secondary.yml` web-app build is inspected, THEN each passes `POSTHOG_API_KEY`, `POSTHOG_PROJECT_ID`, `POSTHOG_HOST` as build args sourced from env.
3. WHEN `vite.config.ts` runs `pnpm build:web` with `POSTHOG_API_KEY` starting with `phx_` and `POSTHOG_PROJECT_ID` set, THEN `posthogUploadEnabled` is `true` and `posthog({sourcemaps:{enabled:true}})` is instantiated.
4. WHEN the legal doc subprocessor list is inspected, THEN Netlify is not listed as a site-hosting/build processor.
5. WHEN `docker/archive/README.md` frontend-security section is inspected, THEN it states production is local Docker, not Netlify.
6. WHEN `pnpm build:web` runs in the worktree with a valid `phx_` key, THEN the build emits `PostHog sourcemaps uploaded` (or skips cleanly when key absent) and exits 0.

**Exact Verification Commands**
- `pnpm --filter web test --maxWorkers=4` (web tests incl. netlify-config test)
- `pnpm --filter web typecheck`
- `pnpm build:web` (builds client + SSR + tsc; upload skipped with warning if key absent — expected)
- New hermetic test `apps/web/src/test/posthog-sourcemap-args.test.ts` passes: parses Dockerfile.web + compose files, asserts POSTHOG args present.
