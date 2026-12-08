---
tags: [triage, verification, debt, workflow]
category: entity
---

# Triage Inbox

Quarantine queue for unverified `OUT-OF-SCOPE` observations surfaced by Tier 7 cold reviews during unrelated feature branches (`.agents/skills/verify/SKILL.md`, `.agents/skills/ship/SKILL.md`).

This page is **not** `ROADMAP.md`. `ROADMAP.md` stays product-focused, while this inbox catches pre-existing code or doc suspicions without polluting feature diffs or turning unverified reviewer guesses into roadmap work.

## Rules

1. **Sanity-checked before entry**: Before `/ship` appends an item here, the agent checks the cited `file:line` and QMD once to drop obvious false positives.
2. **Cap 3 per branch**: Keep entries one line each using the format below.
3. **Dispose cleanly**: When a future branch touches the area (or during periodic review), either delete the line as a false alarm, fix it in a dedicated bugfix branch, or promote it to a real spec. Completed or refuted items are deleted rather than struck through.

Format:
`- [ ] [UNVERIFIED] path:line — <1-sentence claim> (noticed <YYYY-MM-DD> during <branch>; <how it was checked or where the fix lives>)`

Drop the `[UNVERIFIED]` tag once the claim has been reproduced or checked at the cited `file:line`. A refuted item is deleted; an entry whose fix is in flight on a named branch keeps its line until that branch lands.

## Pending observations

- [ ] [UNVERIFIED] `apps/engine/execution/sector_exit.py`:86 — the settlement `_open_entries` read has no row-ceiling guard, so a capped PostgREST read there would silently under-report stranded legs (noticed 2026-12-07 during `fix/sector-cash-credit`; same class as the exit-path guard, not reproduced — measured 1866 rows in one response today).
- [ ] `apps/engine/execution/system_portfolios.py`:235 — `execute_system_sector_rebalance` has no production caller outside tests; the fixed `T13:30:00Z`/`T20:00:00Z` literals are gone (RPC delegation), so only the dead-wrapper half stands (noticed 2026-12-07 during `fix/sector-lane-record`; re-checked by grep).

## Related

- [[entities/verify-skill]]
- [[entities/open-operations-followups]]
- [[concepts/agentic-worktree-spine]]
