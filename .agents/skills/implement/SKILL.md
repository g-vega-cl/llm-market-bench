---
name: implement
description: Execute an approved plan or SPEC.md end-to-end inside an isolated git worktree using strict Red-Green-Refactor TDD and Ponytail minimal-code discipline.
---

# Implement (Worktree TDD Execution)

Use this skill after receiving explicit user approval on an inline chat plan or `specs/<slug>/SPEC.md` contract. Once approved, run uninterrupted through verification without pausing on routine micro-steps.

## 1. Pre-flight contract check

1. **Ground in QMD first** (`AGENTS.md` Search First): before drafting or approving the plan, query the compiled wiki with `lex` (BM25) over `wiki`, `git-history`, `knowledge-db` via `mcp__qmd__query`, then read the full pages with `mcp__qmd__get`. If the MCP tools are not surfaced, use the Node 24 CLI fallback (`qmd search "..." -c wiki -n 10`). Cite the pages that constrain the work in the plan or `SPEC.md`; a plan citing no prior art is a Red flag, not a shortcut.
2. **Pre-Plan Alignment Gate (mandatory before `SPEC.md` or code on every feature / ambiguous behavior change)**: Every feature must lock a concrete `Goal`, `Metric`, and `Invariants` before writing `SPEC.md` or touching code. If any of those three is missing or unmeasurable, grill the user with up to **4 numbered text questions** (`(Recommended)` defaults first) and STOP until all three are locked. Present the 4-line Goal Card (`.agents/rules/communication.md`):
   ```text
   Goal: <one concrete outcome>
   Done when: <checkable metric, score, or test command>
   Invariants: <what must not break or change>
   Not doing: <1-2 explicit exclusions>
   ```
   Include a 1-2 sentence **Simplest Acceptable Version** on multi-file features and wait for `"go"` or a tweak before writing `SPEC.md` or touching code. Skip this gate only for pure questions and already-exact instructions that already name file, change, metric/test, and invariants.
3. Confirm explicit plan sign-off exists in the session or ticket. If missing, present a compact plan (exact files, metric, invariants, QMD pages found, and failing TDD test case) and wait for approval first. Lock exact `Permitted Paths` and failing tests by default (mandatory when a strong planner hands off to a cheap implementer or DeepSeek runs end-to-end); leave implementation steps open only when a frontier model (Gemini Neon) both plans and codes an optimization or research task.
4. For multi-file features, database migrations, API changes, or trading/risk logic, verify `specs/<slug>/SPEC.md` exists and stays **1 page (`<= 60` lines)**; put heavy measurements or research dumps in `specs/<slug>/RESEARCH.md`. If exploring `>5` files or unfamiliar systems, delegate discovery to a read-only subagent (`.pi/agents/researcher.md` on Pi, `research` on Antigravity) to return a compressed summary. Localized bug fixes need only the approved chat plan and failing test case. Use this minimal skeleton for `specs/<slug>/SPEC.md`:
   ```markdown
   # <Task Title>
   ## Objective
   <1 sentence stating what changes and why>
   ## Metric
   <Checkable score, number, or test command that defines success>
   ## Invariants
   - <What must not break or change>
   ## Simplest Acceptable Version
   <1-2 sentences describing the smallest working build>
   ## Non-goals
   - <What is explicitly NOT being built>
   ## Acceptance Criteria
   - WHEN <trigger/state>, THE SYSTEM SHALL <observable outcome>.
   ## Permitted Paths
   - `path/to/file.py`, `path/to/test_file.py`
   ## Forbidden Red-Line Paths
   - `db/migrations/*`, `apps/engine/autoresearch/evaluator.py`
   ## Verification Commands
   - `cd apps/engine && ./.venv/bin/python3 -m pytest path/to/test_file.py`
   ```
5. **On-disk progress memory (`specs/<slug>/PROGRESS.md`, optional)**: Keep `specs/<slug>/SPEC.md` immutable (`<= 60` lines) as the approved contract. For multi-session or stalled tasks, record live execution state in `specs/<slug>/PROGRESS.md` with three short sections (`## Done`, `## Failed Attempts`, `## Next`) so a resumed run or fresh session picks up without repeating failed paths. Fold durable lessons into skills, regression tests, or `wiki/`, and delete `PROGRESS.md` on `/ship`.

## 2. Isolated git worktree setup

Never code directly on a shared dirty checkout. Create or enter a dedicated worktree under `.worktrees/<slug>`:

```bash
./scripts/worktree-new.sh <slug>
```

**A feature already live from uncommitted main-checkout files**: `worktree-new.sh` branches from `HEAD`, so the dirty files do not follow. Copy the tracked-modified files and untracked module(s) from the main checkout into `.worktrees/<slug>` at the same relative paths, confirm `git -C .worktrees/<slug> status --short`, save a patch of those paths under `.scratch/`, and ask the user before discarding the tracked copies in main (never discard uncommitted files unasked). Unrelated uncommitted edits stay untouched. Do not commit in main because that copy happens to be the deployed one — the worktree branch is the one that gets verified and lands.

**A fresh worktree has none of the untracked runtime state**: no `apps/engine/.env`, no `apps/engine/.venv`, no `node_modules`. A `specs/<slug>/verify_*.py` acceptance check or repair script re-run there resolves its credentials from that path, so it dies in the worktree even when the code under test is correct. Do not copy or symlink the env file — the secret-protection gate refuses writes into `.env` paths, and a second copy of credentials is what that gate exists to prevent. Run the worktree's file with the main checkout's interpreter, injecting the values into the child process only:

```bash
./apps/engine/.venv/bin/python3 scripts/run_spec_in_worktree.py \
    .worktrees/<slug> specs/<slug>/verify_close.py --date <YYYY-MM-DD>
```

It prints the child's output plus `exit_code=<n>` and exits with the same status, so quote that line instead of hiding the run behind `| tail`. Read the env file with code, never shell it out — the same gate blocks dumping it.

**Commit hooks in worktrees**: `scripts/worktree-new.sh` symlinks `.husky/_` from the main checkout so git hooks execute automatically on commit. If working inside a manually created worktree that lacks `.husky/_`, run `./.husky/pre-commit` before committing. Never truncate `git commit` output with a pipe so hook output stays visible.

If running a long uninterrupted suite on Fedora, wrap heavy commands with `./scripts/inhibit-run.sh <cmd>` so power/sleep actions wait for completion.

## 3. Strict Red-Green-Refactor TDD loop

State a 1-2 sentence plan before starting, then post a brief update only when starting a major phase, changing plan, or launching a slow command. Work one vertical slice at a time (`<= 3` files per edit-test cycle) and keep tool outputs narrow (`pytest path/to/test.py -q`, line-ranged reads) so long sessions stay clean on smaller models like DeepSeek.

For each vertical behavior in the plan:

1. **Red**: Write a minimal, hermetic reproduction test (`< 100ms`, zero network sockets, zero artificial sleep) in the colocated test file (`foo.py` -> `test_foo.py`, `Foo.tsx` -> `Foo.test.tsx`). Run it once and confirm it fails for the expected reason. Construct fixtures through production parsers/serializers rather than hand-rolled dicts with extra fields, and verify real behavior rather than mocking the unit under test. For security, financial, or safety-gate fixes, also run a quick mutation check (temporarily remove the guard while no hook/verify run is active, confirm the test fails, then restore).
2. **Green**: Climb the Ponytail Minimal-Code Ladder (`AGENTS.md`):
   - Delete dead code or collapse boolean flag sprawl first (`[[concepts/state-machines]]`).
   - Prefer config, SQL/PostgREST, or stdlib/existing repo helpers over new code.
   - Keep modules under the 400 LOC soft ceiling (800 LOC hard ceiling, or lower legacy per-file caps). When changing a client or query builder chain, update all test doubles in one pass.
   - **Fail-closed lookups**: when a filter joins rows through an auxiliary lookup (owner map, allowlist, ref table), make the loader distinguish failure (`null`) from empty (`[]`), drop rows whose join key is unknown, and fail the caller closed on a failed lookup. A `[]`-default table mock hides the leak — add tests for the error response, the empty-rows response, and the unknown-key row, and update existing fixtures' mocks to answer the newly queried table (they otherwise silently return no rows).
   Run the targeted test once and confirm it turns green. If the same error repeats after 2 fix attempts, stop patching, write `specs/<slug>/PROGRESS.md` (`Done` / `Failed Attempts` / `Next`), and escalate instead of looping.
3. **Refactor & Hold for `/ship`**: Clean up duplication and verify lint/types on touched files. When responding to Tier 7 reviewer or swarm findings, verify each `BLOCKING` item against `file:line` or repro before editing; push back with concrete `file:line` or test output rather than blindly obeying or dismissing. Do not commit before `/ship` unless the user explicitly asks. When committing on `/ship` (or when asked), stage strictly task-specific paths (`git add path/to/file`, including `specs/<slug>/SPEC.md` when created for the task) and use an atomic Conventional Commit (`feat`, `fix`, `perf`, and `refactor` require a body of at least 15 characters; use `git commit -F <file>` when multiline).

## 4. Red-line boundaries & stall escalation

Stop early and alert the user on CLI or Telegram **only** if:
- Completing the task requires an unapproved Red-Line edit (defined in `apps/engine/gate_policies.py`: `db/migrations/*.sql`, `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, safety-gate/finish-gate/hook scripts, or `.github/workflows/*`) or an unapproved new dependency (`AGENTS.md` Minimal-Code Ladder). **Never self-approve it**: `ALLOW_REDLINE_EDIT=1` is the user's decision, not the implementer's. When a red-line file is the only place a switch is reachable, ship the safe default that needs no edit and hand the user the exact one-line diff. A new `db/migrations/*.sql` writes fine with `write_file`, but a later `patch` on that file trips the same Red-Line `ask` gate; if the prompt times out the edit is blocked — do not retry it, move the fix to the non-redline side (e.g. scope the test guard) or ask the user explicitly.
- The same check stalls for **2 consecutive fix rounds**: revert the failed patch, record a 3-line negative-knowledge note under `## Failed Attempts` in `specs/<slug>/PROGRESS.md` naming what failed, and ask the user or escalate model tier.
- When resolving a repeatable agent blind spot, lock the fix into the relevant skill or hook plus a regression test (or `apps/engine/agent_trace_eval.py` check) instead of bloating `AGENTS.md`.

## 5. Finish with `/verify` and hold for `/ship`

Run `/verify` (`.agents/skills/verify/SKILL.md`). For high-risk or multi-file diffs (`> 2` prod files, `db/migrations/`, execution/trading/autoresearch, web `routes/`, or Red-Line paths), include the Tier 7 cold-context reviewer subagent configured in `.agents/reviewer-profiles.json` and do **not** report completion or push while a cold reviewer is running; localized low-risk diffs (`<= 2` prod files) may skip the subagent review unless requested.

- **2-round review cap**: In Round 1, fix `BLOCKING` findings only (never auto-fix `NON-BLOCKING` or `OUT-OF-SCOPE` items, and do not start an extra loop for an advisory `SIMPLER DESIGN` note). Re-run the reviewer in **Round 2** to verify only the Round 1 fixes. If Round 2 still returns `FAIL`, **stop looping** and escalate to the user with two options: change the underlying architecture or escalate to a stronger model tier.
- Once `verify.sh` is green and `BLOCKING` findings are 0, print the 6-line Finish Gate (`Ready to /ship: YES`) followed by the 2-line turn footer (`State: READY_TO_SHIP` and `Next: Reply /ship to land`) and wait for explicit `/ship` before committing or touching `main` (uncommitted verified worktrees are `READY_TO_SHIP`; do not commit without asking). On any earlier or blocked turn, end with the matching `State:` (`ALIGNING`, `PLAN_READY`, `CODING`, `VERIFYING` only while a check is actively running, or `BLOCKED`) and a concrete `Next:` line.
