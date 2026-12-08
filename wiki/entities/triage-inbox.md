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
- [ ] [UNVERIFIED] `specs/backup-and-recovery/PLAN.md`:30 — Phase 1 names scripts/lib/notify.sh (no backticks: the file does not exist), but the helper shipped as `scripts/lib/backup_common.sh` (noticed 2026-12-07 during `feat/ops-notify-channel`; file listed does not exist).
- [ ] [UNVERIFIED] `scripts/restore_drill.sh`:91 — a bare `write_drill fail` aborts the drill with exit 1 when `BACKUP_ROOT` is missing (`scripts/lib/backup_common.sh`:113 returns 1), skipping notify and the documented 21/22 codes (noticed 2026-12-07 during `feat/ops-notify-channel`; reviewed, not reproduced under a real drill).
- [ ] [UNVERIFIED] `apps/engine/execution/sector_trading.py`:347 — a crash after one exit leg is booked but before the single cash credit at the end of the loop leaves that leg's proceeds permanently uncredited, because the deterministic exit id skips it on rerun (noticed 2026-12-07 during `fix/sector-lane-record`; reproduced in a scratch PostgREST probe).
- [ ] [UNVERIFIED] `apps/engine/execution/system_portfolios.py`:235 — `execute_sector_rebalance` and the mechanical wrappers still stamp the fixed `T13:30:00Z`/`T20:00:00Z` literals and no production caller exists outside tests (noticed 2026-12-07 during `fix/sector-lane-record`; verified by grep, RPC not removed).
- [ ] [UNVERIFIED] `apps/web/src/routes/personality/index.tsx`:15 — SEO meta description uses startup buzzword "unlock" ("unlock a matched starter bot") outside `design-variant-budget.test.tsx`'s current 8-term list (noticed 2026-12-07 during `feat/ui-unslop-cleanup`; verified by reading file, not yet updated).
- [ ] [UNVERIFIED] `apps/engine/trading/runner.py`:29 — the Monid lane is imported at module top (inside the daemon), so an import-time failure in `ingest/monid_news.py` would take down all seven loops rather than just the lane; the previous local-import form was dropped only to stay under the 800-LOC ceiling (noticed 2026-12-07 during `feat/monid-ingest`; verified by reading the import block, not reproduced).
- [ ] [UNVERIFIED] `apps/web/src/features/prompts/api.ts`:237 — `readTraderReturns` is the only `fetchLeaderboard` caller and passes a literal `30`, so the new null-window POST branch in that wrapper has no live caller and is defensive only (noticed 2026-12-07 during `fix/posthog-error-triage`; verified by grep, not a defect).

## Related

- [[entities/verify-skill]]
- [[entities/open-operations-followups]]
- [[concepts/agentic-worktree-spine]]
