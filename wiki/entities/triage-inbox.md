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
- [ ] [UNVERIFIED] `apps/engine/ingest/monid_news.py`:249 — `run_endpoint` raises for any non-`COMPLETED` status before `assert_free`, so a FAILED/BLOCKED body that was billed never reaches the price check; the ordering is deliberate (a 429 body carries no price) but the billed-failure gap is unmeasured (noticed 2026-12-08 during `feat/monid-yield`; pre-existing, not reproduced).
- [ ] [UNVERIFIED] `apps/engine/ingest/monid_news.py`:663 — a spend halt returns before `prune()`, so an uncleared halt also stops the 90-day `monid_fetch_ledger` prune; the side effect is undocumented (noticed 2026-12-08 during `feat/monid-yield`; read from the code, not observed).

- [ ] [UNVERIFIED] `apps/engine/tests/test_no_local_supabase_drift.py`:52 — the drift scan covers only `apps/engine/` and `tests/`, so `specs/**/*.py` can hard-index retired `SUPABASE_*` names and pass every gate until the script is actually run; ruff/biome/pre-commit also skip `specs/` (noticed 2026-12-08 during `fix/specs-archive-db-env`; guardrail widening was considered and declined, not measured).
- [ ] [UNVERIFIED] `specs/daily-spy-session/verify_close.py`:141 — both scripts in that directory fail `ruff format --check` on `main` (long f-string splits), a pre-existing condition outside the region that branch edited (noticed 2026-12-08 during `fix/specs-archive-db-env`; reproduced with `ruff format --check`, left untouched to keep the diff scoped).
- [ ] [UNVERIFIED] `apps/engine/audit/portfolio_auditor.py`:359 — `wiki/entities/portfolio-auditor.md` and `wiki/concepts/system-portfolios.md` say `audit-portfolios --fix` liquidates stale picks legs, but `_audit_picks_portfolios` only appends to `flagged` and the CLI has no `--fix` (noticed 2026-12-09 during `fix/picks-prior-leg-settlement`; read from the code while fixing the freeze that page describes, not reproduced — the lane now heals on its own entry/exit path instead).

## Related

- [[entities/verify-skill]]
- [[entities/open-operations-followups]]
- [[concepts/agentic-worktree-spine]]
