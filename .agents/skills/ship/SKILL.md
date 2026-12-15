---
name: ship
description: Land a verified worktree branch via merge or PR, deploy affected MiniPC edge services with live PostgREST parity probes, and prune the worktree. Invoke explicitly with /ship.
disable-model-invocation: true
---

# Ship (Verified Release & Edge Deploy Gate)

This skill is manual-only (`disable-model-invocation: true`). Run it only when the user explicitly invokes `/ship` to land a verified worktree branch.

## 0. Precondition: inspect the worktree before landing

Read and quote four facts before touching the gate:

```bash
git -C .worktrees/<slug> log --oneline main..HEAD
git -C .worktrees/<slug> rev-list --left-right --count origin/main...HEAD
git -C .worktrees/<slug> status --short
ls specs/<slug>/ 2>/dev/null; git worktree list
```

- Verified uncommitted changes in a task worktree with an approved spec or chat plan are normal (`AGENTS.md` forbids committing before `/ship`): stage only task-owned paths, run the commit-time gates, and commit cleanly before pushing.
- If a worktree has dirty edits with no spec, no verification run, and no reviewer verdict (or belongs to another active session), do not commit blindly. Report the paths and ask which changes to land.
- A directory under `.worktrees/` with no `.git` file that is absent from `git worktree list` is stale leftover debris, not a ship target.

## 1. Pre-ship verification gate

1. Confirm `./.agents/skills/verify/scripts/verify.sh` (or targeted `--engine`/`--web` suites plus strict `wiki_lint.py`) is green on the final diff and the Tier 7 cold-context reviewer (1 default, max 2 for high-stakes diffs per `.agents/skills/verify/SKILL.md`) has finished with **0 open `BLOCKING` findings** (`WARN` with only `NON-BLOCKING` or `OUT-OF-SCOPE` items is shippable). Never commit or push while a cold reviewer is still running.
   - **Docs/wiki-only diff**: when every changed path is under `wiki/` (or is a `.md` outside `apps/`), the gate is strict `wiki_lint.py` plus the commit hooks — engine/web suites measure nothing here, and step 3's MiniPC deploy is skipped. Name the skipped gates in the report instead of leaving them unexplained.
   - `verify.sh --fast` runs wiki_lint, ruff and biome only — it skips pytest completely. Use `--engine` for the engine plus `apps/free_llm_proxy` suites; a proxy-only change signed off with `--fast` is unverified.
   - Format before gating: run the engine venv's `ruff format` over every Python file the diff touches. `verify.sh` runs `ruff format --check` as well as `ruff check`, so line-length churn left by a patch fails the gate *after* the tests pass, and the failure names files rather than the rule.
   - Ask the cold reviewer to leave its reproduction probes (e.g. under `.scratch/`) and re-run them after the fixes; they are the acceptance evidence for each `BLOCKING` finding, and a hand-rolled probe catches what the repo suite does not assert.
   - Hand cold reviewers the live working tree or fresh `git diff` (including untracked files), never a stale exported patch file. When task files are staged, `git diff HEAD > .scratch/review.diff` covers added files in one command; a failed Round 1 is fixed (BLOCKING only) and Round 2 continues the same reviewer subagent(s) on the updated diff path (see verify skill).
   - A fresh task worktree has no `node_modules`: run `pnpm install --frozen-lockfile` inside it before `vitest`, `tsc`, or `biome`; editor "Cannot find module" diagnostics in a new worktree are just that missing install.
   - When a cold reviewer returns PASS with only NON-BLOCKING findings and you fix them, the reviewed diff is now stale: amend the single feature commit, then re-run `verify.sh` and quote that final run — never the pre-fix green.
   - If the branch touches a Red-Line path — `apps/engine/gate_policies.py` itself, any `db/migrations/*.sql` (`REDLINE_MIGRATION_RE` covers every migration), or `.github/workflows/*` — `verify.sh` and `.husky/pre-commit` abort with `ERROR [RED-LINE PROTECTED PATH]`. Re-run both with `ALLOW_REDLINE_EDIT=1` (the env var must be set on the gate command *and* on `git commit`) only after explicit user sign-off in this conversation, and state in the ship report which protected path was touched and why the flag was set.
   - **A red test that also fails on untouched `main` is a baseline failure, not a branch regression.** Reproduce the same single test on the main checkout at the base commit (or a clean worktree), quote both results, leave it out of the feature diff, and confirm it is already recorded in `wiki/entities/triage-inbox.md` (check before appending — the same drift noticed twice is one bullet). Report the pass count and the pre-existing failure separately; do not silently fix unrelated code in the feature branch.
   - **When the baseline failure blocks the commit hook, fix it in its own prerequisite commit.** `.husky/pre-commit` runs the full engine suite whenever staged paths include `apps/engine/execution/*` or `core/*`, so a recorded baseline failure makes every commit there impossible and `--no-verify` is refused by the tool gate. When the fix is small and clear, land it first as an atomic `fix(...)` commit on the branch, delete its `[UNVERIFIED]` triage-inbox line once the branch lands, re-run the full suite, and name the prerequisite commit in the ship report. Never leave a branch stuck on a known pre-existing failure or hide the spare commit.
   - Never symlink or copy `.env` into a worktree (blocked by the secret-protection gate). Use `scripts/run_spec_in_worktree.py` when an acceptance script needs main-checkout credentials in-process.
   - Before cutting a final diff or landing, check `git fetch origin main && git log --oneline main..origin/main`. If `main` moved, rebase onto `origin/main` and re-verify before pushing.
2. **Quarantine `OUT-OF-SCOPE` items**: If the Finish Gate reported sanity-checked `OUT-OF-SCOPE` items (max 3), append each as one `[UNVERIFIED]` bullet to `wiki/entities/triage-inbox.md` (`- [ ] [UNVERIFIED] path:line - <1-sentence claim> (noticed <YYYY-MM-DD> during <branch>; not yet reproduced)`). Keep `ROADMAP.md` product-focused.
3. **Compound**: When this branch uncovered an agent blind spot, update the relevant skill or hook and lock in a regression test (or Layer 4 check in `apps/engine/agent_trace_eval.py`) instead of bloating `AGENTS.md` (which has a hard 5,000-byte cap in `tests/test_agentic_context_layout.py`). Fold durable architectural lessons, invariants, or negative-knowledge findings from `specs/<slug>/PROGRESS.md` into `wiki/`, update any broken code references caused by deletions (`grep -rln '<deleted/path>' wiki/`), and run `apps/engine/wiki_lint.py`. A deletion note must not backtick the removed path: `wiki_lint.py` reports `[broken-code-ref] <path> does not exist on disk`, so name the deleted module in plain prose and keep backticks only for paths that still exist. Keep every `SKILL.md` under 16,000 bytes; move detailed checklists into `references/*.md`.
4. Remove ephemeral `specs/<slug>/PROGRESS.md` and `.scratch/qa/` artifacts after compounding, stage only task files (`specs/<slug>/SPEC.md` stays committed with the branch), and create atomic Conventional Commits (`feat`/`fix`/`perf`/`refactor` require a body `>= 15` chars per `apps/engine/commit_msg_lint.py`). Write commit messages to a branch-scoped temp file (`mktemp /tmp/ship-msg-XXXXXX.txt`) rather than a shared fixed path, then verify `git status --short` is clean and `git log --oneline -1` shows your subject. When `git rm` staged deletions and a doc edit made afterwards stayed unstaged, `git diff --stat` looks right but a plain `git commit` lands only the deletions — check the staged/unstaged column and stage the doc file first.
5. Inspect `git log main..HEAD --oneline` and `git diff --stat main...HEAD` to confirm only intended files changed. See `references/commit-and-hook-gates.md` for commit-time hook nuances.

## 2. Land onto `main` or open a PR

- **Standard solo fast-forward (default unless user asked for a PR)**:
  ```bash
  git fetch origin main
  git rebase origin/main
  git push origin HEAD:main
  ```
  - Pushing web/package changes queues `docker/archive/watch_web_deploy.sh` via the user timer (about a minute between polls; the docker build and recreate takes several minutes). The status file `~/.config/benchify/last-web-deploy` is written as `<sha> failed` at the START of each attempt and flips to `<sha> ok` only after the container reports the matching `APP_COMMIT` — a `failed` line while the journal is still building is not a failed deploy. Verify the rollout with `docker inspect market-bench-web-app` (`APP_COMMIT` equal to the pushed SHA, healthy), wait for the `ok` line, then fetch the live page and grep its HTML for the new copy; a matching chunk or `APP_COMMIT` alone does not prove the feature rendered. Prove counts from the SSR HTML, not just a copy substring: fetch with `requests` and a browser User-Agent (Cloudflare answers urllib's default 403), count the table rows inside the section's `id`, count the category labels in that slice, and assert removed rows/names are absent.
  - Fast-forward the main checkout (`git -C "$(git worktree list --porcelain | awk 'NR==1{print $2}')" pull --ff-only origin main`) when it is clean. Never reset, rebase, or stage unrelated edits or commits made by another session in the main checkout; report any divergence plainly.
  - **Buildx cache corruption recovery**: if the deploy build fails on `COPY --from=builder` with `failed to calculate checksum of ref … not found` after the builder stage succeeded, the Docker buildx cache is corrupt and watcher retries reuse it. Run one no-cache build from the deploy checkout (compose `up` rejects `--no-cache`; split `build --no-cache` + `up`), verify both hosts, and correct `last-web-deploy`. Recipe: `references/web-deploy-recovery.md`. Do not wait on `docker builder prune -af` as an in-session fix — it can block for many minutes.
- **Pull request path (when requested or for Red-Line review)**:
  ```bash
  git push -u origin "$(git branch --show-current)"
  gh pr create --fill
  ```

## 3. MiniPC edge & PostgREST replica parity (`PGRST205` guard)

Check `git diff --name-only origin/main~1 origin/main` (or the branch diff) for `db/migrations/`, `apps/free_llm_proxy/`, `apps/engine/trading/`, `apps/engine/execution/`, or `docker/archive/`. If none run on the MiniPC, skip the deploy and say so.

Otherwise:
1. Check where the changed code runs (`pipeline/` runs in GitHub Actions from `origin/main`; `core/llm/` runs there too but is also imported inside `market-bench-live-spy-trader` for sentiment, so a client change reaches the edge only at the next `deploy_secondary.sh` — name that lag when the fix is meant to affect live turns. MiniPC containers `market-bench-live-spy-trader`, `free-llm-proxy-secondary`, `market-bench-trade-broadcast`, and `archive-postgrest` run from rsynced `REPO_ROOT`). Avoid unnecessary restarts of `live-spy-trader` during the 14:30-21:00 UTC trading window when only config or already-applied DDL changed.
2. Fast-forward the main checkout first so `deploy_secondary.sh` rsyncs the landed commit, then inspect `git status --short` before running it: the script copies `apps/engine`, `apps/free_llm_proxy`, `docker/archive`, and `packages/config` **from the working tree**, so ANY uncommitted file under those paths rides to the MiniPC even when it does not overlap the incoming commit. Dirty files under `.agents/`, `wiki/`, `specs/`, or `scripts/` are not rsynced. Do not stash/reset another session's edits and do not run the deployer from a dirty tree: attribute the dirty edit (see `shared-worktree-concurrency`), put hold / include / skip to the user, and if told to drop it save `git diff -- <path>` to `.scratch/` then `git restore <path>`. A worktree cannot replace the main checkout for this deploy — the script aborts when the gitignored `.env` exists remotely but not in its repo root. For schema-only parity, restart the replica's PostgREST directly (`ssh cv-minipc@minipc 'cd ~/llm-market-bench/docker/archive && docker compose -f docker-compose.secondary.yml restart archive-postgrest'`) and probe the new table/column/RPC through the replica; report the edge repo lag plainly.
3. Verify non-interactive Tailscale SSH:
   ```bash
   ssh -o BatchMode=yes cv-minipc@minipc true
   ```
   If Tailscale check-mode requests browser auth, pause and ask the user to run `ssh cv-minipc@minipc` interactively.
4. If `db/migrations/*.sql` changed, apply DDL to the primary Postgres container (`market-bench-archive-db`) explicitly with `ON_ERROR_STOP=1` (backup existing function definitions first if modifying RPCs):
   ```bash
   docker exec -i market-bench-archive-db psql -U postgres -d market_bench_archive \
     -v ON_ERROR_STOP=1 -f - < db/migrations/<file>.sql
   ```
   A **DML-only** migration (plain `DELETE`/`UPDATE`) changes no schema and no PostgREST shape: when no changed module runs on the MiniPC, skip `deploy_secondary.sh` and state that in the report. Prove replica parity directly with `HEAD https://benchify-archive-db.clvg.uk/rest/v1/<table>?select=<id>&limit=1` plus `Prefer: count=exact`; read the total from `Content-Range: 0-0/<total>` and compare it with the primary (HTTP 206 is the normal partial-response status for `limit=1`).
5. Deploy affected MiniPC services and reload `archive-postgrest`:
   ```bash
   ./docker/archive/deploy_secondary.sh cv-minipc@minipc
   ```
   **Dirty shared checkout?** See `references/web-deploy-recovery.md` (narrow delivery).
6. **Check env parity after the sync.** `deploy_secondary.sh` excludes `.env` from the rsyncs and then copies `apps/engine/.env` and `apps/free_llm_proxy/.env` wholesale in step [3] — so a key added for a service that runs only on this workstation (a local sidecar's bearer token, say) arrives on the edge and makes that provider look active where it can never answer. Strip such keys inside the script immediately after the sync, and prove it after the deploy:
   ```bash
   ssh cv-minipc@minipc 'docker exec free-llm-proxy-secondary printenv <KEY> | wc -c'   # expect 0
   ```
   Read a secret from the container environment (`docker exec <container> printenv <KEY>`) instead of grepping `.env`: the secret-protection gate blocks dumping env files, and the container view is what the service actually uses. The same gate blocks any command whose text names `.env`, even `grep -c` — to strip or edit a key, run a short Python snippet that rewrites the file by prefix and prints only the number of lines removed.
7. Probe `https://benchify-archive-db.clvg.uk/rest/v1/<table_name>?limit=1` (or OpenAPI `/rest/v1/` for RPCs) and confirm HTTP `200 OK` with zero `PGRST205` schema-cache errors. Confirm updated container timestamps and startup logs rather than assuming restart equals healthy loop execution.

## 4. Report shape

Verdict first, plain text, no narration of routine tool calls. State what landed (commit SHAs), what was applied (migration, deploy), what remains unproven and why, and the single next action.

End with exactly two lines: `State: <LABEL>` and `Next: <one concrete action>`.
- `VERIFYING`: only while a check is actively running.
- `BLOCKED`: waiting on user input, SSH auth, or an external dependency.
- `READY_TO_SHIP`: gates are green and only explicit `/ship` approval remains (allowed with uncommitted verified worktree edits).
- `SHIPPED`: landed and verified, with any unproven deploy step named explicitly.

## 5. Worktree cleanup

Once commits are safely on `origin/main` (or the PR is merged), remove the finished worktree and prune metadata:

```bash
git worktree remove --force .worktrees/<slug>
git worktree prune
git branch -d feat/<slug>
```

The untracked `.husky/_` symlink the worktree script creates makes plain `git worktree remove` refuse; `--force` is safe once the branch is pushed (verify with `git log --oneline -1 origin/main` first).
