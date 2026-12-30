# Ship Playbook & Edge-Case Reference

Detailed edge cases moved out of `ship/SKILL.md` so the skill prompt stays compact.

## Worktree & Dirty-Checkout Rules

- Verified uncommitted changes in a task worktree with an approved plan are normal: stage explicit task paths, run commit hooks, and commit cleanly before pushing.
- Never commit blindly on a dirty checkout with no spec/verification or edits from another active session. Report paths and ask.
- Directories under `.worktrees/` lacking `.git` and absent from `git worktree list` are stale debris, not ship targets.
- A fresh worktree has no `node_modules` or `.env`: run `pnpm install --frozen-lockfile` for web checks, and never copy/symlink `.env` (use `scripts/run_spec_in_worktree.py`).

## Verification & Hook Edge Cases

- Docs/wiki-only diffs: gate is `wiki_lint.py` plus commit hooks; name skipped engine/web/MiniPC checks explicitly.
- `verify.sh --fast` skips pytest; use `--engine` for engine/proxy changes.
- Stage task paths (including new files) before running `verify.sh` so red-line scan and diff footprint see them.
- Red-Line edits (`gate_policies.py`, `db/migrations/*.sql`, `.github/workflows/*`, hooks) require explicit user sign-off and `ALLOW_REDLINE_EDIT=1` on both `verify.sh` and `git commit`; disclose it in the report.
- If a turn was opened by a background subagent's result, commit and report `READY_TO_SHIP`; push only in a user-present turn.
- If `main` moved, fetch and rebase onto `origin/main` before pushing, then fast-forward the clean main checkout (`git pull --ff-only origin main`).

## MiniPC Edge & Migration Checklist

1. Verify non-interactive SSH: `ssh -o BatchMode=yes cv-minipc@minipc true`.
2. For SQL migrations, apply DDL to primary Postgres (`market-bench-archive-db`) with `ON_ERROR_STOP=1` (`docker exec -i market-bench-archive-db psql -U postgres -d market_bench_archive -v ON_ERROR_STOP=1 -f - < db/migrations/<file>.sql`). Skip `deploy_secondary.sh` for DML-only migrations if no MiniPC code changed.
3. Never run `deploy_secondary.sh` from a dirty main checkout if `scripts/ship_preflight.py` reports dirty rsync collisions (`apps/engine`, `apps/free_llm_proxy`, `docker/archive`, `packages/config`): use narrow delivery from `references/web-deploy-recovery.md`.
4. After `deploy_secondary.sh cv-minipc@minipc`, verify `200 OK` (zero `PGRST205`) on `https://benchify-archive-db.clvg.uk/rest/v1/<table_name>?limit=1` and check container startup logs (`references/commit-and-hook-gates.md`).
