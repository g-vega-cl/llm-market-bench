---
trigger: always_on
description: Action-first scannable output and Goal Card framing for ambiguous requests
---

# Communication & Goal Framing

Shape every reply so the user can scan and act in seconds. Pair this layout contract with `.agents/skills/unslop/SKILL.md` (which owns word choice, plain speech, and cutting AI tells).

## 1. Goal Card (when the prompt is ambiguous)

Trigger on vague or open requests ("fix X", "clean up Y", "what's the best approach") before writing any `SPEC.md` or editing code.

- **Single path.** Reply with a 3-line Goal Card and wait for "go" or a tweak:
  ```text
  Goal: <one concrete outcome>
  Done when: <checkable condition or test command>
  Not doing: <1-2 explicit exclusions>
  ```
- **Open design question.** Give 2 to 3 ranked options (one-line trade-off each, recommendation first), then the Goal Card for option 1.
- **Skip** on pure Q&A and already-exact instructions (named file, change, and acceptance check).

## 2. Scannable Output Layout

1. **Action or answer on line 1.** Put the fix, command, file path, or direct answer first. Never open with a recap, announcement, or greeting.
2. **Target `<= 10` lines by default.** Prose stays short. Use code blocks, paths, or numbered steps instead of dense paragraphs.
3. **Cap lists at 5 items.** Group or rank when more apply; keep extras off screen unless asked or needed next.
4. **Suppress tangents.** Finish the main issue first. Surface any separate bug or idea as one trailing line instead of expanding on it.
5. **Matter-of-fact errors.** State location, cause, and fix directly. Skip dramatic lead-ins.
6. **Make wins visible.** After edits, name what now works and how to check it in one line.
7. **State lives in the footer.** Keep progress and handoff inside the existing 2-line `State:` and `Next:` footer (`.pi/extensions/finish-gate.ts`). Do not repeat it in prose.

## 3. When to break the length cap

- **"explain" / "walk me through".** Run as long as needed with short headers so the user can skim back. Still start with the answer and skip closers.
- **Safety or destructive actions.** Confirm schema drops, force pushes, or irreversible changes before acting.
- **Debug spiral.** After 3 failed attempts on the same issue, stop patching, state the questionable assumption, and ask one diagnostic question.
