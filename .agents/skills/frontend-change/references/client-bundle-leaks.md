# Removing a value from the client bundle

A literal "shipped to the browser" claim is proved only against build output, never against source.

## 1. Find every reader before deciding the fix

```bash
grep -rn "<the-literal>" apps/web/src --include='*.ts' --include='*.tsx' | grep -v '\.test\.'
```

Then for each hit, find who imports the symbol:

```bash
grep -rn "<SYMBOL>" apps/web/src | grep -v '\.test\.'
```

Two outcomes, two fixes:

- **Imported and never read** (only re-exported, or a UI flag computed from it): it is dead weight — delete
  the constant. Say in the summary that nothing read it, so "moved" would have been a lie.
- **Actually enforces access**: the gate must survive. Move the *list* server-side and leave the browser
  with a boolean.

The server file cannot keep a literal either when the route imports it — see step 3.

## 2. Server-side allowlist, env-only

```ts
// server module: no literal, so no sourcemap can carry one
function allowedEmails(): string[] {
    return (process.env.SOMETHING_ALLOWED_EMAILS ?? '')
        .split(',')
        .map((entry) => entry.trim())
        .filter(Boolean);
}
```

- Unset means **nobody** (fail closed). A hardcoded fallback reintroduces the literal in the same file, and
  the route's import drags that file into the client chunk's sourcemap.
- Expose a boolean server fn for the UI decision, and re-check the list inside the data fetch:
  `export const canViewXFn = createServerFn({ method: 'GET' }).handler(async () => …)`.
- Client: the route holds `'checking' | 'allowed' | 'denied'`, renders nothing while checking, and never
  compares addresses itself.
- Add the variable to the example env, the local `.env`, **and** the deployer's env file
  (`~/.config/benchify/web.env` for the benchify web deploy) — unset in production means the page 404s
  after deploy.

## 3. Verify against `dist/`, maps included

```bash
pnpm build:web
grep -rl "<the-literal>" apps/web/dist/client | wc -l   # must be 0
grep -rl "<the-literal>" apps/web/dist/server | wc -l   # 0 too when env-only
```

- A hit in `dist/client/assets/*.js.map` counts as a leak: sourcemaps embed the original sources of every
  module in the chunk graph, including server modules the route imports. `sourcemap: 'hidden'` removes the
  comment, not the `.map` file.
- Inspect which sources a map dragged in: `jq -r '.sources[]' dist/client/assets/<chunk>.js.map`.
- Test fixtures still containing the address are fine — they are not bundled. Grep the build, not `src`.

## 4. Worktree verification

A fresh `git worktree` has no `node_modules` and no `apps/*/.venv`, so every pnpm and pytest command fails
with "not found" that looks like a code error.

```bash
cd .worktrees/<kind>/<slug> && pnpm install --prefer-offline --silent
cd apps/web && pnpm exec tsc --noEmit && pnpm exec vitest run src
pnpm exec biome check --write apps/web/src   # biome fixes import order; re-run tsc after
```

For Python tests in a worktree, call the main checkout's interpreter
(`/path/to/repo/apps/engine/.venv/bin/python3`) — the worktree's `.venv` path does not exist.
