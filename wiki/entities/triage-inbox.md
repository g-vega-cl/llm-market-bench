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

- [ ] `apps/engine/execution/system_portfolios.py`:235 — `execute_system_sector_rebalance` has no production caller outside tests; the fixed `T13:30:00Z`/`T20:00:00Z` literals are gone (RPC delegation), so only the dead-wrapper half stands (noticed 2026-12-07 during `fix/sector-lane-record`; re-checked by grep).
- [ ] [UNVERIFIED] `apps/engine/ingest/monid_news.py`:249 — `run_endpoint` raises for any non-`COMPLETED` status before `assert_free`, so a FAILED/BLOCKED body that was billed never reaches the price check; the ordering is deliberate (a 429 body carries no price) but the billed-failure gap is unmeasured (noticed 2026-12-08 during `feat/monid-yield`; pre-existing, not reproduced).
- [ ] [UNVERIFIED] `apps/engine/ingest/monid_news.py`:663 — a spend halt returns before `prune()`, so an uncleared halt also stops the 90-day `monid_fetch_ledger` prune; the side effect is undocumented (noticed 2026-12-08 during `feat/monid-yield`; read from the code, not observed).

- [ ] [UNVERIFIED] `apps/engine/tests/test_no_local_supabase_drift.py`:52 — the drift scan covers only `apps/engine/` and `tests/`, so `specs/**/*.py` can hard-index retired `SUPABASE_*` names and pass every gate until the script is actually run; ruff/biome/pre-commit also skip `specs/` (noticed 2026-12-08 during `fix/specs-archive-db-env`; guardrail widening was considered and declined, not measured).
- [ ] [UNVERIFIED] `specs/daily-spy-session/verify_close.py`:141 — both scripts in that directory fail `ruff format --check` on `main` (long f-string splits), a pre-existing condition outside the region that branch edited (noticed 2026-12-08 during `fix/specs-archive-db-env`; reproduced with `ruff format --check`, left untouched to keep the diff scoped).
- [ ] [UNVERIFIED] `apps/engine/audit/portfolio_auditor.py`:359 — `wiki/entities/portfolio-auditor.md` and `wiki/concepts/system-portfolios.md` say `audit-portfolios --fix` liquidates stale picks legs, but `_audit_picks_portfolios` only appends to `flagged` and the CLI has no `--fix` (noticed 2026-12-09 during `fix/picks-prior-leg-settlement`; read from the code while fixing the freeze that page describes, not reproduced — the lane now heals on its own entry/exit path instead).
- [ ] [UNVERIFIED] `db/migrations/20260120000000_create_portfolio_performance_table.sql`:4 — the migration declares `portfolio_id ... ON DELETE CASCADE`, but deleting 12 portfolio rows against the live DB returned 200 and left all 348 child `portfolio_performance` rows behind, so the live constraint does not cascade; `apps/engine/core/audit/checks.py` has orphan checks for `trades` and `portfolio_positions` but none for `portfolio_performance`, so the residue is invisible (noticed 2026-12-09 during `feat/archive-flat-books`; observed, then deleted explicitly — the constraint itself was not inspected with `pg_constraint`).
- [ ] [UNVERIFIED] `specs/trade-broadcast/SPEC.md`:236 — still names `20261205150000_trade_broadcast_live_window.sql` as the current enqueue guard; `20261209190000_archive_three_superseded_agent_books.sql` now redefines it, so the reference points at the previous revision (noticed 2026-12-09 during `feat/archive-flat-books`; read from the file, left out of that branch's diff to keep it scoped).
- [ ] [UNVERIFIED] `apps/engine/tests/test_trade_broadcast_scope.py`:47 — `test_migrations_exist_and_sort_last` checks `paths[1:]` against the expected tail, so the first expected filename is never asserted to exist (pre-existing; noticed 2026-12-09 during `feat/archive-flat-books`, not reproduced).
- [ ] [UNVERIFIED] `apps/engine/execution/portfolio.py`:402 — `Portfolio.execute_trade` sends `p_reason` but never `p_reasoning_trace`, so every non-intraday book stores the short rationale and no model trace even though the RPC accepts one since `20261126150000` (noticed 2026-12-09 during `fix/rpc-trace`; read from the call site, not reproduced).
- [ ] [UNVERIFIED] `public.trades.reasoning_trace` — a plain `text` column with no length cap or retention, and the intraday lane now writes full model chains of thought into it (noticed 2026-12-09 during `fix/rpc-trace`; schema read only, no growth measured).
- [ ] [UNVERIFIED] `db/migrations/20260618000000_create_llm_leaderboard_rpc.sql`:47 — the verifier approval-rate status list predates `REJECTED_POSITION_CAP`, so cap rejections land in neither numerator nor a named bucket and the leaderboard under-reports approval rate (noticed 2026-12-09 during `feat/sizing-cap-tool-parity`; list read from the migration, not reproduced — red-line path, needs its own branch).
- [ ] [UNVERIFIED] `apps/engine/tools/portfolio.py`:29 — `execute_buy_quantity_tool` has no per-position weight ceiling, so the number it returns can exceed what execution may now buy; engine-side clamping means the tool can only over-promise, never over-spend (noticed 2026-12-09 during `feat/sizing-cap-tool-parity`; read from the tool body, not reproduced).
- [ ] [UNVERIFIED] `apps/engine/pipeline/decision_processor.py`:85 — the MiniMax SELL path passes `is_sell_tool_used=True` unconditionally, so its sell-tool guardrail is bypassed by construction (noticed 2026-12-09 during `feat/sizing-cap-tool-parity`; read from the call site, not reproduced).
- [ ] [UNVERIFIED] `apps/engine/recipes/receipt_flatten.py`:3 — the flatten window is documented as running after the last exit family, but the daily picks close now submits its one-share receipts at 15:57-16:00, inside `[close-150s, close)` and on the same symbols; a receipt still open at a flatten tick would be cancelled by `_cancel_open_orders_for_symbol`, and only `ERROR` receipts retry, so that leg could keep a `CANCELED` receipt while the ledger reports success (noticed 2026-12-09 during `feat/picks-preclose-receipts`; read from both loops, not reproduced — market orders fill in ~1 s).
- [ ] [UNVERIFIED] `apps/engine/execution/stock_picks_trading.py`:530 — the exit's "already exited for this session" resume guard keys on `executed_at == exit_ts`, and the live stamp became the per-second run instant, so the query can now only match rows written in the same second; the dedupe rests entirely on the entry's `realized_pnl` stamp (noticed 2026-12-09 during `feat/picks-preclose-receipts`; no double-write reproduced, cold reviewer and round-2 review agree).
- [ ] [UNVERIFIED] `apps/engine/scripts/update_prices.py`:126 — the picks exit window is clock-fixed at 15:57-16:00 ET, so a 13:00 early close never reaches it (`_is_hooks_window` stops at close+5 min) and the picks legs are settled at the next open instead; the same was true of the old 16:00-16:05 window (noticed 2026-12-09 during `feat/picks-preclose-receipts`; pre-existing, read from the code).
- [ ] [UNVERIFIED] `apps/engine/recipes/starter_templates.py`:39 — `.order("name", ascending=True)` raises `TypeError: BaseSelectRequestBuilder.order() got an unexpected keyword argument 'ascending'` on every `recipe-worker` start, so starter templates never seed when the table is empty; the worker logs "Failed seeding starter recipes during worker startup; continuing loop" and trades on (noticed 2026-12-09 during `feat/triage-cron-findings`; read from the container traceback at boot, not reproduced locally — the installed postgrest version takes `desc=`).
- [ ] [UNVERIFIED] the out-of-repo `trade_watch.py` helper behind the daily close report (lines ~147-159) — its "N leg(s) written NO_MIRROR" and "N trade(s) still have no broker status after 10m" alerts carry no time bound, so the report quotes cumulative history (33 and 190) instead of the session's activity; the archive DB holds 58 null-status rows in the last 30 days, all November plus one on 2026-12-04 (noticed 2026-12-09 during `feat/triage-cron-findings`; measured with a PostgREST query over `trades`).
- [ ] [UNVERIFIED] `apps/engine/execution/picks_settlement.py`:33 — `STUCK_LANE_TITLE = "Picks lane blocked by stranded legs"` has **never** written a `system_audits` row (the table's newest row is `2026-12-05T02:45Z`, and no row carries that title), so the picks alert path has no exercised history; "nothing to report" is indistinguishable from "writer never ran" (noticed 2026-12-09 during `feat/inbox-picks-trace`; measured with a PostgREST read over `system_audits` — the books were flat that day, so a silent alert may be correct).
- [ ] [UNVERIFIED] `apps/engine/scripts/update_prices.py` `_run_picks_portfolio_hook` — the picks close leaves its only trace on the container's stdout: the instance that ran the 15:57-16:00 hook was recreated at `2026-12-10T00:10:55Z`, taking its log with it, so a post-deploy audit cannot prove the hook ran, and the ledger rows carry a fixed `16:00:00` ET stamp that names the session but not the wall clock (noticed 2026-12-09 during `feat/inbox-picks-trace`; observed from an empty `docker logs` sweep across every miniPC container).

## Related

- [[entities/verify-skill]]
- [[entities/open-operations-followups]]
- [[concepts/agentic-worktree-spine]]
