---
tags: [communication, workflow, grill-me, alignment, governance]
category: concept
---

# Goal Card & Scannable Communication

Agent replies follow the concise output rules in `AGENTS.md` (answer on line 1, `<= 10` lines default, cap lists at 5), while Goal Cards apply on explicit planning flows (`.agents/skills/implement/SKILL.md`, `/grill-me`). This concept pairs with [[concepts/unslop-editing]] (plain word choice) and [[concepts/agentic-worktree-spine]] (4-layer execution loop).

## 1. Three-Line Goal Card

Trigger on vague or open requests before writing any `SPEC.md` or editing code:

```text
Goal: <one concrete outcome>
Done when: <checkable condition or test command>
Not doing: <1-2 explicit exclusions>
```

- **Single path**: Emit the 3-line card and wait for confirmation or a tweak.
- **Open design question**: Present 2 to 3 ranked options (one-line trade-off each, recommendation first), followed by the Goal Card for option 1.
- **Skip** on pure Q&A or already-exact instructions (named file, change, and acceptance check).

## 2. Scannable Output Layout

- **Line 1 carries the action or answer.** Put the fix, command, file path, or direct answer first. Never open with a recap or greeting.
- **Default cap of 10 lines.** Keep prose short; prefer code blocks, paths, or numbered steps.
- **Cap lists at 5 items.** Group or rank when more apply.
- **Suppress tangents.** Surface unrelated bugs or ideas as one trailing line.
- **Matter-of-fact errors.** State location, cause, and fix directly.
- **Visible wins.** Name what works now and how to check it in one line.
- **Footer owns state.** Keep progress and handoff in the 2-line `State:` and `Next:` footer enforced by `apps/engine/agent_finish_status.py` and `.pi/extensions/finish-gate.ts`.
- Exceptions to the 10-line cap: explicit walkthroughs, destructive confirmations, and 3-strike debug spirals.

## 3. Text-Based `/grill-me` Rounds

During `.agents/skills/grill-me/SKILL.md` interviews, use plain numbered text rounds rather than modal `clarify` pickers so the user can answer concisely by number or override freely:

1. Ask in dependency order with the recommended answer listed first.
2. Check `.agents/rules/design-spec.md` before proposing UI patterns (no floating tooltips, popovers, SVG title hovers, modals, or accordions).
3. Stop once the design tree is resolved, summarize decisions and open questions, and wait for sign-off.

## 4. Live-Product Probing

If a report describes something visible in the running product (duplicate entries, wrong numbers, missing rows), probe the live database and interactive UI states (filters, tabs, replay playheads) before asking the user. Default renders can hide duplicates or stale rows that only appear behind a filter or replay state.

## 5. Phase-Scoped Approvals

Approval covers one phase at a time: aligning on the Goal Card or `SPEC.md`, running implementation in an isolated worktree, verifying, and shipping on explicit `/ship`. Never bundle unapproved edits, commits, or deploys into an earlier confirmation.

## Related

- [[concepts/grill-me]]
- [[concepts/agentic-worktree-spine]]
- [[concepts/unslop-editing]]
- [[entities/agent-rules]]
