---
name: implement
description: Execute an approved plan or SPEC.md end-to-end inside an isolated git worktree using strict Red-Green-Refactor TDD and Ponytail minimal-code discipline.
---

# Implement (Worktree TDD Execution)

Use after explicit plan or `specs/<slug>/SPEC.md` approval. Once approved, execute uninterrupted through verification. Templates and worktree edge cases live in `references/worktree-and-spec.md`.

## 1. Pre-flight & worktree

1. Query `wiki` via `qmd` (`lex` then `get`) first; cite relevant pages in the plan or `SPEC.md`.
2. **Pre-Plan Alignment Gate**: For ambiguous or multi-file features, lock `Goal:`, `Done when:`, `Invariants:`, `Not doing:`, and a 1-sentence **Simplest Acceptable Version** before coding (`specs/<slug>/SPEC.md` `<= 60` lines; heavy dumps in `specs/<slug>/RESEARCH.md`; delegate `>5`-file exploration to a read-only subagent). Track stalls in ephemeral `specs/<slug>/PROGRESS.md` (`## Done`, `## Failed Attempts`, `## Next`).
3. Create an isolated worktree (`./scripts/worktree-new.sh <slug>`) under `.worktrees/<slug>`. Never copy or symlink `.env` into a worktree (`scripts/run_spec_in_worktree.py` injects env for spec scripts).

## 2. Strict Red-Green-Refactor TDD

Work one vertical slice at a time (`<= 3` files per cycle):

1. **Red**: Add a hermetic failing test (`< 100ms`, zero sockets/DNS/sleep) in the colocated test file and confirm it fails for the right reason.
2. **Green**: Delete/simplify first (`[[concepts/state-machines]]`), reuse stdlib/existing helpers, keep modules `< 400` LOC soft (`800` hard). Confirm the targeted test turns green.
3. **Refactor & stall cap**: Clean up duplication and run lint/types. If the same error fails twice in a row, stop patching, log `## Failed Attempts` in `specs/<slug>/PROGRESS.md`, and escalate or start a fresh session.

## 3. Red-Line stops & finish

- Stop only if an unapproved Red-Line file (`apps/engine/gate_policies.py`), unapproved dependency, or 2-strike stall blocks progress.
- Run `/verify` (`.agents/skills/verify/SKILL.md`), include a cold reviewer on Red-lane diffs (fix `BLOCKING` only; escalate if Round 2 still fails), and do not commit before `/ship` (`State: READY_TO_SHIP`, `Next: Reply /ship to land`).
