# Hide Archived Portfolios From Every Live Surface

## Objective
Treat archived portfolios as "as good as deleted" on every live surface — hidden from the
Trust Audits table, its category filters and counts, the 180D arena eligibility/history, the
receipts strip and the strategy-trust writer — while keeping their source rows and the
`/retired-agents` + `/portfolios/<archived-id>` pages intact for auditing. This fixes the live
duplicate the user saw: the Trust Audits table and arena replay still render archived DeepSeek
books (`deepseek-v4-flash` as `38f1d477`, two `sys-*-deepseek-v4-flash` books) next to the live
`DeepSeek (flash)` portfolio.

## Prior Art (QMD)
- `wiki/entities/leaderboard.md` — population rules (the leaderboard RPCs exclude
  `ARCHIVED_PORTFOLIO_OWNER_IDS`; web `isActiveOwnerId` paths, `update_prices.py`, the
  trade-broadcast and anchor migrations also exclude it).
- `wiki/entities/strategy-trust.md` — trust engine, writing `portfolio_trust_audits` and
  `portfolio_trust_audit_history`.
- `wiki/concepts/system-portfolios.md` — archived-portfolio doctrine (rows kept, never deleted).
- `wiki/concepts/model-registry.md` — legacy model labels (`model-aliases.ts`).

## Verified Facts (measured 2026-12-14, live DB + benchify.dev)
- 43 portfolios: 11 in `ARCHIVED_PORTFOLIO_OWNER_IDS` (`packages/config/models.json:35-47`),
  32 active = 5 LLM + 25 `sys-*` + `live-spy-trader` + `lin-renko-agent-deepseek-flash`.
- `portfolio_trust_audits`: 43 rows (11 archived), all `computed_at = 2026-12-14T21:53:43Z`.
  `/` renders all 43; the `LLMs` tab has 15 rows = the 5 `MODELS` labels + `Live Spy Trader`
  + 9 rows with 8-char UUID names (8 missing-meta archived books + `lin-renko`), because
  `PortfolioTrustAuditsTable.tsx:157` passes `lbRow?.model_name ?? audit.portfolio_id` (those 9
  have no `lbRow`, so a UUID reaches `getModelDisplayInfo`, which fails `isSystemPortfolio` →
  `LLM`) and names the row `portfolio_id.slice(0, 8)` (`:160`).
- `portfolio_trust_audit_history`: 1,773 rows / 80 sessions (2026-08-21 → 2026-12-14); 582 rows
  belong to archived ids; **61/80 sessions have ≥1 archived book in the top 5**
  (`sys-daily-spy-close-MiniMax-M3` 61, `sys-daily-spy-MiniMax-M3` 53,
  `sys-daily-spy-deepseek-v4-flash` 45, `sys-daily-spy-close-deepseek-v4-flash` 25);
  2026-08-21 has only 4 rows, all archived (ranks 1-4; no active fifth — earliest active
  performance is 2026-08-24). `isArenaEligible` (`arena-timeline.ts:102-111`;
  `filterArenaEligibleAudits` `:113-117`) never checks archived: 9/43 clear the Arena bar and
  **3 of the 9 are archived** (both DeepSeek v4 sys books + `sys-daily-spy-close-MiniMax-M3`).
  The gate bar prints `0/43 PROMOTED · 9/43 cleared Arena bar` (`ArenaChartPanel.tsx:85-88`),
  `auditedCount` is `Object.keys(trustAudits).length` (`:226`) and the copy says
  `All 43 audited portfolios remain in the table below.` (`:253-257`).
- Engine writer: `_load_trust_inputs` (`strategy_trust.py:511-565`) reads `portfolios.id, owner_id`
  and only skips trade-less portfolios (`:553-554`); all 11 archived books have trades, so
  `run_strategy_trust_audit` (`:576-593`) and `backfill_trust_history` (`:596-615`) recompute and
  upsert archived rows.
- `scripts/update_prices.py:200-214` already skips archived marks; all 11 archived books are flat
  (0 open positions) and have no trade after 2026-12-09 (three LLM books: six closing fills at
  17:34Z; sys books last traded 2026-11-17/18, one 2026-10-26).
- `/retired-agents` (`routes/retired-agents.tsx:10`) lists 12 rows via `!p.is_active`, also
  `lin-renko-agent-deepseek-flash` (last trade 2026-11-24) — pre-existing (`isActiveOwnerId` is
  false for it), out of scope; it stays `System` in the trust table.

## Decisions (grill-me rounds, 2026-12-14)
1. Archived = hidden from every live surface: trust table + category filters + counts, gate bar
   and receipts strip, arena eligibility/history, engine trust writer. **Keep**
   `/retired-agents` and `/portfolios/<archived-id>` reachable for auditing. All source rows stay
   (`portfolios`, `trades`, `portfolio_performance`, `portfolio_trust_audits` — the 11 archived
   audit rows stay frozen). The **derived** `portfolio_trust_audit_history` snapshots of archived
   owners (582 rows) are deleted and never regenerated — they are recomputed from the cohort, and
   leaving them keeps archived books in the arena top-5 replay. No trades/writes for archived
   owners.
2. Do not merge or touch the existing old/new pairs (`deepseek-v4-flash` → `deepseek-flash`,
   `gpt-5.6-luna` → `gpt-6-luna`, `MiniMax-M3` → `MiniMax-M3.1-Flash`). Version-free continuous
   portfolios and per-trade version stamps are Spec 2 (not here).
3. No change to `packages/config/models.json`, the leaderboard RPCs (they already exclude
   archived: 5 LLM / 25 System) or live display labels (`DeepSeek (flash)` stays; one DeepSeek row).
4. Category comes from `portfolios.owner_id`: only the 5 web `MODELS` values (namespace-stripped,
   case-insensitive) are `LLM`; every other active portfolio is `System` (`live-spy-trader`,
   `lin-renko-agent-deepseek-flash`). Row names come from the owner (`getModelDisplayInfo` /
   `portfolioLabel`), never `portfolio_id.slice(0, 8)`. (Spec 2 later switches this source set to
   the slot ids in `PORTFOLIO_MODELS`.) The active trust table then has 32 rows
   (5 LLM / 27 System) vs the leaderboard RPC's 30 (2 non-LLM active books are not on the
   leaderboard RPC population — accepted, pre-existing; `lin-renko` also appears on
   `/retired-agents` — logged as `[UNVERIFIED]` triage drift, not fixed here).
5. Archived portfolios leave the trust cohort entirely (`_load_trust_inputs`): `q_bh` / `p_holm`
   are recomputed over the active set — 32 books for the latest audit, point-in-time active cohort
   for historical sessions (1..32 rows/session) — and archived `portfolio_trust_audits` rows stay
   frozen (last computed values, `cohort_size = 43` as of 2026-12-14) for auditing. Confirmed
   2026-12-14: "drop them, they are inert, not worth keeping" (the pre-change engine kept retired
   books in the cohort for survivorship bias).

## Simplest Acceptable Version
1. `fetch-trust-audits.ts`: make `fetchTrustAudits()` return only audits whose portfolio owner is
   not archived (fetch `portfolios(id, owner_id)` alongside `portfolio_trust_audits`, or embed
   `portfolios(owner_id)`); export pure `filterOutArchivedAudits(audits, ownerById)`; if the owner
   lookup fails, return `{}` (same fail-closed path as a fetch error). This one choke point feeds
   `routes/index.tsx` (table, significance banner, receipts strip) and `fetchArenaPayload`.
2. `fetch-arena-data.ts`:
   - fetch owners for **all** audit ids (not eligible-only) and do it before the
     `eligibleIds.length === 0` early return, so `arenaPayload.portfolios` meta covers all 32
     active rows; build `category_label` / `entity_type` via `isLlmOwnerId(owner_id)` in both
     loops of `buildPortfolioMeta` and in `buildFallbackArenaPayload` (shared `buildMeta`).
   - defensively drop archived ids inside `fetchArenaPayload` from eligible ids,
     `payload.portfolios`, `dailyTop5`, `excessSeries` and `trades`; restrict `fetchTrustHistoryRows`
     rows to active portfolio ids in both branches (including the `hasAuditGate=false` fallback
     `.lte('trust_rank', 5)`).
3. `PortfolioTrustAuditsTable.tsx`: classify from the owner via `isLlmOwnerId` (meta.owner_id /
   lookup map) rather than trusting `meta.category_label`; name from the owner label; defensively
   drop archived rows; counts derive from the filtered rows; never fall back to
   `portfolio_id.slice(0, 8)`.
4. `isLlmOwnerId(owner)` (new, `apps/web/src/config/models.ts` or leaderboard lib): strip a
   namespace prefix (`google/`), lowercase, compare against `Object.values(MODELS)` only — not
   `getActiveOwnerIds()` (which also yields `live-spy-trader`, `~typesafe/jev-latest`,
   `gemini-embedding-001`). Keep `legacyModelLabel` for archived-detail/audit pages.
5. Engine `strategy_trust.py`: `_load_trust_inputs` skips `is_archived_portfolio(owner_id)`;
   `backfill_trust_history` (or `_upsert_history_chunks`) deletes history rows whose portfolio is
   archived before upserting (idempotent, covers future archives).
6. New migration `db/migrations/20261215120000_purge_archived_trust_history.sql`: delete from
   `portfolio_trust_audit_history` where `portfolio_id in (select id from portfolios where
   owner_id in (<11 inlined ids>))`; inline the list between markers `purge_list_begin/end`.
   Scope `test_trade_broadcast_scope.py::archived_array_sql` to migrations that also mention
   `enqueue_trade_broadcasts` (it was already hijacked by the anchor migration's
   `anchor_archived_owner_ids_begin`).

## Acceptance Criteria
- WHEN `/` renders, THE SYSTEM SHALL show 32 trust-audit rows — `LLMs` = exactly the 5 `MODELS`
  owners, `System` = the other 27 — with gate bar `0/32 PROMOTED · 6/32 cleared Arena bar`,
  copy `All 32 audited portfolios remain in the table below.`, and receipts strip `32 audited`.
- WHEN the Trust Audits table renders a row whose owner is not one of the 5 `MODELS`, THE SYSTEM
  SHALL label it `System` (namespace- and case-insensitive owner match); no row name SHALL be a
  bare 8-char `portfolio_id` slice.
- WHEN `fetchTrustAudits()` runs, THE SYSTEM SHALL return only non-archived audits (owner lookup
  failure → `{}`); the route loader test SHALL show the loader handing `LeaderboardPage` 32 rows.
- WHEN `fetchArenaPayload` runs, THE SYSTEM SHALL exclude archived owners from eligible ids, the
  top-5 union, excess curves, legend and trade receipts; `payload.portfolios` SHALL cover all 32
  active ids (including the empty-eligible early return); no archived portfolio id in
  `dailyTop5` / `excessSeries` / `trades`, even when `hasAuditGate=false`.
- WHEN `run_strategy_trust_audit` or `backfill_trust_history` runs, THE SYSTEM SHALL evaluate and
  write only non-archived owners; after the backfill `portfolio_trust_audit_history` SHALL hold
  zero archived rows and dense `trust_rank` 1..N per session (expect ~79 sessions / 1,191 rows:
  2026-08-21, which had only archived rows, drops out unless price data predates 2026-08-24 —
  verify the session count before/after).
- WHEN `/retired-agents` or `/portfolios/<archived-id>` is visited, THE SYSTEM SHALL still render
  the archived portfolio and its frozen rows; source tables (`portfolios`, `trades`,
  `portfolio_performance`, `portfolio_trust_audits`) SHALL keep 43 portfolios / 43 audit rows.
- WHEN the repo tests run, THE SYSTEM SHALL assert (a) the purge migration targets only
  `portfolio_trust_audit_history` via a join on `portfolios.owner_id`, deletes from none of the 4
  source tables, and inlines exactly `ARCHIVED_PORTFOLIO_OWNER_IDS`; (b) applying it twice on a
  throwaway PG16 leaves active history rows untouched and archived ones at 0.

## Red Tests (must fail before code)
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.test.tsx::hides an archived owner's row and classes non-MODELS owners as System` (add a no-meta row, gate counts, and `lin-renko` / `live-spy-trader` / legacy `gpt-5.6-luna` → System)
- `apps/web/src/features/leaderboard/api/fetch-trust-audits.test.ts::fetchTrustAudits drops archived owners via owner lookup`, `::owner lookup failure returns empty` (new file)
- `apps/web/src/routes/-index.test.tsx::loader passes 32 audits to LeaderboardPage` (new file, mocks `createServerFn` like `routes/market-overview/-index.test.tsx`)
- `apps/web/src/features/leaderboard/api/fetch-arena-data.test.ts` / `fetch-arena-data.archived.test.ts` (split to stay under the 800 LOC ceiling) `::archived owner is not eligible and absent from history top-5`; `::meta covers all 32 active ids and no archived id in meta/top5/excess/trades`; `::empty-eligible early return keeps full meta`; `::filters archived rows in the degraded no-audit fallback (hasAuditGate=false)`; `::fails closed when the owner lookup fails`
- `apps/web/src/config/models.test.ts::isLlmOwnerId strips namespaces, lowercases, only 5 MODELS`
- `apps/web/src/features/leaderboard/lib/model-helper.test.ts` unchanged expectations + System labels for the two non-LLM active owners
- `apps/engine/audit/test_strategy_trust.py::test_load_trust_inputs_excludes_archived_owner`, `::test_backfill_trust_history_skips_archived_owner`, `::test_run_audit_upsert_excludes_archived` (assert the upsert payloads, not just the return)
- `apps/engine/tests/test_archived_portfolios.py::test_purge_migration_deletes_only_archived_history_rows` (static: table, join, source-table exclusion, markers `purge_list_begin/end`, explicit filename — not `sorted(glob)[-1]`; drift guard still resolves to the outbox migration)
- `scripts/test_purge_archived_trust_history.sh` + `db/tests/012_purge_archived_trust_history.sql` (behaviour on throwaway PG16: seed active+archived portfolios, audits, history; apply migration twice; assert counts; modelled on `scripts/test_trade_broadcast.sh`)

## Non-Goals
- No version-free rename, no `trades.model_version` / epoch table, no `sys-*` renames (Spec 2).
- No statistical-math or threshold change beyond the cohort membership in Decision 5.
- No leaderboard RPC / `packages/config` / `ARCHIVED_PORTFOLIO_OWNER_IDS` / `/retired-agents` /
  archived-detail changes; no fix for `lin-renko` on `/retired-agents` (log `[UNVERIFIED]` to
  `wiki/entities/triage-inbox.md` on /ship).
- No deletion of rows from `portfolios`, `trades`, `portfolio_performance`,
  `portfolio_trust_audits`; no backfill of archived equity/trades. Deleting the derived archived
  `portfolio_trust_audit_history` rows is the one explicit exception (Decision 1).

## Permitted Paths
- `specs/archived-hidden-from-live-surfaces/{SPEC.md,RESEARCH.md}`
- `apps/web/src/routes/index.tsx`, `apps/web/src/routes/-index.test.tsx`,
  `apps/web/src/config/models.ts`, `apps/web/src/config/models.test.ts`
- `apps/web/src/features/leaderboard/**`
- `apps/engine/audit/strategy_trust.py`, `apps/engine/audit/test_strategy_trust.py`
- `apps/engine/tests/test_archived_portfolios.py`, `apps/engine/tests/test_trade_broadcast_scope.py`
- `db/migrations/20261215120000_purge_archived_trust_history.sql`
- `db/tests/012_purge_archived_trust_history.sql`,
  `scripts/test_purge_archived_trust_history.sh`
- `docs/benchify-overview.md`, `wiki/entities/leaderboard.md`, `wiki/entities/strategy-trust.md`,
  `wiki/concepts/system-portfolios.md`, `wiki/entities/triage-inbox.md`

## Forbidden Red-Line Paths
- `apps/engine/execution/**`, `apps/engine/trading/**`, `packages/config/**`
- `apps/engine/gate_policies.py`, `apps/engine/agent_pre_tool_gate.py`, `.agents/**`,
  `.husky/**`, `.github/workflows/**`
- Every existing migration (`db/migrations/202612*.sql` except the new purge file). The new
  migration is itself Red-Line protected by `gate_policies.py:47` (migration regex): local verify
  needs `ALLOW_REDLINE_EDIT=1`, and PR CI (`ci.yml:39-49`) needs the `allow-redline-edit` label.

## Verification Commands
- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `cd apps/web && pnpm test --maxWorkers=4 --coverage`
- `cd apps/engine && ./.venv/bin/python3 -m pytest audit/test_strategy_trust.py tests/test_archived_portfolios.py tests/test_trade_broadcast_scope.py tests/test_migration_sql_contracts.py tests/test_migration_grants.py -q`
- `bash scripts/test_purge_archived_trust_history.sh`
- `./apps/engine/.venv/bin/ruff check apps/engine/ && ./apps/engine/.venv/bin/ruff format --check apps/engine/`
- `./.agents/skills/verify/scripts/verify.sh` (`ALLOW_REDLINE_EDIT=1` for the migration)
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
- After apply (SQL): archived `portfolio_trust_audit_history` rows `= 0`; dense ranks
  (`select session_date, count(*), min(trust_rank), max(trust_rank) from portfolio_trust_audit_history group by 1 having min(trust_rank) <> 1 or max(trust_rank) <> count(*)` → 0 rows);
  `portfolio_trust_audits` still 43 rows; `portfolios` 43 / `trades` count unchanged.
  `/` shows 32 rows / `0/32` / `6/32` / `32 audited`; `/retired-agents` still 12 rows.

## Rollout & Rollback
- Rollout (web-first is provably safe; the purge must NOT precede the new engine/web):
  1. Land (commit/push) the engine + web change; wait for the web deploy timer (`~/.config/benchify/last-web-deploy` `ok` and `APP_COMMIT` = origin/main) and for the engine to run from origin/main. Verify `/` shows 32 rows, `0/32`, `6/32`, `32 audited` (new web only reads active ids, so this works before the purge).
  2. Trigger or wait for one `audit-trust` run on the new engine so `portfolio_trust_audits` holds 32 recomputed rows (11 archived frozen) and the latest session's history has 32 active rows.
  3. Apply the purge migration on the primary (from the main checkout):
     dry run `docker exec -i market-bench-archive-db psql -U postgres -d market_bench_archive -v ON_ERROR_STOP=1 -c 'BEGIN' -f - -c 'ROLLBACK' < db/migrations/20261215120000_purge_archived_trust_history.sql`,
     then apply `docker exec -i market-bench-archive-db psql -U postgres -d market_bench_archive -v ON_ERROR_STOP=1 -f - < db/migrations/20261215120000_purge_archived_trust_history.sql`.
  4. Run the backfill with the new engine from the main checkout (it has `.env`):
     `cd apps/engine && ./.venv/bin/python3 main.py audit-trust --backfill-days 180`.
  5. Verify the after-apply SQL + `/` + `/retired-agents` checks above.
- Rollback: revert engine + web deploys; then regenerate history with the old engine from the main
  checkout (`cd apps/engine && ./.venv/bin/python3 main.py audit-trust --backfill-days 180` — upserts
  all 43 owners, restoring the 582 archived rows); verify `/` shows 43 rows. The DELETE itself is
  not reversible (rows are derived); until the backfill finishes old web shows `9/43` with 6 curves.

## Open
- None for Spec 1. Spec 2 naming confirmed 2026-12-14: family-slug ids (`claude-haiku`,
  `gpt-luna`, `gemini-flash-lite`, `deepseek-flash`, `minimax-flash`), not provider slugs.
- PR needs the `allow-redline-edit` label (CI guard) in addition to local `ALLOW_REDLINE_EDIT=1`.
