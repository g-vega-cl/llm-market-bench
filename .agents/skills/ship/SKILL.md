---
name: ship
description: Land a verified worktree branch via merge or PR, deploy affected MiniPC edge services with live PostgREST parity probes, and prune the worktree. Invoke explicitly with /ship.
disable-model-invocation: true
---

# Ship (Verified Release & Edge Deploy Gate)

This skill is manual-only (`disable-model-invocation: true`). Run it only when the user explicitly invokes `/ship` to land a verified worktree branch.

## 1. Pre-ship verification gate

1. Confirm `./.agents/skills/verify/scripts/verify.sh` (or targeted engine/web suites plus strict `wiki_lint.py`) is green and the Tier 7 cold-context reviewer has finished with **0 open `BLOCKING` findings** (`WARN` with only `NON-BLOCKING` or `OUT-OF-SCOPE` items is shippable). Never commit or push while a cold reviewer is still running.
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
- **Pull request path (when requested or for Red-Line review)**:
  ```bash
  git push -u origin "$(git branch --show-current)"
  gh pr create --fill
  ```

## 3. MiniPC edge & PostgREST replica parity (`PGRST205` guard)

Check `git diff --name-only origin/main~1 origin/main` (or the branch diff) for `supabase/migrations/`, `apps/free_llm_proxy/`, `apps/engine/trading/`, `apps/engine/recipes/`, or `docker/archive/`:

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
3. If `supabase/migrations/*.sql` changed, probe `https://benchify-archive-db.clvg.uk/rest/v1/<table_name>?limit=1` and confirm HTTP `200 OK` with zero `PGRST205` schema-cache errors.

## 4. Worktree cleanup

Once commits are safely on `origin/main` (or PR is merged), remove the finished worktree and prune metadata:

```bash
git worktree remove .worktrees/<slug>
git worktree prune
git branch -d feat/<slug>
```
