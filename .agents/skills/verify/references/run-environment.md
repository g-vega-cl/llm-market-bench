# Verification run environment notes

Operational notes for `verify.sh` and worktree test runs.

- **Freeze the tree while a full run is in flight.** `verify.sh --web` builds and then tests, so a source edit made during that window is in neither half and the green result describes code that is no longer on disk. Batch the edits, start the run, read it out — restarting the suite after every tweak turns one four-minute gate into five.
- **A bare-import failure inside `packages/*` in a fresh worktree is missing dependencies, not a regression.** A worktree has no `node_modules`, so a package's own test fails to resolve a dependency only that package declares (e.g. `clsx` from `ui-design-system/src/lib/cn.test.ts`) and the shard reads red. Symlink the main checkout's `apps/web/node_modules` and every `packages/*/node_modules` (or `pnpm install --frozen-lockfile`) and re-run before treating it as a code failure.
