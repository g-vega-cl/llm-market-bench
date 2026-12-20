# Switching CI onto a pinned requirements lock

Use after an unpinned CI install drifted an upstream major into scheduled jobs (openai 3.x switching to the `httpx2` transport is the canonical example) and the repo either has no lock or a committed `requirements.lock` that no workflow installs.

## 1. Audit the existing lock before trusting it

A committed lock that nothing installs rots. In a stale-lock case the manifest and the lock disagree in both directions:

- Parse package names from `requirements.txt` and `requirements.lock` (`re.sub(r"[-_.]+", "-", name).lower()` for canonical names) and print `manifest - lock` and `lock - manifest`.
- `manifest - lock` are the direct deps a switch would break; missing `pytest-xdist` / `pytest-cov` kills every CI job that runs `pytest -n auto --cov` before tests start.
- `lock - manifest` are orphan pins left by removed deps. Confirm none are imported anywhere (`grep -rnE '^\s*(import|from)\s+(pkg1|pkg2)'` outside `.venv`/`node_modules`) before dropping them.
- Compare the lock entries against the committed venv (`pip freeze`): identical pins mean the lock is a frozen snapshot of the tested env and only needs the closure refreshed, not a full upgrade.

## 2. Regenerate the lock from the known-good venv, not from the live index

Do NOT run `pip-compile`/`pip install --upgrade` unconstrained against PyPI to fix a stale lock: that floats every unpinned dep to today's latest, which is the exact upgrade that caused the incident. Derive pins from the installed distributions of the venv the suite passes in:

- Start from the direct requirement names in `requirements.txt`.
- BFS their `Requires-Dist` metadata (`importlib.metadata.distributions()`); skip extras (`extra == ...`) and evaluate markers with `packaging.markers.default_environment()` overridden to EACH target Python (CI's 3.12 and the production Dockerfile's 3.13); take the union so either interpreter gets a complete list. A dep needed only on the older target may not be installed in the newer venv — raise if the closure names a package absent from the venv rather than emitting an incomplete lock.
- Write `Name==version` lines sorted by canonical name (matches existing lock format); no header/comment churn.
- Diff the result: existing pins should be byte-identical, additions are the missing direct deps plus their transitives, deletions are the verified orphans.

## 3. Prove the lock installs before switching anything

- Create a clean venv with CI's actual interpreter (pyenv installs live under `~/.pyenv/versions/<ver>/bin/python3`), `pip install -q -r requirements.lock`, then run the full engine suite with that interpreter (`pytest -n 4 -q --no-cov`). Passing on the committed venv proves nothing about lock-only installs; passing on this venv proves the lock is self-sufficient.
- Run the repo scoped verify (`./.agents/skills/verify/scripts/verify.sh --engine`) afterwards on the worktree venv.

## 4. Switch every install site in one commit

- All `.github/workflows/*.yml` lines: `pip install -r requirements.txt` and `./venv/bin/pip install -r requirements.txt` → `requirements.lock`; root-relative variants (`pip install -r apps/engine/requirements.txt`) keep their prefix with `.lock`.
- `ci.yml` `cache-dependency-path: apps/engine/requirements.lock` so the pip cache invalidates on lock changes.
- `Dockerfile`s that copy+install the requirements file: COPY the lock, install from it, drop the now-unused `COPY requirements.txt`. `grep -rn requirements\.txt` across `Dockerfile*`, `.github/`, `README.md` should come back empty.
- README quickstart install line.
- Grep `tests/` for literal assertions on the old install line (e.g. `assert any("pip install -r requirements.txt" in ...)`) and update them in the same pass.

## 5. Lock drift-guard tests

Add a fast, text-based test module (do not YAML-parse 20 workflows in a `<100ms` test) that fails CI when drift returns:

- `requirements.lock` contains every direct requirement from `requirements.txt`, and the locked version satisfies the manifest specifier (`packaging.requirements.Requirement(...).specifier.contains(Version(...))`).
- Every line in `.github/workflows/*.yml` that contains both `pip install` and `requirements` mentions `requirements.lock` (assert at least one install line exists so a wrong glob cannot pass).
- The production Dockerfile's `pip install` lines reference `requirements.lock` and the file no longer mentions `requirements.txt`.

## 6. Prove the switch ran in the lanes that broke

- A clean-venv suite proves the lock is installable, not that the workflow resolves it. Dispatch the failing workflow on `main` (`gh workflow run <file>.yml --ref main`, pass inputs explicitly with booleans as lowercase strings, keep off-hours market-closed defaults so a trading task stays on its sentinel path), check the new run's `headSha` equals the landed commit via `gh run list --workflow=<file>.yml --limit 3 --json databaseId,status,conclusion,headSha`, block on `gh run watch <run_id> --exit-status --interval 15`, then grep the job log for the line preceding the old crash and confirm no traceback.
- When a `Dockerfile` changed and `deploy_secondary.sh` rebuilt the MiniPC image, prove the pins inside the running container rather than trusting the deploy exit code: `ssh cv-minipc@minipc 'docker exec <container> python3 -m pip list | grep -E "^(openai|httpx|instructor|google-genai) "'` must show the lock's versions, and `docker inspect --format '{{.Created}} {{.State.StartedAt}}' <container>` must show a fresh image and start.

## Pitfalls

- **Workflow edits are Red-Line in this repo.** `verify.sh` aborts on staged `.github/workflows/` changes without `ALLOW_REDLINE_EDIT=1`; only set it after the user explicitly approves the workflow switch.
- **Worktree bootstrap leaves an untracked `.husky/_` symlink.** Stage the explicit task file list (`git add <files...>`), never `git add -A`/`git add .`, or the symlink pollutes the diff.
- **Switching only some workflows leaves two sources of truth.** The next dependency added to `requirements.txt` reaches whichever lane still installs `requirements.txt`, and the guard test from step 5 never notices. Switch all install sites or none.