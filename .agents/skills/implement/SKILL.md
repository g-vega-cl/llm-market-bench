---
name: implement
description: Execute an approved plan or SPEC.md end-to-end inside an isolated git worktree using strict Red-Green-Refactor TDD and Ponytail minimal-code discipline.
---

# Implement (Worktree TDD Execution)

Use this skill after receiving explicit user approval on an inline chat plan or `specs/<slug>/SPEC.md` contract. Once approved, run uninterrupted through verification without pausing on routine micro-steps.

## 1. Pre-flight contract check

1. **Ground in QMD first** (`AGENTS.md` Search First): before drafting or approving the plan, query the compiled wiki with `lex` (BM25) over `wiki`, `git-history`, `knowledge-db` via `mcp__qmd__query`, then read the full pages with `mcp__qmd__get`. If the MCP tools are not surfaced, use the Node 24 CLI fallback (`qmd search "..." -c wiki -n 10`). Cite the pages that constrain the work in the plan or `SPEC.md`; a plan citing no prior art is a Red flag, not a shortcut.
2. **Pre-Plan Alignment Gate (mandatory before `SPEC.md` or code on features / ambiguous behavior changes)**: When a request asks to build a feature or change product behavior and scope is not already pinned down, reply first with:
   - **Goal** (1 sentence).
   - **Simplest Acceptable Version** (1-2 sentences) plus an explicit **Not building** list, asking: *"Is this simplest version enough, or what must be added?"*
   - Up to **4 product questions** in one message (only decisions the codebase cannot answer), each with a `(Recommended)` default so the user can reply `"defaults"` on Telegram.
   Wait for the user's answer before writing `SPEC.md` or touching code. Skip this gate for pure questions and obvious localized bug fixes.
3. Confirm explicit plan sign-off exists in the session or ticket. If missing, present a compact plan (exact files, invariants, QMD pages found, and failing TDD test case) and wait for approval first.
4. For multi-file features, database migrations, API changes, or trading/risk logic, verify `specs/<slug>/SPEC.md` exists and stays **1 page (`<= 60` lines)**; put heavy measurements or research dumps in `specs/<slug>/RESEARCH.md`. If exploring `>5` files or unfamiliar systems, delegate discovery to a read-only subagent (`.pi/agents/researcher.md` on Pi, `research` on Antigravity) to return a compressed summary. Localized bug fixes need only the approved chat plan and failing test case. Use this minimal skeleton for `specs/<slug>/SPEC.md`:
   ```markdown
   # <Task Title>
   ## Objective
   <1 sentence stating what changes and why>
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

**A fresh worktree has none of the untracked runtime state**: no `apps/engine/.env`, no `apps/engine/.venv`, no `node_modules`. A `specs/<slug>/verify_*.py` acceptance check or repair script re-run there resolves its credentials from that path, so it dies in the worktree even when the code under test is correct. Do not copy or symlink the env file — the secret-protection gate refuses writes into `.env` paths, and a second copy of credentials is what that gate exists to prevent. Run the worktree's file with the main checkout's interpreter, injecting the values into the child process only:

```bash
./apps/engine/.venv/bin/python3 scripts/run_spec_in_worktree.py \
    .worktrees/<slug> specs/<slug>/verify_close.py --date <YYYY-MM-DD>
```

It prints the child's output plus `exit_code=<n>` and exits with the same status, so quote that line instead of hiding the run behind `| tail`. Read the env file with code, never shell it out — the same gate blocks dumping it.

**Commit hooks do not run in a fresh worktree.** `core.hooksPath` points at husky's generated hook shims, which husky installs only in the main checkout, so `git commit` under `.worktrees/` silently bypasses the secret scan, the red-line gate, ruff, and the agentic suite. Stage the files, run `./.husky/pre-commit` by hand, and only then commit. Never truncate `git commit` output with a pipe — its output is the only evidence the gates ran, and a hidden hook then looks like a clean commit.

If running a long uninterrupted suite on Fedora, wrap heavy commands with `./scripts/inhibit-run.sh <cmd>` so power/sleep actions wait for completion.

## 3. Strict Red-Green-Refactor TDD loop

For each vertical behavior in the plan:

1. **Red**: Write a minimal, hermetic reproduction test (`< 100ms`, zero network sockets, zero artificial sleep) in the colocated test file (`foo.py` -> `test_foo.py`, `Foo.tsx` -> `Foo.test.tsx`). Run it and confirm it fails for the expected reason. **Prove a regression test is red by mutation, and never while a gate is running:** remove the guard, watch the test fail, restore, and only then start the hook or verify run. A mutation overlapping an in-flight `pre-commit` makes the gate mutate the tree it grades — the failure looks like a real regression in a file you already fixed, and the next run contradicts it. Restore the file, re-read it, and confirm `git diff` shows the index matches disk before re-running anything.
   **Build the fixture through the same parser/serializer production uses.** A hand-assembled object carries fields the real path strips (an HTTP `status` the SDK's error model does not declare), and a classifier that reads `str(exc)` then sees a token production never emits — so the test stays green with the fix reverted and the mutation drill is the only thing that catches it. Construct it via the adapter (`APIError(dict(model_validate_json(APIErrorFromJSON, body)))`), and assert the *absence* of the fallback signal the old code relied on, so the test can only pass on the new branch.
2. **Green**: Climb the Ponytail Minimal-Code Ladder (`AGENTS.md`):
   - Delete dead code or collapse boolean flag sprawl first (`[[concepts/state-machines]]`).
   - Prefer config, SQL/PostgREST, or stdlib/existing repo helpers over new code.
   - Keep modules under the 400 LOC soft ceiling (800 LOC hard ceiling). A module sitting **at** the cap cannot take even a new import: put the helper in the module that already owns the data (a session-edge helper belongs beside the calendar, not in the loop that calls it) instead of shaving lines elsewhere, and keep the import one line under the line-length limit — splitting it into a parenthesised block, or letting `ruff --fix`/isort expand it, pushes the file back over the ceiling and fails the architecture test on an otherwise green run.
   Run the targeted test and confirm it turns green.
3. **Refactor & Commit**: Clean up duplication, verify lint/types on touched files, stage strictly task-specific paths (`git add path/to/file`, including `specs/<slug>/SPEC.md` when created for the task), and create an atomic Conventional Commit. **`feat`, `fix`, `perf` and `refactor` require a body of at least 15 characters**, or the commit-msg hook rejects the commit *after* the whole suite has passed; write the message to a file and land it with `git commit -F <file>` rather than inline `-m`.

**Per-file LOC caps can sit below the global ceiling.** A legacy map pins individual modules lower than the 800 hard ceiling, so check that file's own cap before growing it. Collapsing a multi-line call to a 3-line form is usually the cheapest 5-10 lines back.

**A test that greps a config for a token pins text, not the contract.** When the change adds a machine-readable payload (a JSON error body, a status enum, an exit-code contract), parse it in the test and assert the keys the consumer depends on; a substring assertion passes for a body that would crash the real parser, and it also survives a rename of the meaning behind the token. The same rule applies to the consumer: a new code needs a test that constructs the exception/response the production adapter produces, not the code string alone. **A key-set assertion still misses two realistic mutants** — a value blanked to `""`, and two payloads swapped between branches (the key sets stay identical). Assert every value is non-empty and assert the order that selects each payload (which condition precedes which body); run both mutants before believing the test.

**Changing a client or query shape breaks every hand-rolled test double.** Before editing a builder chain, grep the test tree for the symbol the tests reimplement (`.select(`, `_Query`, `_static_client`, `for method in (`) and count the files — the breakage arrives as a shard you did not run, one missing attribute at a time. Patch every double in one pass (add the new method to the chain, give the fake response an exact `count`), then re-run the whole family. A pager driven against a mock also never terminates: a mock page is truthy but iterates to nothing, so coerce the page with `isinstance(raw, list)` and bound the total inside the helper itself.

## 4. Red-line boundaries & stall escalation

Stop early and alert the user on CLI or Telegram **only** if:
- Completing the task requires an unapproved Red-Line edit (defined in `apps/engine/gate_policies.py`: `db/migrations/*.sql`, `apps/engine/autoresearch/evaluator.py`, `apps/engine/local_autoresearch/single_prompt_ratchet.py`, safety-gate/hook scripts, `.github/workflows/*`, or new package dependencies). **Never self-approve it**: `ALLOW_REDLINE_EDIT=1` is the user's decision, not the implementer's. When the red-line file is the only place a switch is reachable (a workflow `env:` block reading a repo variable), ship the safe default that needs no edit and hand the user the exact one-line diff.
- The same check stalls for **2 consecutive fix rounds**: revert the failed patch, record a 3-line negative-knowledge note under `## Failed Attempts` in `specs/<slug>/PROGRESS.md` naming what failed, and ask the user or escalate model tier.
- When resolving a repeatable agent blind spot, lock the fix into the relevant skill or hook plus a regression test (or `apps/engine/agent_trace_eval.py` check) instead of bloating `AGENTS.md`.

## 5. Finish with `/verify` and hold for `/ship`

Run `/verify` (`.agents/skills/verify/SKILL.md`), including the automatic Tier 7 cold-context reviewer subagent configured in `.agents/reviewer-profiles.json`. Do **not** report completion or push while a cold reviewer is still running.

- **2-round review cap**: In Round 1, fix `BLOCKING` findings only (never auto-fix `NON-BLOCKING` or `OUT-OF-SCOPE` items, and do not start an extra loop for an advisory `SIMPLER DESIGN` note). Re-run the reviewer in **Round 2** to verify only the Round 1 fixes. If Round 2 still returns `FAIL`, **stop looping** and escalate to the user with two options: change the underlying architecture or escalate to a stronger model tier.
- Once `verify.sh` is green, the worktree is clean, and `BLOCKING` findings are 0, print the 6-line Finish Gate (`Ready to /ship: YES`) followed by the 2-line turn footer (`State: READY_TO_SHIP` and `Next: Reply /ship to land`) and wait for explicit `/ship` or PR merge before touching `main`. On any earlier or blocked turn, end with the matching `State:` (`ALIGNING`, `PLAN_READY`, `CODING`, `VERIFYING`, or `BLOCKED`) and concrete `Next:` line.
