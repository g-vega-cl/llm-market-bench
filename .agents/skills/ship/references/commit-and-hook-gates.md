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
