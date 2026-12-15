# Pre-publish flow gate — how the pattern is done elsewhere, and the minimal build here

## The industry pattern (three layers)

1. **Preview deployment + visual diff review** — the mainstream form.
   - Chromatic (Storybook) extends Playwright's `test`/`expect`: each E2E run uploads a DOM+CSS archive of every snapshotted page, pixel-diffs it against the baseline, and links the review to the commit/PR.
   - Argos / Percy (BrowserStack) / Happo: the same shape. Argos triggers Playwright from a `deployment_status` (or Vercel `repository_dispatch`) event against the branch preview URL and posts the diff in the PR.
   - Vercel/Netlify/Cloudflare preview deployments: every non-production branch gets a live URL; review happens against the real build.
2. **Video as evidence, not as the assertion** — closest to a founder's pitch.
   - Meticulous records real user sessions, replays them against before/after builds, diffs keyframes, and posts an impact summary on the PR. It mocks/replays network responses so the run is deterministic.
   - QA Wolf: managed Playwright, bug reports carry video + logs.
   - Simon Willison's shot-scraper `video` (storyboard YAML + Playwright, `--mp4`) — agent record a demo of its work.
3. **What Playwright's maintainers say about video** — best-practices page: use the trace viewer instead of videos and screenshots for CI failures; a trace has DOM snapshots before/after each action plus network, console, action log. Video-mode trap: `on-first-retry` records nothing unless retries are on; `retain-on-failure` pays encode cost on every passing test.

Conclusion for a pre-publish gate: **assertions + trace on failure beat a video**. Video is only worth it when the reviewer is a non-engineer who must be shown the flow.

## Why the gate must be pre-commit here

`llm-market-bench` web deploys automatically after merge (timer → deploy watcher). There is no preview environment. CI runs post-merge. So the only place a check can block a broken flow is the worktree, before commit — hook it into `/verify` when the diff touches `apps/web/src/routes/**` or shared components on the flow.

Existing layers and their blind spots:

| Layer | Sees | Misses |
|---|---|---|
| vitest/jsdom | components, clicks, assertions | layout, real navigation, network |
| `scripts/render-audit.mjs` | one route's geometry at 5 widths (system chromium over raw CDP) | interaction, multi-page flow |
| qa §3 screenshots | rendered pixels, reviewed by an agent | assertions, pass/fail exit code |

## Minimal gate (one devDep, three files)

- `@playwright/test` root devDep, `pnpm exec playwright install chromium` once.
- Config: `baseURL` from env pointing at the served worktree build; `viewport: { width: 1280, height: 900 }`; `retries: 0`; `workers: 1`; `use: { screenshot: 'only-on-failure', trace: 'retain-on-first-failure' }`.
- One spec per changed feature: `page.goto(changedRoute)` → clicks through the flow → per step `await expect(page).toHaveURL(...)` + one visible element → collect `page.on('console')` errors and failed responses, assert both empty.
- Runner exits nonzero on any of the above; print the failure screenshot and `trace.zip` path. No retries.
- Read-only data (pages read from public PostgREST) keeps the gate safe to run anywhere; stub a live-number fetch with `page.route` only if ticker movement makes a frame unreadable.

## As built (the working shape)

Files:

- `e2e/playwright.config.ts` — root via `__dirname` (the root `package.json` has no `"type": "module"`; Playwright loads `.ts` configs as CJS and `import.meta.url` throws `SyntaxError: Cannot use 'import.meta' outside a module`). `webServer: { command: 'pnpm start', cwd: '<repo>/apps/web', port, reuseExistingServer: false, env: serverEnv() }`; `serverEnv()` copies `process.env` and merges the main checkout's `apps/web/.env`, located from `git rev-parse --git-common-dir` (a worktree has no `.env`; sourcing one in bash is blocked by the host's secret-protection gate, so do it in node and never print it). `outputDir: '<repo>/test-results'`.
- `e2e/new-user-flow.spec.ts` — the visitor path: `/` → first `a[href^="/portfolios/"]` card → click → assert URL + visible headings; collect `pageerror`, `response` ≥ 400 and console errors into a list and assert it empty at the end.
- flow-check script (planned, not yet in repo; belongs in `scripts/`) — `pnpm --filter web build` into `.scratch/flow-check-build.log`, then `pnpm exec playwright test --config e2e/playwright.config.ts`.
- `.gitignore` — `test-results/`, `playwright-report/`.
- Hook: the `verify` skill's `apps/web/**` scope row and Tier 5 item say to run the flow-check script once it exists, when the new-feature path changed.

Install once per machine: `pnpm add -D -w @playwright/test` then `pnpm exec playwright install chromium` (~130 MB into `~/.cache/ms-playwright`; a worktree `pnpm add` can also leave an untracked `.husky/_` — don't commit it).

Traps that cost iterations:

- **Probe the served build's DOM and redirects before writing the spec.** `/leaderboard` 301s to `/` (home is the leaderboard), and portfolio detail pages link no `/companies/<ticker>`. The clickable path is two hops; route files suggested four.
- **Local analytics 404s are noise.** PostHog's first-party proxy (`/p/flags`, `/p/array/.../config`, `/p/static/...`) is not served on localhost. Allowlist `/\/p\/[a-z/]+/` in the failed-response assertion; skip console messages starting `Failed to load resource` because they repeat the response event with no URL to filter on.
- **Prove the gate can fail.** Rename a heading the spec asserts in its component (`Current Positions` → `Holdings`), run the script, expect exit 1 and `test-results/<test>/test-failed-1.png` + `trace.zip`, then restore the file (`git status` clean). Do this once per gate before trusting a green run.
- SSR HTML of data-driven pages is a shell (no `h1`, no entity links): read the path from a real browser evaluate, not from `curl` output, for TanStack Start routes that hydrate their data client-side.

## Explicitly later (do not build in phase 0)

- Checked-in flow library + diff→flow manifest (when the same flow has been recorded twice)
- CI job / PR comment (when the gate has caught a real bug)
- Pixel baseline diffs and preview deployments (when review happens per PR, not on request)
- Auth/write flows (need a Supabase test user and seeded state)
