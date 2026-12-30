# Implement Reference (Worktree, SPEC Template & Red-Line Nuances)

Detailed reference moved out of `implement/SKILL.md` so the skill stays compact.

## Minimal `specs/<slug>/SPEC.md` Skeleton (`<= 60` lines)

```markdown
# <Task Title>
## Objective
<1 sentence stating what changes and why>
## Metric
<Checkable score, number, or test command>
## Invariants
- <What must not break>
## Simplest Acceptable Version
<1-2 sentences>
## Non-goals
- <Explicit exclusions>
## Acceptance Criteria
- WHEN <trigger/state>, THE SYSTEM SHALL <observable outcome>.
## Permitted Paths
- `path/to/file.py`, `path/to/test_file.py`
## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest path/to/test_file.py`
```

## Worktree Runtime Details

- **Live dirty files on main**: Copy modified/untracked task files into `.worktrees/<slug>`, save a patch to `.scratch/`, and ask before reverting copies in main.
- **No `.env` in worktrees**: Never copy or symlink `.env`. Run spec scripts needing credentials via `./apps/engine/.venv/bin/python3 scripts/run_spec_in_worktree.py .worktrees/<slug> specs/<slug>/verify_close.py`.
- **Hooks & power**: `scripts/worktree-new.sh` symlinks `.husky/_`. Wrap long suites with `./scripts/inhibit-run.sh <cmd>`.
- **Fail-closed lookups**: Distinguish lookup failure (`null`) from empty (`[]`), drop unknown join keys, and test error/empty/unknown paths.
- **Red-Line paths** (`apps/engine/gate_policies.py`): Never self-approve `ALLOW_REDLINE_EDIT=1`; stop and ask the user explicitly.
