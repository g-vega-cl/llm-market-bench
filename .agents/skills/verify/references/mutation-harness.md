# Mutation harness: prove the mutants, not just the tests

The tests lens of the cold-review panel runs one-line defects against the suite. A run that
reports CAUGHT for a defect the suite never exercised has proven nothing, and it is worse than
no run because the gate then reads green. This file holds the rules the SKILL.md line points
at.

## The harness must prove itself first

- **Copy `packages/config` with `apps/engine`.** `core.config` reads
  `packages/config/models.json` from the repo root; a scratch tree without it cannot import
  the package, pytest exits 4 at collection, and every mutant looks caught for the wrong
  reason. This happened: six mutants reported CAUGHT and all six were collection errors.
- **Assert a baseline green pass before mutating.** If the same tests do not pass unmutated in
  the copy, abort the run rather than recording verdicts.
- **Never count a SKIP as caught.** If a mutant's anchor string is not in the file, report
  MISSED and re-anchor it; a refactor that moves the line silently disables the mutant.

## Aim each mutant at the branch it is supposed to cover

- One mutant per changed behaviour, pointed at the test that asserts *that* branch. A mutant
  pointed at the old test id cannot catch a new path: after adding an exception-path test, the
  mutant aimed at the empty-value test still passed and looked like missing coverage.
- Model in the double every primitive the fix relies on. If the fix is a lock, the double needs
  both halves: an insert with `resolution=ignore-duplicates` must return `[]` on conflict, and
  a conditional `UPDATE … WHERE status='ERROR'` must match exactly once.
- For a predicate over a small grid (rows × positions, count × state), assert the whole grid.
  The cell nobody wrote a test for is the one that ships the bug: `(0 rows, 0 positions)` read
  as FAIL and `(N rows, N positions)` read as PASS on the same day the grid was "covered".

## Keep the harness out of the repository

Run it from a scratch tree under `~/.hermes/cache/scratch/`, restore each file after its
mutant, and delete the copy when the run ends. A harness left inside the worktree is a stray
file the pre-commit gate will notice.
