# Lint / typecheck / build gates in a pnpm web workspace

For CI jobs whose first step is `pnpm biome check` (Biome 2.x, TanStack Start, Vitest).
The point of this file is to fix the gate, not to silence it.

## Read the gate before touching code

```sh
pnpm biome check --max-diagnostics=200 --reporter=summary
```

Prints a per-file violation count and a rule table with severities. That table is the whole
triage: `assist/source/organizeImports`, `lint/suspicious/noExplicitAny` etc. are `error`;
`lint/complexity/noExcessiveCognitiveComplexity` is usually `warn` because the repo config
downgrades it.

- `biome check` exits 0 on warnings alone. `biome.json` `linter.rules.*: "warn"` and the
  default `recommended` set decide this, not the diagnostic volume.
- 28 diagnostics with 1 error is a ONE-line fix. Count errors, not findings, before planning work.
- Only escalate to refactoring warnings if the user asks. Report them as separate, non-blocking scope.

## Apply fixes in the right order

```sh
pnpm biome check --write <files…>     # safe fixes only
```

Biome labels unused-import and unused-parameter fixes **unsafe**, so `--write` prints
`Skipped N suggested fixes` and changes nothing for them. Either `--write --unsafe` on a scoped
file list you reviewed, or edit by hand. Never run `--write --unsafe` across the repo in one go.

Hand edits that the linter will accept:

- Unused import: drop just the unused binding from the name list — grep the file for each name
  first (`grep -n '\bfireEvent\b' file`) instead of trusting the squiggle's span, which covers
  only part of the statement.
- Unused prop: remove it from the destructure, from the inline prop type, **and** from every JSX
  call site (`grep -n '<ComponentName' -A 20`). Leaving it in the type compiles but the prop is
  now dead weight at every call site.
- Unused function parameter: delete it from the signature and from every call site
  (`grep -rn '<fnName>(' src/`). Expect the language server to answer late with
  `Expected 6 arguments, but got 8` — that is confirmation, not a new problem.

## Typecheck after lint

```sh
pnpm --filter web typecheck      # tsc --noEmit
```

Errors like `Argument of type '"/prompts/$recipeId"' is not assignable to parameter of type
'keyof FileRoutesByPath'` mean the committed `routeTree.gen.ts` is stale: a route was added and
the generated tree was never regenerated. Do not edit the tree; regenerate it with the build
(`pnpm build:web`, whose vite plugin rewrites `src/routeTree.gen.ts`), then re-run typecheck.

Proof the regenerated tracked file is canonical rather than merely green: build the same commit in
the already-warm main checkout and compare — `sha256sum` both copies must match. Commit the
regenerated file; it is tracked precisely so CI does not need a plugin run before `tsc`.

## Worktree setup for this class of job

```sh
git worktree add .worktrees/<slug> -b <branch> main
cd .worktrees/<slug> && pnpm install --frozen-lockfile   # warm store: seconds, not minutes
```

`pnpm biome check` runs fine in the worktree with no extra config (it reads `biome.json` from the
worktree root). `routeTree.gen.ts` arrives at its committed state — which is exactly how the
clean-checkout failure shows itself.

## Verify like CI, in CI's order

```sh
pnpm biome check
echo "BIOME=$?"
pnpm --filter web typecheck; echo "TSC=$?"
pnpm --filter web test --maxWorkers=2   # CI's worker count, not `-n auto`
pnpm build:web
```

Capture each exit code separately: piping to `tail` and reading `$?` gives you the pipe's status
unless you use `${PIPESTATUS[0]}`, and a build step that fails after a green build log is easy to
miss in a 200-line tail.

## Test failures found under a green lint gate

Baseline before debugging: run just the failing test files in a second worktree at the same commit.
Identical failures mean they predate your diff and belong to a different owner/commit — say so with
the count and the commit that changed the behavior, instead of folding them into the lint fix.

Three causes cover almost every stale suite here; identify which one before editing anything:

- **Once-queue bleed.** `vi.clearAllMocks()` / `mockClear()` resets calls and results but NOT the
  `mockReturnValueOnce` queue, so a stub an earlier test never consumed answers the next test's
  first query. Symptom: a test passes alone but fails in file order, typically with a value that
  belongs to a previous test's fixture (`expected [] to be null`). Fix in `beforeEach`:
  `mockDb.from.mockReset()`. Rule this out before investigating the fake's shape.
- **The fake never learned the new call.** A hand-rolled `chain()` fake (Supabase builders and
  friends) breaks when the production path adds a builder method (`upsert`) or an argument
  (`isGuest`): one fewer stub than calls, then shape errors downstream (`promise resolved
  'undefined' instead of rejecting`). Fix the fake and the expectations, not the gate.
- **The gate moved and its tests did not.** Handlers refactored to take an identity argument with a
  default (`caller: CallerIdentity = {kind: 'user', …}`) still compile when called with the old
  arity, silently skip the auth they used to perform, and fail far from the cause — `Cannot read
  properties of undefined (reading 'ok')` is an unmocked `fetch` reached because nothing rejected.
  Delete tests for a gate now covered by the module that owns it (`resolveCallerIdentity` and its
  suite), and re-anchor the survivors on the new contract (guest id scoping, guest model alias)
  instead of dropping the coverage.

## Source edits belong in the patch tool

Do not rewrite TS/TSX with inline `python3 - <<'EOF'` string replacement: the assert that guards the
substitution fires on whitespace/indent drift and leaves the file half-edited with the language
server reporting arity errors. Targeted patches, one edit per call, keep every step reviewable.
