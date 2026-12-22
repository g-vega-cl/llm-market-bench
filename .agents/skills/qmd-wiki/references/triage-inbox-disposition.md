# Disposing the triage inbox

`wiki/entities/triage-inbox.md` is a quarantine queue: `[UNVERIFIED]` observations a cold reviewer
raised during an unrelated branch, one line each, capped at 3 per branch. Its own Rules section
requires a sanity check before entry, a delete-not-strike disposal, and promotion to a spec for
anything that turns out to be real work. Treat the page as a to-do list of *claims to re-verify*,
never as a list of approved tasks.

## Why every entry needs re-verification

An entry was written on an earlier checkout and is only as true as that day's `main`. Between
capture and review the code moves: one entry usually couples two claims that age differently
("the fixed `T13:30:00Z` literal and the dead wrapper" — the literal was deleted by a later RPC
commit, the dead wrapper survived). Verifying the entry as a whole would have discarded the still-live
half and "fixed" the half that was already gone. Split each line into its clauses and give each
its own verdict: **real / partly stale / refuted**.

## Claim class → probe

| Entry claims | Probe |
| --- | --- |
| Formatting/lint breaks the suite | Run the tool over the whole tree, not just the cited files (`ruff format --check .`), and quote the blast radius: "3 of 723 files" turns a scary claim into a one-command fix. |
| A doc names a file that doesn't exist | `ls` the directory the entry points at, then grep the repo for the name. A plan that lists a missing helper (e.g. "notify.sh") when only `backup_common.sh` shipped is a doc edit, not code. |
| "No production caller outside tests" | `grep -rn '<symbol>' --include=*.py apps/ \| grep -v test` and also search migrations, specs, and `.scratch/` audit reports — an earlier audit may have already confirmed the same dead code. Test-only stays test-only until something outside `tests/` calls it *by name*. |
| A fixed literal / constant is still stamped | `git log -S'<literal>' -- <file>` dates the removal, and a source-guard test (`assert literal not in source`) is the standing proof it cannot return. Check both before repeating the claim. |
| A shell helper aborts before its handler | Reproduce without the infrastructure: `bash -c 'set -euo pipefail; source scripts/lib/<lib>.sh; export BACKUP_ROOT=/tmp/missing-$$; <fn> fail "x"; echo REACHED'`. Exit 1 with no `REACHED` proves `set -e` killed the script before the notify / documented exit code. No docker, no DB. |
| A file is over the LOC ceiling | The ratchet lives in `LEGACY_ENGINE_LOC_CAPS` in `apps/engine/tests/test_architecture_fitness.py`; the check is `lines > cap`. A net-zero line swap (delete the module-top import, add the same import inside the function) keeps a capped file legal, so "cannot fix without splitting the module" is usually false. |
| UI copy reads as slop | Read the guard's regex, not the prose about it — the buzzword list in `apps/web/src/test/design-variant-budget.test.tsx` is a fixed alternation, so a word outside it passes CI and still ships. Fix the copy and add the term to the regex in the same change. |
| Defensive branch that only tests reach | Not a defect: the branch exists for a null window the production caller never passes. Delete the entry. |

A `file:line` citation is a hint, not an address — adjacent commits shift it. Re-anchor on the
symbol or the quoted text before concluding the entry is wrong.

## Disposition

1. Group verdicts by risk, not by topic: **real and mechanical** (format, doc path, shell `|| log`
   guard, import placement, copy), **real and needs a design decision** (anything on a money,
   order, or balance path — a crash between a per-leg insert and a single end-of-loop balance
   write strands proceeds, and the repair helper re-stamps PnL only, never cash), **refuted**.
2. Propose one branch for the mechanical batch and name it for the disposition
   (`fix/triage-inbox-dispositions`), per the worktree rule. Park the money-path entry until it has
   its own spec: a queue entry never authorizes a balance-path change.
3. Wait for explicit approval before writing code. Report per item the verdict and the command that
   proved it; the user reads the proof, not the entry.
4. After the fixes land, delete every disposed line (the page says delete, not strike-through) and
   re-read the remaining entries for quotes of the same file or symbol — one fix can invalidate a
   second entry's citation.
5. **Deletion is per branch, and a batch that lands first must not delete another branch's work.**
   The inbox is one file in one branch, so a disposition branch that clears entries whose repairs
   live on unmerged siblings removes the only record of live defects — a cold reviewer reading that
   diff in isolation sees unexplained deletions and blocks it. Until the sibling merges, keep the
   line, drop the `[UNVERIFIED]` tag once reproduced, and write the disposition into its own
   parenthetical (`fix in flight on <branch>`); a refuted entry carries its refuting reason
   (`refuted <date> — <why>; delete at ship`) so the reasoning does not die with the line. Delete
   them in the commit that merges the fix.
6. **State the format rule you used.** If reproduced entries no longer carry `[UNVERIFIED]`, say so
   in the page's Format section in the same edit, or the next reader has to guess which of two
   conventions is current.
