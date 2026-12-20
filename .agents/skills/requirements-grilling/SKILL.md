---
name: requirements-grilling
description: Use when aligning on a multi-decision task, ambiguous feature, or running-product discrepancy before coding.
---

# Requirements Grilling

Align on behavioral decisions before drafting `SPEC.md` or editing code. Two independent design decisions already warrant alignment (e.g., which execution mechanic, price basis, or history-repair policy).

## Procedure

1. **Explore before asking**: Settle every fact the codebase can answer first. For claims about the **running** product ("I see two X", wrong metric, missing row), probe the deployed DB and served page first (`references/probing-a-running-product.md`).
2. **Lead with facts, order by leverage**: Show 2 lines of verified evidence, then ask the decision that constrains the most downstream choices first (behavior and scoring before plumbing).
3. **Deliver one numbered text list in chat**: Cap at ~10 decisions (4 for routine features via `implement`). Put the `(Recommended)` default first with a one-clause rationale, mark behavioral vs implementation choices, and never hide questions behind a timed picker.
4. **Default every question**: State "reply `defaults` to accept option 1 everywhere" so unanswered low-stakes items do not stall progress.
5. **Lock decisions before coding**: Close with locked decisions and defaults, then wait for explicit go-ahead. Sign-off is per artifact: interview approval unlocks `SPEC.md`; code approval is separate; DDL/migrations are a third explicit gate.
6. **Verify numeric answers by arithmetic**: Convert constraints like "within 60 seconds" into concrete math (`messages * pacing`) when diffing code against locked decisions. Report unchanged answers as "confirmed".

## Worktree & Spec Discipline

- Write code only in `.worktrees/<slug>`, never on a dirty main checkout.
- A fresh worktree lacks `node_modules` and `apps/engine/.env`; run `pnpm install --frozen-lockfile` for web gates and invoke the main checkout's venv interpreter for engine checks (use `scripts/run_spec_in_worktree.py` when an acceptance script needs credentials in-process).
- Mirror the `<= 60`-line `specs/<slug>/SPEC.md` skeleton from `.agents/skills/implement/SKILL.md`: Objective, Simplest Acceptable Version, Non-goals, Acceptance Criteria (`WHEN ... THE SYSTEM SHALL ...`), Permitted Paths, Forbidden Red-Line Paths, Verification Commands.
- When changing behavior away from `SPEC.md`, amend the contract lines in the same change so the Tier 7 cold reviewer checks reality, not stale prose.

## Presenting Plans & Reviewing High-Stakes Designs

- Lead with the failure each item prevents in plain user terms, rank items by damage, and flag hygiene items that can be cut.
- When reviewing an expensive plan, assign independent axes: executable SQL/state-machine probe, internal consistency, deployment mechanics, and QMD/wiki contradiction check. Require execution, not prose reading.

## Recurring Traps

- **Duplicate entity ("I see two X")**: Check DB rows (including legacy/archived IDs) and hydrated UI states before calling it a UI bug (`references/probing-a-running-product.md`).
- **Window/metric mismatch**: Verify RPC anchors against live data before quoting mock numbers (`1D` close-vs-open vs `p_time_window_days := 1` prev-close).
- **Population & score definitions**: Enumerate matching rows and candidate gates with live counts; never invent thresholds behind the word "score".
- **Unwords/mockups delivered silently**: Restate structure + house tokens + deviations list and re-measure printed numbers against live data before layout work.
- **No banned UI patterns**: Never propose floating tooltips, popovers, modals, or accordions (`.agents/rules/design-spec.md`).
- **Review request != edit request**: "Check the plan" authorizes analysis/SPEC only, never code edits.
- **Revert != veto of capability**: State what capability already lives elsewhere or replaces a hack before recommending removal.
- **Docs are part of done**: Reconcile contradicted wiki pages and run `apps/engine/wiki_lint.py` before shipping.

## Related

- `references/probing-a-running-product.md` — read-only DB and live-page probes for duplicate-entity and discrepancy claims.
- `.agents/skills/grill-me/SKILL.md` — repo manual-only `/grill-me` skill.
- `autoresearch-loop-audit` — read-only audit that feeds alignment interviews.
