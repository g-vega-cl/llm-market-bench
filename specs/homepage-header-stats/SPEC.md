> **Status: SUPERSEDED** — historical contract. `HomepageHeaderBar` was later replaced by a static 5-column metric table without the `1D | 7D | 30D` toggle micro-bar.

# Homepage header: stacked micro-bar

## Goal
Replace the `/` page header (h1 + muted description) in `LeaderboardPage` with the V16
structure: the question h1 "Can AI outperform the market?" and one bordered micro-bar
holding a `1D | 7D | 30D` control, Best/Avg/Med excess-vs-SPY returns for the audited
ranked cohort, the SPY benchmark return, and an in-page "Inspect books →" anchor — all
in house tokens, computed in one SQL read model from one anchor per window.

## Decisions (grill 2026-12-16)
1. Scope: replace only the in-page `<header>` on `/`; global nav, `__root.tsx` and every
   other route untouched.
2. Copy: visible h1 `Can AI outperform the market?`; the description paragraph is dropped;
   route `<title>`/meta unchanged.
3. Cohort: all ranked portfolios (the 5 LLM slots + active `sys-*`, user bots and archived
   excluded by the metrics RPC) whose `portfolio_trust_audits.verdict` is `PROMOTED` or
   `COLLECTING DATA` — "audited and not rejected". NO EDGE, DECAYING and unaudited rows
   are excluded (today 24 of 30: 5 LLM + 19 system).
4. Metric: per-book excess vs SPY (`return_pct − SPY return`); Best/Avg/Med; SPY shown as
   absolute benchmark return; values coloured by sign (`text-success` / `text-danger`),
   SPY in `text-accent`. 7D/30D are the leaderboard's trailing close-to-close windows;
   1D is the session's close vs `open_equity` (SPY: `price_history` open → close on the
   same session).
5. Default tab 30D. 1D is selectable and shows `—` until a captured session exists. One
   constant flips the default.
6. The control changes only the header numbers; no refetch (three windows precomputed in
   the `/` loader); the arena and the audits table are untouched.
7. `Inspect books →` is a plain in-page link to `#trust-audits` (the existing section;
   `/portfolios` and `/leaderboard` both 301 to `/`).
8. Design system: V16 structure only; house tokens and 3-tier type; no viewport
   breakpoints — the bar wraps inside itself with flex; DS `Button` for the window
   control (`aria-pressed`); no new tokens.
9. Data: one SQL RPC `get_homepage_header_stats()` returning three rows; no window math
   in TS; missing RPC/row degrades to `—` without an error.

## Verified facts (live DB, 2026-12-16 close; probe = anon REST)
- `get_leaderboard_page` (30D): 30 ranked rows = 5 LLM + 25 system; all 30 carry an audit
  row. All 43 `portfolio_trust_audits`: 34 COLLECTING DATA, 9 NO EDGE, 0 PROMOTED,
  0 DECAYING. Cohort A (`verdict IN (PROMOTED, COLLECTING DATA)`) = 24 (5 LLM + 19 system);
  the 6 excluded are all NO EDGE.
- Cohort A excess: 30D best +13.62 / avg +6.49 / med +6.60 with SPY −5.86; 7D best +7.32 /
  avg +3.97 / med +3.91 with SPY −3.89. 1D is not computable today (next bullet).
- SPY bars (`price_history`): 2026-12-16 close 696.57, open 691.90 → open→close +0.67%;
  2026-12-15 close 688.57 → close-to-close +1.16%.
- `portfolio_performance.open_equity` exists (migration `20261216190000`, commit
  `a5becad6` at 16:30 ET) but 0 of 32 rows dated 2026-12-16 have a value: the column
  landed after the 09:30–09:33 ET capture window. An in-session `portfolio_performance`
  row's `total_equity` is a rolling value equal to current equity — it is never the open.
- `get_llm_leaderboard_metrics(1).return_pct` for the five LLM books today reads
  0.00–0.03%: it anchors at `NOW() − 1 day` against the snapshot (previous close → now).
  It is not the session 1D and must not be used for the 1D tab.
- Current header is `<header className="flex flex-col gap-1 min-w-0">` in
  `LeaderboardPage.tsx` (h1 "Live LLM Market Benchmarking" + one muted line);
  `LeaderboardPage.test.tsx` asserts both.
- `PortfolioTrustAuditsTable` renders `<section id="trust-audits">`.
- `portfolio_trust_audits` has no numeric score column (verdict tier, `p_seq`, `q_bh`,
  `live_days`, `alpaca_match_pct`).

## Ideal end state
1. `/` opens on h1 `Can AI outperform the market?` + one bordered micro-bar: window
   segment, Best/Avg/Med excess vs SPY, Benchmark SPY, Inspect books →. No description
   line; global nav unchanged.
2. The toggle switches all four numbers instantly from one precomputed payload; 30D is
   active on first paint.
3. One SQL function returns all three windows, each from one anchor: 1D = session
   close vs `open_equity` (SPY open→close), 7D/30D = the leaderboard's trailing returns
   with SPY from the same window; cohort = ranked books with verdict PROMOTED or
   COLLECTING DATA.
4. Missing data renders `—` (no fabricated zero); a missing RPC or failing read never
   throws the page.
5. `Inspect books →` scrolls to `#trust-audits`.
6. Layout holds at 340px (bar wraps into the stacked micro-bar, no horizontal overflow)
   and 1200px (title and bar on one row); no viewport breakpoints.
7. Variant budget, contrast and no-native-tooltip gates pass; wiki describes the header
   and the RPC.

## Acceptance criteria
- WHEN `/` renders, THE SYSTEM SHALL show exactly one h1 `Can AI outperform the market?`
  and one micro-bar, with no description paragraph.
- WHEN the header renders with cohort A data, THE SYSTEM SHALL show `30D` active by
  default and the cohort's Best/Avg/Med excess plus `Benchmark SPY` from that window.
- WHEN the user clicks `1D`/`7D`/`30D`, THE SYSTEM SHALL swap the four numbers with no
  network request and set `aria-pressed` on the selected control only.
- WHEN the selected window has no data (e.g. 1D before any captured session), THE SYSTEM
  SHALL render `—` for each value and never `0.00%`.
- WHEN a ranked book's audit verdict is NO EDGE, DECAYING or absent, THE SYSTEM SHALL
  exclude it from all three windows; when the cohort is empty, the RPC SHALL return
  three rows with null aggregates and `cohort_size = 0`.
- WHEN `get_homepage_header_stats` matches `get_llm_leaderboard_metrics(N)` on the same
  cohort, THE 7D/30D excess SHALL equal `return_pct − spy_pct` per book before
  aggregation, and the aggregates SHALL be max / mean / `percentile_cont(0.5)`.
- WHEN a session has both a stored `open_equity` and a SPY bar (open, close), THE 1D
  values SHALL be `(total_equity − open_equity)/open_equity − (close − open)/open`.
- WHEN the RPC is absent, errors, or returns malformed rows, THE SYSTEM SHALL render
  the header with `—` values and no error boundary.
- WHEN `Inspect books →` is activated, THE SYSTEM SHALL land on `#trust-audits`.
- WHEN viewed at 340px and 1200px, THE header SHALL not overflow horizontally.

## Interface — `get_homepage_header_stats()`
`RETURNS TABLE (window_days INT, anchor_date DATE, as_of DATE, cohort_size INT,
best_excess_pct NUMERIC, avg_excess_pct NUMERIC, med_excess_pct NUMERIC, spy_pct NUMERIC)`

- Always 3 rows: `window_days` ∈ {1, 7, 30}, ordered 1, 7, 30.
- `1`: `anchor_date` = latest session date with a SPY bar (open, close) and cohort
  `open_equity`; per-book pct = `(total_equity − open_equity) / open_equity × 100` from
  that session's `portfolio_performance` row; `spy_pct` = that SPY bar's open→close;
  books with no `open_equity` on the anchor are excluded (`cohort_size` counts only
  participants). If no such session exists every 1D column — including
  `anchor_date`, `as_of` and `spy_pct` — is NULL and `cohort_size = 0`.
- `7`, `30`: per-book `return_pct` from `get_llm_leaderboard_metrics(N)` restricted to
  the cohort; `anchor_date` = `(NOW() − N days)::DATE`; `spy_pct` = latest SPY close
  (`price_history`, `fetched_at < CURRENT_DATE + 1`) vs the last SPY close with
  `fetched_at::date <= anchor_date`; excess per book = `return_pct − spy_pct`.
- Aggregates rounded to 2 dp; empty inputs → nulls.
- `LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public`; `GRANT EXECUTE` to
  `anon, authenticated, service_role`; `NOTIFY pgrst, 'reload schema'` in the migration.

Web payload (`packages/database/index.ts`):
```ts
export interface HomepageHeaderStat {
    windowDays: 1 | 7 | 30;
    anchorDate: string | null;
    asOf: string | null;
    cohortSize: number;
    bestExcessPct: number | null;
    avgExcessPct: number | null;
    medExcessPct: number | null;
    spyPct: number | null;
}
```
`fetchHomepageHeaderStats()` maps snake→camel, normalises every number/date (bad or
missing → null), and always returns the three windows in order. RPC failure → `[]`.

## Red tests (must fail first)
- `db/tests/015_homepage_header_stats_test.sql` via extended `scripts/test_leaderboard_rpc.sh`
  (stub gains `open_equity` + `price_history`): cohort excludes NO EDGE/DECAYING/unaudited;
  7D/30D per-book excess equals metrics−SPY; 1D uses open→close; median/avg/best math;
  empty inputs → nulls but three rows; 1D picks the latest session with both marks.
- `apps/web/src/features/leaderboard/components/HomepageHeaderBar.test.tsx`: h1 text;
  30D default; toggle swaps numbers and `aria-pressed`; sign classes; `—` on nulls;
  link href `#trust-audits`.
- `apps/web/src/features/leaderboard/api/fetch-homepage-header-stats.test.ts`: mapping,
  normalisation, RPC error → `[]`, missing window filled.
- `apps/web/src/features/leaderboard/pages/LeaderboardPage.test.tsx`: h1 repinned,
  description absent, bar rendered from `initialHeaderStats`, `#trust-audits` intact.

## Zone of change — permitted paths
`specs/homepage-header-stats/**`, `db/migrations/20261217005600_homepage_header_stats.sql`,
`db/tests/010_leaderboard_stub_schema.sql`, `db/tests/015_homepage_header_stats_test.sql`,
`scripts/test_leaderboard_rpc.sh`, `packages/database/index.ts`,
`apps/web/src/features/leaderboard/**`, `apps/web/src/routes/index.tsx`,
`apps/web/src/styles/app.css`, `wiki/entities/leaderboard.md`.

**Red-line (needs its own go):** applying the migration to the live DB; redeploying the
engine daemon (open-snapshot lane); any change to `__root.tsx`, other routes,
`get_llm_leaderboard_metrics` / `get_leaderboard_page` bodies, engine code, workflows,
compose/deploy config.

## Non-goals
Reconstructing today's missing `open_equity`; historical backfill; showing the cohort
count as visible copy (it stays in the payload and `aria-label`); URL/query state for the
window; rewiring the arena or audits table; adding the bar to other routes; restyling the
global nav; changing the trust audit math or scoring.

## Open (deferred)
- Visible cohort count ("Inspect 24 books →") — recommended against for now; revisit.
- Default 1D once the open-snapshot lane is verified live on the engine host.
- If FMP's EOD bar only lands post-close, 1D reads the last completed session — confirm
  during a live session.
- 1D reconstruction fallback for a missed open capture.

## Verification
- `bash scripts/test_leaderboard_rpc.sh`
- `cd apps/web && pnpm exec vitest run src/features/leaderboard/components/HomepageHeaderBar.test.tsx src/features/leaderboard/pages/LeaderboardPage.test.tsx src/features/leaderboard/api/fetch-homepage-header-stats.test.ts`
- `pnpm biome check <touched files>`; `pnpm --filter web typecheck`; `pnpm build:web`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`
- `./.agents/skills/verify/scripts/verify.sh --sequential` (redirect to a log; pre-commit gate)
- Post-apply: `GET /rest/v1/rpc/get_homepage_header_stats` as anon returns 3 rows and
  matches the contract numbers; visual pass at 340px and 1200px; confirm
  `Starting open snapshot loop` / captured opens on the engine host before expecting 1D.

## Implementation report
Implemented in `.worktrees/feat/homepage-header-stats` (uncommitted).

What exists:
- `db/migrations/20261217005600_homepage_header_stats.sql` → `get_homepage_header_stats()`:
  cohort = `get_llm_leaderboard_metrics(30)` rows joined to current trust audits with
  verdict `PROMOTED` or `COLLECTING DATA`; 7D/30D = per-book `return_pct` from the
  metrics RPC minus SPY close-to-close over the same `(NOW() − N days)::DATE` anchor;
  1D = latest cohort `portfolio_performance` session's close vs `open_equity` minus
  that session's SPY bar open→close; always three rows (1, 7, 30), nulls/0 on empty;
  `GRANT EXECUTE` to anon/authenticated/service_role + `NOTIFY pgrst, 'reload schema'`.
  **Not applied to the live DB.**
- `db/tests/010_leaderboard_stub_schema.sql` → stub adds `portfolio_performance.open_equity`
  and `price_history`; `db/tests/015_homepage_header_stats_test.sql` → 6 contract blocks
  (order, 1D unknown without same-session SPY bar, 7D/30D aggregates, open→close 1D,
  verdict-gate exclusion, empty cohort); `scripts/test_leaderboard_rpc.sh` applies the
  new migration and runs both contracts.
- `packages/database/index.ts` → `HomepageHeaderStat`; `packages/database/database-types.ts`
  regenerated with `scripts/check_types_drift.sh --write` (adds the
  `get_homepage_header_stats` Functions entry, +13 lines).
- `apps/web/src/features/leaderboard/api/fetch-homepage-header-stats.ts` (+ test) →
  `db.rpc('get_homepage_header_stats')`, snake→camel normalisation, numeric-string
  coercion, missing windows filled, RPC error/throw → `[]`.
- `apps/web/src/features/leaderboard/components/HomepageHeaderBar.tsx` (+ test) → h1
  `Can AI outperform the market?` + `voxel-trough` micro-bar: `Button` segment
  (`aria-pressed`) in a `<fieldset aria-label="Time window">`, `vs SPY` + Best/Avg/Med
  excess (sign-coloured `text-success`/`text-danger`), `SPY:` (sr-only `Benchmark `)
  value in `text-accent`, `Inspect books →` → `#trust-audits`. Default 30D; toggle is
  client state only; `—` for nulls.
- `LeaderboardPage.tsx` (+ test) → header block replaced by `HomepageHeaderBar`, new
  optional `initialHeaderStats` prop; `routes/index.tsx` → `fetchHomepageHeaderStats()`
  added to the loader's `Promise.all` and passed through.
- `wiki/entities/leaderboard.md` → migration, type, fetcher and header bullet.

Run and returned (worktree, 2026-12-16):
- `bash scripts/test_leaderboard_rpc.sh` → `PASS leaderboard + homepage header RPC contracts`.
- targeted vitest (HomepageHeaderBar, fetch-homepage-header-stats, LeaderboardPage) →
  3 files, 13 tests passed.
- vitest gates (design-variant-budget, contrast-audit, page-surface-conventions,
  no-native-tooltips) → 4 files, 33 tests passed.
- full web suite `npx vitest run --maxWorkers=4` → 211 files, 1196 tests passed.
- `pnpm --filter web typecheck` → clean; `pnpm build:web` → built, 41 assets verified.
- `pnpm biome check` on touched TS/TSX → clean.
- `wiki_lint.py` → `wiki/ is clean (328 pages)`.
- layout harness (built CSS) at 340 px → bar stacks into 3 rows (segment + `vs SPY` /
  Best-Avg-Med / `SPY:` + link), no overflow; at 1200 px → title and bar on one row.

Accepted trade-offs:
- 1D reads `—` until the latest cohort session has both `open_equity` and a SPY bar;
  today all 32 rows dated 2026-12-16 have `open_equity = NULL` (column landed after the
  capture window).
- 1D anchors on the latest session date that carries both a cohort `open_equity` mark and
  a same-date SPY bar; a newer session missing either mark is skipped rather than blanking
  an older valid session, and when no such session exists the whole 1D row is NULL.
- Default tab 30D (one constant in `HomepageHeaderBar.tsx`); cohort size stays in the
  payload/aria only; `Inspect books →` lands on the full audits table (`#trust-audits`),
  not a pre-filtered cohort.
- `get_homepage_header_stats()` calls `get_llm_leaderboard_metrics(30)` and `(7)` once
  each per request.

Not done / remaining:
- Engine open-snapshot lane verification on the engine host (1D stays `—` without it;
  the deployed `archive-live-spy-trader` is already running the open snapshot loop).
- Live-session check whether today's SPY bar is stored intraday or only post-close.

Repo verify (`ALLOW_REDLINE_EDIT=1 ./.agents/skills/verify/scripts/verify.sh`, 2026-12-17):
all checks passed — wiki clean (328 pages), QMD update/embed, migration grants test, ruff
check/format, C901 audit, biome (545 files), typecheck, web build (`verify-build-assets`:
41 assets), CDP render audit at 320–1280px clean, engine pytest 3454 passed (coverage
85% total), free_llm_proxy 219 passed, web vitest 211 files / 1196 tests (coverage 79.6%
lines). Diff footprint: prod +229/-21 (6 files) | tests +302/-2 (3 files).

## Applied (2026-12-17 01:05 UTC)
- Dry-run in a rolled-back transaction (`BEGIN; <file>; ROLLBACK`) → `CREATE FUNCTION /
  COMMENT / GRANT / NOTIFY / ROLLBACK`; no errors.
- Applied to the primary with `docker exec -i market-bench-archive-db psql -U postgres
  -d market_bench_archive -v ON_ERROR_STOP=1 -1 < db/migrations/20261217005600_homepage_header_stats.sql`
  → `CREATE FUNCTION / COMMENT / GRANT / NOTIFY`.
- Primary catalog read-back: `pg_get_function_result` = `TABLE(window_days integer,
  anchor_date date, as_of date, cohort_size integer, best_excess_pct numeric,
  avg_excess_pct numeric, med_excess_pct numeric, spy_pct numeric)`;
  EXECUTE granted to anon, authenticated, service_role (all `t`).
- Primary call (`SELECT … FROM get_homepage_header_stats()`): 1D anchor 2026-12-16,
  cohort 0, spy +0.67; 7D anchor 2026-12-10, cohort 24, best +4.42 / avg +1.06 /
  med +1.01, spy −0.99; 30D anchor 2026-11-17, cohort 24, best +12.66 / avg +5.53 /
  med +5.64, spy −4.90. (Anchors are UTC `CURRENT_DATE`; it was 01:05 UTC on 12-17.)
- Primary PostgREST: explicit `NOTIFY pgrst, 'reload schema'`; POST
  `http://localhost:3001/rest/v1/rpc/get_homepage_header_stats` → 200, 3 rows.
- Replica: `pg_is_in_recovery()` true and the function present in its catalog; its
  PostgREST cache was stale (`GET http://localhost:3001/rest/v1/rpc/...` → 404
  `PGRST202`) → `docker restart market-bench-archive-postgrest-replica` on the MiniPC
  (192.168.88.7) → GET → 200 with the same rows. Public host GET and POST → 200, 3 rows.
- `scripts/check_types_drift.sh` → `OK — database-types.ts matches the migrations
  (189 migrations replayed)`; `pnpm --filter web typecheck` clean.
- Revised after Tier 7 Round 1 (1D anchor: latest session with both a cohort `open_equity`
  mark and a SPY bar, whole 1D row NULL when none) and re-applied with
  `CREATE OR REPLACE` at 02:05 UTC. Live call then: 1D all NULL (no cohort `open_equity`
  yet); 7D anchor 2026-12-10, cohort 24, best +4.42 / avg +1.06 / med +1.00, spy −0.99;
  30D anchor 2026-11-17, cohort 24, best +12.66 / avg +5.53 / med +5.64, spy −4.90.
  SQL contract extended with the newer-session-skip cases; bar test now expects `SPY: —`
  for a cohort-less 1D row.
