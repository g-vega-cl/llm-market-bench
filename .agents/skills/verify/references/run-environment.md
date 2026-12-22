# Verification run environment notes

Operational notes for `verify.sh` and worktree test runs.

- **Freeze the tree while a full run is in flight.** `verify.sh --web` builds and then tests, so a source edit made during that window is in neither half and the green result describes code that is no longer on disk. Batch the edits, start the run, read it out — restarting the suite after every tweak turns one four-minute gate into five.
- **A bare-import failure inside `packages/*` in a fresh worktree is missing dependencies, not a regression.** A worktree has no `node_modules`, so a package's own test fails to resolve a dependency only that package declares (e.g. `clsx` from `ui-design-system/src/lib/cn.test.ts`) and the shard reads red. Symlink the main checkout's `apps/web/node_modules` and every `packages/*/node_modules` (or `pnpm install --frozen-lockfile`) and re-run before treating it as a code failure.


## verify.sh stops at the first failing stage

`verify.sh` runs under `set -e`: a single failing pytest module stops before the later stages (free_llm_proxy pytest, web build/tests, render-audit). If the failure is unrelated to the diff, prove it pre-exists on main, run the remaining stages directly, and report it as out-of-scope in `Checks:`.

## Web test file ceiling

Web test files count toward the LOC ceiling (`agentic-fitness.test.ts` scans `apps/web/src/**/*.test.ts(x)`). Put a new `describe` block in a sibling `<name>.<topic>.test.ts` with its own mock harness instead of growing a long file.

## Main-test seams & clock-gated helpers

Before changing a helper's signature, grep the test tree for monkeypatched stand-ins (e.g., `monkeypatch.setattr(tw, "_total_positions", lambda _n: 0)` raises `TypeError` on a new two-arg call) and update them with the caller. Adding I/O inside a clock-gated branch also turns every unpinned `main()` test live after that hour: pin `datetime.now` and monkeypatch the new helper in existing tests so the suite stays deterministic at all hours.

## Swarm review worktree root & `UNVERIFIED 0/N` retries

Run `scripts/swarm_orchestrator.py review` from the **worktree root**: it diffs its own checkout (`git diff HEAD`), so running from main reviews the wrong tree. An `UNVERIFIED 0/N` row with tokens spent means worker replies were empty, unparseable, or timed out — check the last row of `$XDG_DATA_HOME/llm-market-bench/swarm-audit/runs.jsonl` and re-run with `--workers 1 --timeout 260` instead of repeating the same 3-worker command.
