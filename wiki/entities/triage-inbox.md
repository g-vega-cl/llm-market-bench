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
`- [ ] [UNVERIFIED] path:line — <1-sentence claim> (noticed <YYYY-MM-DD> during <branch>; not yet reproduced)`

## Pending observations

- [ ] [UNVERIFIED] `apps/engine/tests/test_backup_script.py`:1 — `test_backup_script.py`, `test_backup_workflow.py`, and `test_operator_docs.py` fail `ruff format --check` on `main`, blocking full `verify.sh --fast` (noticed 2026-12-06 during `feat/agent-contract`; reproduced in `verify.sh --fast`).
- [ ] [UNVERIFIED] `wiki/concepts/staff-engineer-verification.md`:21 — `Triage Loop` still describes routing counterfactual choices and structural critiques through `[[concepts/grill-me]]` instead of the new 3-class `BLOCKING`-only triage rule (noticed 2026-12-06 during `feat/agent-contract`; not yet updated).

## Related

- [[entities/verify-skill]]
- [[entities/open-operations-followups]]
- [[concepts/agentic-worktree-spine]]
