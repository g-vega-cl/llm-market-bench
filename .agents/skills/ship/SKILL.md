---
name: ship
description: Land a verified worktree branch via merge or PR, deploy affected MiniPC edge services with live PostgREST parity probes, and prune the worktree. Invoke explicitly with /ship.
disable-model-invocation: true
---

# Ship (Verified Release & Edge Deploy Gate)

This skill is manual-only (`disable-model-invocation: true`). Run it only when the user explicitly invokes `/ship` to land a verified worktree branch.

## 0. Precondition: is there anything to land?

Read four facts and quote them before touching the gate — an unshippable tree is a
report, not a job to manufacture:

```bash
git -C .worktrees/<slug> log --oneline main..HEAD                    # empty = no commits
git -C .worktrees/<slug> rev-list --left-right --count origin/main...HEAD
git -C .worktrees/<slug> status --short                             # dirty = in-flight edits
ls specs/<slug>/ 2>/dev/null; git worktree list                      # spec + registration
```

Zero commits plus a dirty tree is the common shape: the work exists only in the
working tree, so there is no diff to review, no verify run bound to it and no
reviewer verdict — three separate gate failures. Do not commit that tree to
manufacture a branch: another session may still be editing it, and its files carry no
spec. State the facts (commits ahead, drift behind, dirty paths, missing spec/verify
log) and ask which of them the user wants to pursue.

A directory under `.worktrees/` with no `.git` file that is absent from `git worktree
list` is a leftover whose metadata was already pruned — cleanup, never a ship target,
and its presence is not evidence that work is ready.

## 1. Pre-ship verification gate

1. Confirm `./.agents/skills/verify/scripts/verify.sh` (or targeted engine/web suites plus strict `wiki_lint.py`) is green and the Tier 7 cold-context reviewer has finished with **0 open `BLOCKING` findings** (`WARN` with only `NON-BLOCKING` or `OUT-OF-SCOPE` items is shippable). Never commit or push while a cold reviewer is still running.

   **`verify.sh` does not run the reviewer for you.** A green run ends with a diff-size warning telling you to ensure the Cold Reviewer inspects 100% of the touched files; when the log carries no reviewer verdict, the gate is half-run. Dispatch the panel yourself: bundle the complete change including untracked files (`git diff` omits them) into one patch file and brief three lenses with no summary of your own reasoning — **facts** (every path, line, prop and inventory claim against the tree), **design/adversarial** (name the concrete sequence in which it still fails), and **tests** (for each planned behaviour, the mutation the suite would miss). The tests lens must *run* mutants in a scratch copy (`cp -a` the worktree to `~/.hermes/cache/scratch/<slug>-mut`, one-line mutations, report CAUGHT/MISSED per behaviour) — a suite that stays green while a deliberate mutation passes has proven nothing, and that is exactly how a page contract with no assertion behind it ships. Require a plain verdict per lens (`SOUND` or `BLOCKING`/`NON-BLOCKING` with `file:line`), then re-check each headline finding yourself: a child's summary is a self-report, and one of the three blocking findings this gate produced was only believable after reading the code. A fix round is new code, so re-review the revision (a single delta reviewer briefed on what each fix now claims) before landing.

   **A lens child writes into the tree it is reviewing, and those probe files are yours to clean.** A design lens proving a contrast claim added a throwaway route (`apps/web/src/routes/probe-*.tsx`) and started `vite dev`, whose typegen also rewrote `routeTree.gen.ts` — three dirty paths in a worktree that was about to be committed and verified. Brief every lens to work in a `cp -a` scratch copy, then `git status --short` in the worktree the moment the panel returns, delete anything you did not author and `git checkout --` the regenerated files, before `verify.sh` and the commit. Treat a `MISSED` row from the tests lens as a finding to fix, not a note: the mutant that stayed green is the assertion to add, and the new test is new code, so it goes into the delta review rather than being added after the verdict. **For a relocation diff — a block, heading or control moved to another position — brief that lens with the reverse move as the mutant.** Presence, text and count assertions all survive "put it back where it was", so a page can be restructured end to end with the whole suite green; the assertion that protects the change compares the two nodes with `compareDocumentPosition` (`Node.DOCUMENT_POSITION_FOLLOWING`) or asserts the block's carrier (`[data-stage-variant="footer"]`, the labelled `section`), not just that the text exists somewhere on the page.

   **Running the built page from a worktree for the acceptance proof.** The secret gate refuses writing, copying or sourcing a `.env` path, so start `srvx` through a small launcher that parses the main checkout's `apps/web/.env` into the child environment (`subprocess.Popen(['pnpm','start'], cwd=worktree_apps_web, env=env)`) and binds a free port. Kill by port before restarting (`PID=$(lsof -ti :<port> | head -1); [ -n "$PID" ] && kill "$PID"`): a rebuild leaves the old server answering `200` with the previous bundle, so restart, then grep the served HTML for a class or string only the new build contains. Measure at 360 and 1280 with `browser_exec` + `Emulation.setDeviceMetricsOverride`, and quote `scrollWidth`/`clientWidth` next to the element rects.

   **A fresh worktree starts without the ignored runtime pieces, but the web tier is one cheap install away.** It has no `apps/engine/.env`, no `apps/engine/.venv`, and no `node_modules` (all gitignored), so `verify.sh` dies at its first real dependency — typically `pnpm biome check` → `biome: command not found`, a failure its own `| tail` hides unless you check `PIPESTATUS`. Run `pnpm install --frozen-lockfile` in the worktree (seconds from the pnpm store) and put the main checkout's interpreter on `PATH`; then the full web + engine suite runs there. Only when an install genuinely cannot complete should you fall back to what the worktree supports: `wiki_lint.py`, pytest with the **main checkout's** interpreter, `ruff check --config apps/engine/ruff.toml <files>`, and the branch's acceptance script through `scripts/run_spec_in_worktree.py` (below). Then state in the ship report exactly which gates did not run and why; never present that as a green suite.

   **A diff touching a red-line path aborts the gate before any tier runs.** `verify.sh` exits with `ERROR [RED-LINE PROTECTED PATH]` for `db/migrations/**` and the other protected paths, and `.husky/pre-commit` enforces the same check. Do not work around it: re-run with `ALLOW_REDLINE_EDIT=1` only after the user has signed off on that specific path in this conversation, and say in the ship report that the flag was set and why. The failure arrives at the top of the log, before wiki/lint/pytest, so a run that "failed instantly" is usually this, not a broken suite.

   **A gate that fails on its own tooling is fixed at the wrapper, never bypassed.** The repo blocks `--no-verify`, `commit -n` and force pushes, so a hook whose test line passes a flag the installed CLI now rejects (the web test step calls `pnpm test --maxWorkers=<n>`, which pnpm 10 parses as its own unknown option) would otherwise stop every commit. Put a transparent shim earlier on `PATH` that rewrites just that call (insert the `--` separator), run the hook unmodified, and log the hook defect as an `[UNVERIFIED]` bullet in `wiki/entities/triage-inbox.md`. Bypassing is never the fix; shimming keeps the gate's tiers running.

   **Run the skipped tier for real in the main checkout after the fast-forward**, where `node_modules/.bin/biome` exists — a worktree `--web` failure is missing dependencies, not a regression, and deferring it silently is how a config change lands without a web build.

   **Never `ln -s` or copy the engine env file into the worktree.** The secret-protection gate refuses writes into `.env` paths, and a second copy of credentials is what the gate exists to prevent. Inject the values into the child process instead — `scripts/run_spec_in_worktree.py` does it, prints nothing, and returns the child's exit code.

   **Two moves that work when that helper is absent.** For the engine suite (which reads no secrets), put the main checkout's interpreter on `PATH` and run the gate in the worktree — it finds `python3`/`ruff` and never needs `.env`:
   ```bash
   cd .worktrees/<slug> && PATH="$PWD/../../apps/engine/.venv/bin:$PATH" .agents/skills/verify/scripts/verify.sh --engine
   ```
   For a probe that must reach the archive DB, load the main checkout's env **in-process** before importing the engine, and point `sys.path` at the worktree — never a second file on disk:
   ```python
   load_dotenv("/home/cv/Documents/Code/llm-market-bench/apps/engine/.env")
   sys.path.insert(0, "/home/cv/Documents/Code/llm-market-bench/.worktrees/<slug>/apps/engine")
   ```
   `core.config` resolves `ARCHIVE_DB_URL` / `ARCHIVE_DB_SERVICE_ROLE_KEY` (the `SUPABASE_*` names are legacy fallbacks), so a probe built on `config.SUPABASE_URL` raises `AttributeError` before it queries anything. Run the final acceptance a second time in the main checkout, where the real `.env` lives.
   **Agent-facing docs are gated by their own tests, and the byte ceilings are not the ones the docs quote.** `AGENTS.md` has a hard **5,000-byte** cap enforced by `tests/test_agentic_context_layout.py` (the file itself only warns about the 20,000-byte `wiki_lint.py` limit for root/rule `.md`), and that same test pins the exact footer state list and page inventory — so a terse one-line rule addition can turn the engine suite red on a file nobody thinks of as code. Measure before committing (`wc -c AGENTS.md`), tighten the wording rather than deleting the rule, and re-run that test plus `wiki_lint.py` after touching `AGENTS.md`, `.agents/rules/*`, or the State/Next vocabulary.
2. **Quarantine `OUT-OF-SCOPE` items**: If the Finish Gate reported sanity-checked `OUT-OF-SCOPE` items (max 3), append each as one `[UNVERIFIED]` bullet to `wiki/entities/triage-inbox.md` (`- [ ] [UNVERIFIED] path:line — <1-sentence claim> (noticed <YYYY-MM-DD> during <branch>; not yet reproduced)`). Keep `ROADMAP.md` product-focused; do not dump unverified reviewer remarks there.
3. **Compound**: When this branch uncovered an agent blind spot, update the relevant skill or hook and lock in a regression test (or Layer 4 check in `apps/engine/agent_trace_eval.py`) instead of bloating `AGENTS.md`. Fold durable architectural lessons, invariants, or negative-knowledge findings from `specs/<slug>/PROGRESS.md` into `wiki/` (and run `apps/engine/wiki_lint.py` — it is not under `scripts/`) before landing.
   **If `skill_manage` refuses the patch because the skill's SKILL.md is at its character ceiling, stop editing SKILL.md.** Put the lesson in the `references/` file that already covers the topic, add nothing to the umbrella, and say in the ship report that SKILL.md needs a split — trimming a rule to fit is how a skill loses the sentence that mattered.
4. Remove ephemeral `specs/<slug>/PROGRESS.md` and `.scratch/qa/` artifacts after compounding, then run `git status --short` inside the worktree and confirm zero uncommitted edits or stray scratch files (`specs/<slug>/SPEC.md` stays committed with the branch).
5. Inspect `git log main..HEAD --oneline` and `git diff --stat main...HEAD` to confirm commit messages pass `apps/engine/commit_msg_lint.py` and touch only intended files.
   **A worktree's `git diff main` is only your work while `main` has not moved.** In this repo parallel sessions land on `main` mid-task, and their added files show up in your diff as *deletions*, inflating it several-fold and handing the cold reviewer a phantom revert to audit. Before cutting the diff you hand to a reviewer (and before landing), run `git fetch origin main && git log --oneline <base>..origin/main`; if it shows anything, commit your work, `git rebase origin/main`, re-run the gate on the new base, and re-cut the diff. Rebase, never `git diff main` against a base you branched from hours ago.

## 2. Land onto `main` or open a PR

- **Hand cold reviewers the tree, not a saved diff.** A patch file exported earlier drifts from the
  index as fixes land; a 13-line gap (one extra re-export, one test edit) was enough for a reviewer to
  audit code that no longer existed and report an `ImportError` the staged tree did not have. Tell the
  reviewer `git diff --cached` is authoritative, re-export at dispatch time if you must hand over a file,
  and expect one lens to flag the drift itself rather than a defect.
- **Standard solo fast-forward (default unless user asked for a PR)**:
  ```bash
  git fetch origin main
  git rebase origin/main
  # From main checkout (preserving any unrelated local edits via stash if needed, or pushing HEAD:main):
  git push origin HEAD:main
  ```
  Note: Pushing to `origin/main` triggers `docker/archive/watch_web_deploy.sh` when web/package paths changed. Commit-time gates (targeted staging, keyless worktree, `# noqa: F401` re-exports, `apps/web` typecheck, the `pipeline.md` metadata test) are in `references/commit-and-hook-gates.md`.
- **A deleted module turns `wiki_lint` red on pages you never opened, and the pre-commit hook runs that lint.** Deleting or renaming a component leaves `wiki/` carrying `broken-code-ref` entries — prose bullets, and generated churn tables that list every high-risk file by path — so the hook fails after the suite is green with `✗ wiki/ has N issue(s)`, one per stale reference. Before committing a deletion, `grep -rln '<deleted/path>' wiki/` and fix each hit: repoint the reference at the module that now owns the behaviour, or drop the churn-table row outright. Then re-run `apps/engine/wiki_lint.py` before retrying the commit. This is behaviour the branch changed, so it is in scope — unlike pre-existing drift, which belongs in `triage-inbox.md`.
- **Write the commit message to a path nobody else writes.** A parallel session overwrote `/tmp/msg.txt` between the write and `git commit -F`, so a correct commit landed under another branch's subject — the content was right and the history reads as someone else's work. Use `~/.hermes/cache/scratch/<slug>-commit-msg.txt`, then check `git log --oneline -1` before pushing; if the subject is not yours, `git commit --amend -F <same path>` (amend re-runs the hook, so keep the red-line flag in the environment).
- **Landing proof**: after `git pull --ff-only origin main` in the main checkout, re-run the branch's acceptance command **verbatim** there, where the real `.env` and `.venv` live, and quote its output and exit code. A command that only passed inside the worktree through the child-env shim proves "the shim works", not "the code is fixed" — this second run is what separates the two.
- **The web auto-deploy's state file records attempts, so a fresh `failed` line is not a failed deploy.** A push touching web paths triggers `watch_web_deploy.sh`, and `~/.config/benchify/last-web-deploy` carries `<sha> failed <ts>` from the first attempt while a retry minutes later writes `ok` — the container is already rebuilt from the landed commit in between. Do not report the `failed` line to the user: re-read the file once `docker inspect market-bench-web-app` shows a newer `StartedAt`, then confirm in this order — `APP_COMMIT` equals the landed sha, the container is `healthy`, and the served page carries the feature's own marker (`data-testid`, `aria-label`, one word from a single text node). A matching `app-*.css` hash proves the build shipped, not that the block rendered. `journalctl --user -u benchify-web-deploy.service` carries both smoke checks ("primary workstation" and `cv-minipc@192.168.88.7`); quote those when they and the state file disagree.
- **The main checkout can be dirty from writers that are not you**: background curators and parallel sessions edit `.agents/skills/`, `wiki/`, and scratch files there. Check `git status --short` before and after the fast-forward, and never stage or commit an edit you did not author — surface the paths and ask. The zero-uncommitted-edits rule in step 1.4 binds the worktree being landed, not unrelated drift in main.
- **`git pull --ff-only` aborts when a parallel session has *committed* in the main checkout without pushing.** Local `main` is then 1 ahead / 1 behind (`git rev-list --left-right --count origin/main...HEAD` returns `1 1`) and the pull fails with `fatal: Not possible to fast-forward, aborting` — after your push already succeeded, so the repo looks half-landed. Do not rebase, reset, stash or force that checkout: the extra commit is not yours and its author may still be working on it. Report the sha and the divergence, and still produce the landing proof — run the acceptance from the landed commit (the branch worktree is sitting on it) with the main checkout's interpreter, and run any DB/REST probe from the main checkout so it reads the real `.env` — then state in the report that the checkout is behind `origin/main` rather than implying the fast-forward happened. Publishing their commit by rebasing it onto yours is the one thing not to do.
- **Landing edits you did not author**: read every file end to end before committing — curator drafts can be wrong exactly where it matters (a helper whose argv order contradicted its own usage line, a doc path the reference lint rejects). Copy the files into a fresh worktree, fix what is broken there, run the agentic suite and `./.husky/pre-commit` by hand, then commit and push as usual; afterwards discard the main checkout's copies (`git checkout -- <paths>` plus any untracked directories) and `git pull --ff-only`. Preserve the author's intent and structure — the job is to make the text true, not to rewrite it.
- **Pull request path (when requested or for Red-Line review)**:
  ```bash
  git push -u origin "$(git branch --show-current)"
  gh pr create --fill
  ```

## 3. MiniPC edge & PostgREST replica parity (`PGRST205` guard)

Check `git diff --name-only origin/main~1 origin/main` (or the branch diff) for `db/migrations/`, `apps/free_llm_proxy/`, `apps/engine/trading/`, or `docker/archive/`. If none appear (a `specs/`, wiki, or docs-only landing), say so explicitly and skip the deploy — do not deploy "to be thorough". Otherwise:

**Find where the changed code actually executes before choosing skip-or-deploy.** The LLM agent pipeline (`pipeline/`, `core/llm/`) runs from GitHub Actions (`ingest.yml`, `working-directory: apps/engine`), which checks out `origin/main` on every run — landing the commit is the whole deployment for that path. The MiniPC containers (`market-bench-live-spy-trader`, `market-bench-recipe-worker`) carry their own rsynced `/app` copy that can be weeks stale, so `docker exec <container> grep -c <new_symbol> /app/apps/engine/<file>` answers two questions at once: whether that container runs the module you changed at all, and whether its copy is current. Read it before quoting a container as a deploy target or as evidence of live drift.

**The trigger is a prompt to check, not an order to deploy.** A migration-only diff whose DDL you already applied by hand, whose signature/object already answers on every endpoint (`pg_proc`, then one compressed probe per endpoint), and that ships no engine code, has nothing left for `deploy_secondary.sh` to deliver — one recreate of the trader container buys nothing and costs an in-flight turn, which the same script causes inside the session window (14:30–21:00 UTC). Quote the per-endpoint probe in the report, name the skip, and give the reason; "it touched db/migrations so I deployed" restarts a live trading loop to prove a container can start.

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
   Then confirm the daemon actually runs the landed code — a restart alone is not proof. The engine container mounts the repo at `/app`, so the module path is `/app/apps/engine/...` and it usually has no `APP_COMMIT`, so asking for one returns nothing and proves nothing:
   ```bash
   ssh -o BatchMode=yes cv-minipc@minipc 'docker ps --filter name=<container> --format "{{.Status}} {{.CreatedAt}}"
   docker exec <container> python3 -c "import execution.<new_module> as m; print(m.__file__)"'
   ```
   A container whose code is rsynced rather than baked into an image also picks the change up only on restart — verify the `Up <n> seconds` timestamp moved, and that a symbol you added is present in the mounted file. `Up` is still not proof the daemon reached its loops: a process that dies during startup (venue unreachable, bad config, refused verification) also shows `Up` between restarts with no loop lines at all. Grep the log for the loop's own start line and, for the trader, query `/api/tape/health` for the loop key; if startup is blocked by an external dependency, report that as the unproven step instead of quoting the uptime.

   **The deployer rsyncs the working tree, so a dirty main checkout ships other sessions' code.** `deploy_secondary.sh` syncs `REPO_ROOT` and then builds images from it, so uncommitted engine files that are not yours go to the edge and into the rebuilt container. `git status --short` before step 2, every time: if the tree carries another session's work, or the 14:30–21:00 UTC session window is open, deliver a config-only change without the full deploy — `rsync -avz <file> cv-minipc@minipc:~/llm-market-bench/<dir>/` then `ssh -o BatchMode=yes cv-minipc@minipc 'cd ~/llm-market-bench/<dir> && bash ensure_proxy_config.sh <compose> <service> <container> <conf>'`. `EXIT=0` means that container is running and serving those exact bytes, and it recreates only that service. Confirm inside the container (`docker exec <c> sh -c 'nginx -T | grep …'`), then probe with a code the error page does not intercept — a `POST` to a nonexistent RPC answers `404` with PostgREST's own `PGRST202`, which proves routing end to end while writing nothing. Report the deferred image rebuild as a named follow-up with the exact command, not as done.
3.   If `db/migrations/*.sql` changed, probe `https://benchify-archive-db.clvg.uk/rest/v1/<table_name>?limit=1` and confirm HTTP `200 OK` with zero `PGRST205` schema-cache errors.
   A `200` proves the schema cache is fresh, not that your DDL ran. No migration runner turns up in `scripts/` or `docker/archive/`, so the primary's SQL is applied explicitly — confirm the object itself (`select proname from pg_proc where proname = '<fn>'`, or a probe of the view you changed) before reporting the migration landed, and state plainly if the deploy only reloaded the edge.
   **No `psql` binary on the host is not "no DB access", so check before telling the user you cannot apply it.** The primary is the local container (`docker ps --filter name=market-bench-archive-db`, published on `5433`); the MiniPC runs the replica. Apply through the container — never install a client, never ask the user for a DSN before looking:
   ```bash
   docker exec -i market-bench-archive-db psql -U postgres -d market_bench_archive -tAc \
     "select pg_get_functiondef('public.<fn>(<argtypes>)'::regprocedure)" > ~/.hermes/cache/scratch/<fn>_before.sql
   docker exec -i market-bench-archive-db psql -U postgres -d market_bench_archive \
     -v ON_ERROR_STOP=1 -f - < db/migrations/<file>.sql
   ```
   That first dump is the rollback, so take it before the DDL. Afterwards probe **both** layers: the installed definition (`pg_get_functiondef(...) like '%<new_column>%'`) and one real call using the new argument — `CREATE OR REPLACE` accepts a file whose new column the old signature lacks, and an unknown sort key can fall back silently instead of erroring.
   Replica parity is confirmed by the public OpenAPI, not just a table `200`: `curl -s https://benchify-archive-db.clvg.uk/rest/v1/` and grep the function's spec for the new column.
   **A reviewer claim about runtime behaviour is a hypothesis about the live object, not about the repo file — test both before it gates the ship.** `select pg_get_functiondef('public.<fn>'::regproc);` answers "is the running definition the broken one?" and the answer can be *no* while the file is still broken: a migration that was never applied leaves the previous signature installed, which is why the system keeps working while the repo carries a body that would raise on first call. Report which of the two you verified, quarantine the repo-side defect in `wiki/entities/triage-inbox.md` (a red-line migration is its own branch, not a drive-by fix), and never let a reviewer's "this cannot work" reach the user as a live outage without that query behind it. Note that `CREATE OR REPLACE FUNCTION` validates a plpgsql body at *call* time, not at creation, so a file with mismatched INSERT columns applies cleanly and fails on the first trade.

## Report shape

Plain text, verdict first, no narration of the steps you took. Name what landed (shas), what
was applied (migration, deploy), what is **not** proven and why, then the single next action.
End with exactly two lines: `State: <LABEL>` and `Next: <one concrete action>`.

State labels are claims the user reads literally. `VERIFYING` means work is running right now —
never use it while blocked on an answer or waiting on an external system; that is `BLOCKED`.
`READY_TO_SHIP` only when the suite is green and an explicit go-ahead is the only thing left.
`SHIPPED` is allowed with a named unproven step, but never with uncommitted or unverified files.

## 4. Worktree cleanup

Once commits are safely on `origin/main` (or PR is merged), remove the finished worktree and prune metadata:

```bash
git worktree remove .worktrees/<slug>
git worktree prune
git branch -d feat/<slug>
```
