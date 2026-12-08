---
name: ship
description: Land a verified worktree branch via merge or PR, deploy affected MiniPC edge services with live PostgREST parity probes, and prune the worktree. Invoke explicitly with /ship.
disable-model-invocation: true
---

# Ship (Verified Release & Edge Deploy Gate)

This skill is manual-only (`disable-model-invocation: true`). Run it only when the user explicitly invokes `/ship` to land a verified worktree branch.

## 1. Pre-ship verification gate

1. Confirm `./.agents/skills/verify/scripts/verify.sh` (or targeted engine/web suites plus strict `wiki_lint.py`) is green and the Tier 7 cold-context reviewer has finished with **0 open `BLOCKING` findings** (`WARN` with only `NON-BLOCKING` or `OUT-OF-SCOPE` items is shippable). Never commit or push while a cold reviewer is still running.

   **A worktree is not a runnable environment.** It has no `apps/engine/.env`, no `apps/engine/.venv`, and no `node_modules` (all gitignored), so `verify.sh` dies at its first real dependency — typically `pnpm biome check` → `biome: command not found`, a failure its own `| tail` hides unless you check `PIPESTATUS`. Run what the worktree can support: `wiki_lint.py` and pytest with the **main checkout's** interpreter, `ruff check --config apps/engine/ruff.toml <files>`, and the branch's acceptance script through `scripts/run_spec_in_worktree.py` (below). Then state in the ship report exactly which gates did not run and why; never present that as a green suite.

   **Never `ln -s` or copy the engine env file into the worktree.** The secret-protection gate refuses writes into `.env` paths, and a second copy of credentials is what the gate exists to prevent. Inject the values into the child process instead — `scripts/run_spec_in_worktree.py` does it, prints nothing, and returns the child's exit code.
2. **Quarantine `OUT-OF-SCOPE` items**: If the Finish Gate reported sanity-checked `OUT-OF-SCOPE` items (max 3), append each as one `[UNVERIFIED]` bullet to `wiki/entities/triage-inbox.md` (`- [ ] [UNVERIFIED] path:line — <1-sentence claim> (noticed <YYYY-MM-DD> during <branch>; not yet reproduced)`). Keep `ROADMAP.md` product-focused; do not dump unverified reviewer remarks there.
3. **Compound**: When this branch uncovered an agent blind spot, update the relevant skill or hook and lock in a regression test (or Layer 4 check in `apps/engine/agent_trace_eval.py`) instead of bloating `AGENTS.md`. Fold durable architectural lessons, invariants, or negative-knowledge findings from `specs/<slug>/PROGRESS.md` into `wiki/` (and run `wiki_lint.py`) before landing.
4. Remove ephemeral `specs/<slug>/PROGRESS.md` and `.scratch/qa/` artifacts after compounding, then run `git status --short` inside the worktree and confirm zero uncommitted edits or stray scratch files (`specs/<slug>/SPEC.md` stays committed with the branch).
5. Inspect `git log main..HEAD --oneline` and `git diff --stat main...HEAD` to confirm commit messages pass `apps/engine/commit_msg_lint.py` and touch only intended files.

## 2. Land onto `main` or open a PR

- **Standard solo fast-forward (default unless user asked for a PR)**:
  ```bash
  git fetch origin main
  git rebase origin/main
  # From main checkout (preserving any unrelated local edits via stash if needed, or pushing HEAD:main):
  git push origin HEAD:main
  ```
  Note: Pushing to `origin/main` triggers `docker/archive/watch_web_deploy.sh` when web/package paths changed.
- **Landing proof**: after `git pull --ff-only origin main` in the main checkout, re-run the branch's acceptance command **verbatim** there, where the real `.env` and `.venv` live, and quote its output and exit code. A command that only passed inside the worktree through the child-env shim proves "the shim works", not "the code is fixed" — this second run is what separates the two.
- **The main checkout can be dirty from writers that are not you**: background curators and parallel sessions edit `.agents/skills/`, `wiki/`, and scratch files there. Check `git status --short` before and after the fast-forward, and never stage or commit an edit you did not author — surface the paths and ask. The zero-uncommitted-edits rule in step 1.4 binds the worktree being landed, not unrelated drift in main.
- **Landing edits you did not author**: read every file end to end before committing — curator drafts can be wrong exactly where it matters (a helper whose argv order contradicted its own usage line, a doc path the reference lint rejects). Copy the files into a fresh worktree, fix what is broken there, run the agentic suite and `./.husky/pre-commit` by hand, then commit and push as usual; afterwards discard the main checkout's copies (`git checkout -- <paths>` plus any untracked directories) and `git pull --ff-only`. Preserve the author's intent and structure — the job is to make the text true, not to rewrite it.
- **Pull request path (when requested or for Red-Line review)**:
  ```bash
  git push -u origin "$(git branch --show-current)"
  gh pr create --fill
  ```

## 3. MiniPC edge & PostgREST replica parity (`PGRST205` guard)

Check `git diff --name-only origin/main~1 origin/main` (or the branch diff) for `db/migrations/`, `apps/free_llm_proxy/`, `apps/engine/trading/`, `apps/engine/recipes/`, or `docker/archive/`. If none appear (a `specs/`, wiki, or docs-only landing), say so explicitly and skip the deploy — do not deploy "to be thorough". Otherwise:

0. Fast-forward the **main checkout** first — the deploy rsyncs `REPO_ROOT`, not your worktree, so pushing from a worktree alone rebuilds the edge with the old code:
   ```bash
   git -C "$(git worktree list --porcelain | awk 'NR==1{print $2}')" pull --ff-only origin main
   ```

1. Verify non-interactive Tailscale SSH first:
   ```bash
   ssh -o BatchMode=yes cv-minipc@minipc true
   ```
   If Tailscale check-mode requests browser authentication, pause and ask the user to run `ssh cv-minipc@minipc` once interactively.
2. Deploy and restart `archive-postgrest` / edge containers:
   ```bash
   ./docker/archive/deploy_secondary.sh cv-minipc@minipc
   ```
3. If `db/migrations/*.sql` changed, probe `https://benchify-archive-db.clvg.uk/rest/v1/<table_name>?limit=1` and confirm HTTP `200 OK` with zero `PGRST205` schema-cache errors.

## 4. Worktree cleanup

Once commits are safely on `origin/main` (or PR is merged), remove the finished worktree and prune metadata:

```bash
git worktree remove .worktrees/<slug>
git worktree prune
git branch -d feat/<slug>
```
