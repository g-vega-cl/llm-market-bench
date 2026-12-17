# Homepage header cohort: Arena-eligible gate

## Goal
Fix the `/` homepage micro-bar's cohort so the header stats agree with the 180D
"Top 5 Trustworthy vs SPY" chart banner: use the same Arena-eligible gate
(`isArenaEligible`), never the leaderboard's `10000.00` starting-equity fallback
for 7D/30D, and show the cohort count in the bar.

## Background (2026-12-17)
The shipped header (`specs/homepage-header-stats/SPEC.md`) took every ranked book
whose audit verdict was `PROMOTED` or `COLLECTING DATA` (24 books; all
COLLECTING DATA, 0 PROMOTED). The chart banner read `6/32 cleared Arena bar`:
that gate is the 60-live-day / 10-trade / 95%-Alpaca-match eligibility bar, and
the 6 books passing it were all `NO EDGE` — so the header's 24-book cohort and
the chart's 6-book club had zero overlap and told opposite trust stories. 13 of
the 24 had no `portfolio_performance` mark at/before the 30D anchor, so their
"30D" return was the metrics RPC's `10000.00` fallback (since-inception).

## Decisions (user chose option A, 2026-12-17)
1. Cohort = ranked books (`get_llm_leaderboard_metrics(30)` rows) whose trust
   audit clears the Arena bar: `live_days >= 60`, `total_trades >= 10`,
   `alpaca_match_pct >= 95`, `auditor_passed IS NOT FALSE`, verdict not
   `COLLECTING DATA` / `DECAYING` (so `PROMOTED` and `NO EDGE` qualify). Same
   six books the chart plots today.
2. 7D/30D only count cohort books that have a real `portfolio_performance` mark
   at/before the window anchor (`(NOW() − N days)::DATE`); books that would use
   the 10000.00 fallback are excluded from that window (their `cohort_size`
   shrinks accordingly).
3. 1D semantics unchanged (latest session with both a cohort `open_equity` mark
   and a same-date SPY bar; whole row NULL when none).
4. The bar shows the cohort size (`{cohortSize} books`, sr-only prefix
   `Arena-eligible cohort: `) for the active window.
5. No change to `get_llm_leaderboard_metrics`, the Arena chart, the audits
   table, or the header layout/other copy.

## Verified facts (live DB, 2026-12-17 13:03 UTC)
- `get_llm_leaderboard_metrics(30)`: 30 ranked rows. Audits table: 43 rows
  (34 COLLECTING DATA, 9 NO EDGE, 0 PROMOTED). `get_homepage_header_stats()`:
  24-book verdict cohort, 30D best +12.66 / avg +5.53 / med +5.64, SPY −4.90.
- Arena-eligible audits: 9 total, 6 of them inside the ranked metrics(30)
  population (the other 3 are archived owners excluded by the metrics RPC):
  `sys-sector-ls-consensus`, `sys-smid-quality-compounder`,
  `sys-sector-naive-momentum`, `sys-sector-uncorr-20d`,
  `sys-sector-mean-reversion`, `sys-sector-uncorr-7d` — all `NO EDGE`.
- Those 6, 30D: best +8.55, avg +4.33, med +4.78 excess vs SPY −4.90.
- Of the 24 verdict-cohort books, 13 have no performance mark <= the 30D
  anchor (`2026-11-17`) and use the 10000.00 fallback; excluding them leaves
  11 books: best +12.66 / avg +4.41 / med +2.91.
- 28 of 30 ranked books beat SPY over 30D; the Arena bar is not a beat-SPY bar.

## Acceptance criteria
- Cohort membership equals `isArenaEligible` intersected with
  `get_llm_leaderboard_metrics(30)`; mutating any one of `live_days`,
  `total_trades`, `alpaca_match_pct`, `auditor_passed` or `verdict` across the
  boundary adds/removes the book (SQL contract block 5).
- A cleared book with no mark at/before the 30D anchor is absent from the 30D
  row and present in 7D/1D (SQL contract blocks 3-5).
- Empty cohort → 3 rows, `cohort_size = 0`, NULL aggregates; 1D row entirely
  NULL (SQL contract block 7).
- The bar renders `{cohortSize} books` (with sr-only `Arena-eligible cohort: `)
  and updates on window toggle and on missing rows (`0 books`).
- 1D, 7D/30D aggregation, null rendering, link and default-tab behavior from
  `specs/homepage-header-stats/SPEC.md` remain unchanged.

## Interface — `get_homepage_header_stats()`
Signature unchanged (`RETURNS TABLE (window_days INT, anchor_date DATE, as_of
DATE, cohort_size INT, best_excess_pct NUMERIC, avg_excess_pct NUMERIC,
med_excess_pct NUMERIC, spy_pct NUMERIC)`), three ordered rows (1, 7, 30).

- `cohort` = metrics_30 ∩ audits WHERE `live_days >= 60 AND total_trades >= 10
  AND alpaca_match_pct >= 95 AND auditor_passed IS NOT FALSE AND verdict NOT IN
  ('COLLECTING DATA', 'DECAYING')`.
- 7D/30D per-book excess = `m.return_pct − spy_raw_pct`; rows require
  `EXISTS (SELECT 1 FROM portfolio_performance pp WHERE pp.portfolio_id =
  m.portfolio_id AND pp.date <= anchor_date)`.
- 1D: unchanged from `specs/homepage-header-stats/SPEC.md`.
- New migration `db/migrations/20261217131000_homepage_header_stats_arena_cohort.sql`
  does `CREATE OR REPLACE FUNCTION`, re-issues the COMMENT/GRANT and
  `NOTIFY pgrst, 'reload schema'`.

## Zone of change — permitted paths
`specs/homepage-header-arena-cohort/**`,
`db/migrations/20261217131000_homepage_header_stats_arena_cohort.sql`,
`db/tests/015_homepage_header_stats_test.sql`, `scripts/test_leaderboard_rpc.sh`,
`apps/web/src/features/leaderboard/components/HomepageHeaderBar.tsx` (+ `.test.tsx`),
`wiki/entities/leaderboard.md`, `wiki/entities/database.md`,
`wiki/entities/triage-inbox.md`.

**Red-line (needs its own go):** applying the new migration to the live primary;
anything under `get_llm_leaderboard_metrics`, `__root.tsx`, other routes, engine
code, workflows, compose/deploy config.

## Non-goals
Changing the leaderboard metrics RPC's own `10000.00` starting-equity fallback
(recorded in `wiki/entities/triage-inbox.md`); changing the Arena chart or the
audits table; adding a visible cohort filter/legend; alternative cohort
definitions (e.g. `PROMOTED`-only would be empty today).

## Verification
- `bash scripts/test_leaderboard_rpc.sh`
- `cd apps/web && npx vitest run src/features/leaderboard/components/HomepageHeaderBar.test.tsx src/features/leaderboard/api/fetch-homepage-header-stats.test.ts src/features/leaderboard/pages/LeaderboardPage.test.tsx`
- `pnpm biome check` on touched TS/TSX; `pnpm --filter web typecheck`;
  `pnpm build:web`; `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
- `./.agents/skills/verify/scripts/verify.sh` (red-line flag for the migration)
- Post-apply: anon RPC returns 3 rows with cohort 6 on 30D/7D; live page shows
  `6 books` and Best +8.55 / Avg +4.33 / Med +4.78 / SPY −4.90.

## Implementation report
Implemented in `.worktrees/homepage-header-arena-cohort` (branch
`feat/homepage-header-arena-cohort`).

What changed:
- `db/migrations/20261217131000_homepage_header_stats_arena_cohort.sql` (new) —
  `CREATE OR REPLACE get_homepage_header_stats()`: cohort = `metrics(30)` ∩ Arena gate
  (`live_days >= 60`, `total_trades >= 10`, `alpaca_match_pct >= 95`,
  `auditor_passed IS NOT FALSE`, verdict not `COLLECTING DATA`/`DECAYING`);
  `trailing_books` now also requires `EXISTS (portfolio_performance mark <= anchor_date)`
  so the metrics RPC's `10000.00` fallback never reaches 7D/30D; 1D block unchanged;
  COMMENT / GRANT / `NOTIFY pgrst` re-issued.
- `db/tests/015_homepage_header_stats_test.sql` — fixture rebuilt: cleared A (PROMOTED,
  65d/20/100), B (NO EDGE, 70d/12/96), C (NO EDGE, boundary 60/10/95), young cleared K
  (no mark <= D-30; present in 7D/1D only), and 7 excluded books (days 59, trades 9,
  match 94.9, auditor false, COLLECTING DATA, DECAYING, unaudited) each carrying a
  +100%..+160% 30D return; block 5 mutates A across every gate field; expected values
  updated (1D best 0.44 / avg −1.57 / med −1.61; 7D 3.34 / 2.56 / 2.77; 30D 23.00 /
  19.33 / 19.00); empty-cohort 1D row asserted entirely NULL.
- `scripts/test_leaderboard_rpc.sh` — new migration appended to `MIGRATIONS`.
- `apps/web/src/features/leaderboard/components/HomepageHeaderBar.tsx` — after the
  window segment renders `{cohortSize} books` (sr-only prefix `Arena-eligible cohort: `);
  doc comment updated.
- `HomepageHeaderBar.test.tsx` — per-window cohort sizes (4/5/6); asserts the readout
  on first paint, after the toggle, on a 0-cohort window and on empty stats.
- `wiki/entities/leaderboard.md`, `wiki/entities/database.md` — header cohort, RPC and
  migration list updated; `wiki/entities/triage-inbox.md` — the 10000-fallback bullet no
  longer claims the header inherits it.

Run and returned (worktree, 2026-12-17):
- `bash scripts/test_leaderboard_rpc.sh` → `PASS leaderboard + homepage header RPC contracts`.
- targeted vitest (HomepageHeaderBar, fetch-homepage-header-stats, LeaderboardPage) →
  3 files, 13 tests passed.
- `pnpm biome check` on the two touched TSX → clean; `pnpm --filter web typecheck` → clean.
- `apps/engine/wiki_lint.py` → `wiki/ is clean (328 pages)`.

Repo verify (`ALLOW_REDLINE_EDIT=1 ./.agents/skills/verify/scripts/verify.sh`, 2026-12-17):
all checks passed — wiki clean (328 pages), QMD update/embed, migration grants test, ruff
check/format, biome, typecheck, web build, CDP render audit 320–1280px clean, engine pytest
3454 passed, free_llm_proxy 219 passed, web vitest 211 files / 1196 tests. Diff footprint:
prod +8/-2 (1 file) | tests +8/-1 (1 file).

## Applied (2026-12-17 13:10 UTC)
- Dry run in a rolled-back transaction → `CREATE FUNCTION / COMMENT / GRANT / NOTIFY /
  ROLLBACK`; applied to the primary with `docker exec -i market-bench-archive-db psql -U
  postgres -d market_bench_archive -v ON_ERROR_STOP=1 -1 < db/migrations/20261217131000_homepage_header_stats_arena_cohort.sql`.
- Live primary call: 1D all NULL (cohort 0); 7D anchor 2026-12-10, as_of 2026-12-16,
  cohort 6, best +3.24 / avg −0.01 / med −0.08, spy −0.99; 30D anchor 2026-11-17, cohort 6,
  best +8.55 / avg +4.33 / med +4.78, spy −4.90.
- Public host `GET` and `POST /rest/v1/rpc/get_homepage_header_stats` → 200, same rows;
  replica catalog carries the new `live_days >= 60` gate (body-only change; no PostgREST
  restart needed).
