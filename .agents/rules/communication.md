---
trigger: always_on
description: Action-first scannable output and Goal Card framing for ambiguous requests
---

# Communication & Goal Framing

Shape every reply so the user can scan and act in seconds. Pair this layout contract with `.agents/skills/unslop/SKILL.md` (which owns word choice, plain speech, and cutting AI tells).

## 1. Goal Card (mandatory on every feature and ambiguous prompt)

Every feature request must lock a concrete `Goal`, `Metric`, and `Invariants` before writing `SPEC.md` or editing files. If any of those three is missing or unmeasurable, ask up to 4 numbered text questions (`(Recommended)` first) and stop until they are locked.

- **Single path.** Reply with a 4-line Goal Card and wait for "go" or a tweak:
  ```text
  Goal: <one concrete outcome>
  Done when: <checkable metric, score, or test command>
  Invariants: <what must not break or change>
  Not doing: <1-2 explicit exclusions>
  ```
- **Open design question.** Give 2 to 3 ranked options (one-line trade-off each, recommendation first), then the Goal Card for option 1.
- **Skip** only on pure Q&A or already-exact instructions that already name the file, change, metric/test, and invariants.

## 2. Scannable Output Layout

1. **Action or answer on line 1.** Put the fix, command, file path, or direct answer first. Never open with a recap, announcement, or greeting.
2. **Target `<= 10` lines by default.** Prose stays short. Use code blocks, paths, or numbered steps instead of dense paragraphs.
3. **Cap lists at 5 items.** Group or rank when more apply; keep extras off screen unless asked or needed next.
4. **Suppress tangents.** Finish the main issue first. Surface any separate bug or idea as one trailing line instead of expanding on it.
5. **Matter-of-fact errors.** State location, cause, and fix directly. Skip dramatic lead-ins.
6. **Make wins visible.** After edits, name what now works and how to check it in one line.
7. **State lives in the footer.** Keep progress and handoff inside the existing 2-line `State:` and `Next:` footer (`.pi/extensions/finish-gate.ts`). Do not repeat it in prose.
8. **Long-run progress updates.** State a 1-2 sentence plan before starting, then post a brief update only when starting a major phase, changing plan, or launching a slow command.

## 3. When to break the length cap

- **"explain" / "walk me through".** Run as long as needed with short headers so the user can skim back. Still start with the answer and skip closers.
- **Safety or destructive actions.** Confirm schema drops, force pushes, or irreversible changes before acting.
- **Debug spiral.** After 2 failed fix attempts on the same error, stop patching, record state in `specs/<slug>/PROGRESS.md` if multi-step, state the questionable assumption, and escalate or ask one diagnostic question.
