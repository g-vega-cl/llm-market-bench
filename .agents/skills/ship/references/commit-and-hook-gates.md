# Commit and hook gates

The mechanics that decide whether a green suite turns into a commit. Read this when a
commit fails late, when a moved symbol disappears, or when a doc-only edit must land
from the main checkout.

## Stage explicit paths

`AGENTS.md` refuses blanket staging (`git add -A`, `git add .`, `git add -u`,
`git commit -a`). Build the list from `git status --short` and pass the files to
`git add` one by one.

## Commit from the keyless worktree

The pre-commit hook runs the engine suite in the checkout you commit from. The main
checkout's `apps/engine/.env` holds real Alpaca keys, so tests that assume a keyless
environment fail there — the broker builds an env secondary (`TradingClient` called
twice) and the "client missing" cases stop being missing. The same tree passes in the
worktree. A doc-only edit that has to land from main is cheaper in a throwaway
worktree than against the hook.

## Compatibility re-exports

A function moved to a smaller module and imported back for callers works until
`ruff check --fix` decides the import is unused and deletes it; the next suite run dies
with `AttributeError: module ... has no attribute <fn>`. Run `ruff check --fix`
**before** the final suite, and annotate every compatibility re-export with
`# noqa: F401 - re-exported API`.

## Web typecheck

There is no `typecheck` script at the repo root. Run `pnpm run typecheck` from
`apps/web`; the root `build:web` already runs `tsc --noEmit` after Vite, so a green
build implies a green typecheck.

## Wiki pipeline metadata

`tests/test_compile_how_it_works.py` parses `wiki/entities/pipeline.md` and requires,
for each `## Phase N:` heading: `* **Icon**: …`, `* **Badge**: …`,
`* **Tags**: [a, b]` immediately after it, then a one-line description paragraph before
the bullets. A phase written as plain prose (no metadata, bullets straight after the
heading) fails the hook for every session. Add the three metadata lines and a
description; do not bypass the hook, and say in the ship report that the doc fix rode
along.

## Proving a container restart

`docker ps` showing `Up <n> seconds` proves the process started, not that the daemon
reached its loops. Grep the container log for the loop's own start line (and, for the
trader, query `/api/tape/health` for the loop key). A container that dies during startup
(for example because the venue host is unreachable) reports `Up` between restarts and
has no loop lines at all — say that instead of quoting the uptime as success.

## Proving a rebuilt image carries the new pins

When the diff touches `requirements.lock`, a requirements manifest, or a service
`Dockerfile`, a successful `deploy_secondary.sh` only proves rsync + recreate. Read the
installed distributions from inside the recreated container
(`ssh cv-minipc@minipc 'docker exec <container> python3 -m pip list | grep -E "^(openai|httpx|instructor|google-genai) "'`)
and check `docker inspect --format '{{.Created}} {{.State.StartedAt}}' <container>` for a
fresh build time. The versions must match the landed lock; a mismatch means the image
is still serving the old pins (cached build, or the deploy ran before main moved).

## Baseline failures on `main`

- **A red test that also fails on untouched `main` is a baseline failure, not a branch regression.** Reproduce the same single test on the main checkout at the base commit (or a clean worktree), quote both results, leave it out of the feature diff, and confirm it is already recorded in `wiki/entities/triage-inbox.md` (check before appending — the same drift noticed twice is one bullet). Report the pass count and the pre-existing failure separately; do not silently fix unrelated code in the feature branch.
- **When the baseline failure blocks the commit hook, fix it in its own prerequisite commit.** `.husky/pre-commit` runs the full engine suite whenever staged paths include `apps/engine/execution/*` or `core/*`, so a recorded baseline failure makes every commit there impossible and `--no-verify` is refused by the tool gate. When the fix is small and clear, land it first as an atomic `fix(...)` commit on the branch, delete its `[UNVERIFIED]` triage-inbox line once the branch lands, re-run the full suite, and name the prerequisite commit in the ship report. Never leave a branch stuck on a known pre-existing failure or hide the spare commit.

## Red-Line protected paths

If the branch touches a Red-Line path — `apps/engine/gate_policies.py` itself, any `db/migrations/*.sql` (`REDLINE_MIGRATION_RE` covers every migration), or `.github/workflows/*` — `verify.sh` and `.husky/pre-commit` abort with `ERROR [RED-LINE PROTECTED PATH]`. Re-run both with `ALLOW_REDLINE_EDIT=1` (the env var must be set on the gate command *and* on `git commit`) only after explicit user sign-off in this conversation, and state in the ship report which protected path was touched and why the flag was set.

## Edge env parity after `deploy_secondary.sh`

`deploy_secondary.sh` excludes `.env` from the rsyncs and then copies `apps/engine/.env` and `apps/free_llm_proxy/.env` wholesale in step [3] — so a key added for a service that runs only on this workstation (a local sidecar's bearer token, say) arrives on the edge and makes that provider look active where it can never answer. Strip such keys inside the script immediately after the sync, and prove it after the deploy:

```bash
ssh cv-minipc@minipc 'docker exec free-llm-proxy-secondary printenv <KEY> | wc -c'   # expect 0
```

Read a secret from the container environment (`docker exec <container> printenv <KEY>`) instead of grepping `.env`: the secret-protection gate blocks dumping env files, and the container view is what the service actually uses. The same gate blocks any command whose text names `.env`, even `grep -c` — to strip or edit a key, run a short Python snippet that rewrites the file by prefix and prints only the number of lines removed.
