---
name: ship
description: Land verified worktree, deploy MiniPC edge services, and prune. Invoke with /ship.
disable-model-invocation: true
---

# Ship (Verified Release & Edge Deploy Gate)

Manual-only (`disable-model-invocation: true`). Run only when the user invokes `/ship`.

## 1. Preflight (deterministic router)

Run `scripts/ship_preflight.py` first instead of manually parsing git/deploy rules:

```bash
git fetch origin main
./apps/engine/.venv/bin/python3 scripts/ship_preflight.py --cwd <worktree-or-repo>
```

The script reports branch divergence, staged vs. unstaged paths, Green/Red blast-radius lane, Red-Line paths, required `verify.sh` target, MiniPC deploy/PostgREST `PGRST205` flags, and any dirty rsync collisions.

## 2. Pre-ship gates, quarantine & compound

1. Confirm the recommended `verify.sh` target (plus strict `apps/engine/wiki_lint.py`) passed on the final staged diff, and any Red-lane cold reviewer finished with **0 open `BLOCKING` findings**. Never commit or push while a cold reviewer is running.
2. **Quarantine `OUT-OF-SCOPE`**: Append sanity-checked `OUT-OF-SCOPE` items (max 3) to `wiki/entities/triage-inbox.md` as `[UNVERIFIED]` bullets.
3. **Compound**: Fold durable lessons from `specs/<slug>/PROGRESS.md` into skills, regression tests, or `wiki/` (not `AGENTS.md`), fix broken code refs (`apps/engine/wiki_lint.py`), and delete ephemeral `PROGRESS.md` and `.scratch/qa/`.
4. Stage only task files (`git add -- <paths>`, keeping `specs/<slug>/SPEC.md` committed with the branch), write an atomic Conventional Commit message (`feat`/`fix`/`perf`/`refactor` require a body `>= 15` chars) to a temp file (`mktemp /tmp/ship-msg-XXXXXX.txt`), and commit (`ALLOW_REDLINE_EDIT=1` only with explicit user sign-off; disclose it).

## 3. Land & deploy

- **Solo fast-forward (default)**: `git rebase origin/main && git push origin HEAD:main`, then fast-forward the clean main checkout (`git pull --ff-only origin main`). If PR requested: `git push -u origin "$(git branch --show-current)" && gh pr create --fill`.
- **MiniPC & PostgREST (`PGRST205` guard)**: Only if `ship_preflight.py` flags `MiniPC: REQUIRED`, verify SSH (`ssh -o BatchMode=yes cv-minipc@minipc true`), apply SQL migrations to `market-bench-archive-db` with `ON_ERROR_STOP=1`, run `./docker/archive/deploy_secondary.sh cv-minipc@minipc`, and probe `200 OK` (zero `PGRST205`) on `https://benchify-archive-db.clvg.uk`. Otherwise skip deploy and state why.
- **Post-deploy canary (`apps/web/` or `MiniPC: REQUIRED`)**: Run `node scripts/canary-check.mjs --url https://benchify.dev --archive-url https://benchify-archive-db.clvg.uk` (or `--http-only` if headless Chromium is unavailable) after rollout completes to confirm live routes return `200`, zero browser console/runtime/`4xx`/`5xx` errors, and zero `PGRST205`.
- **Worktree cleanup**: Once pushed (`git log --oneline -1 origin/main`), prune with `git worktree remove --force .worktrees/<slug> && git worktree prune && git branch -d feat/<slug>`.

Edge-case runbooks: `references/ship-playbook.md`, `references/commit-and-hook-gates.md`, `references/web-rollout-details.md`, `references/web-deploy-recovery.md`.

## 4. Report shape

Verdict first: commit SHA, gates run (and skipped), deploy/probe result, and any unproven step. End with:
`State: <READY_TO_SHIP|BLOCKED|SHIPPED>`
`Next:  <one concrete action>`
