> **Status: SUPERSEDED** — historical contract; see newer specs and `wiki/` for current behavior.

# Unified Leaderboard (`/leaderboard`)

## Objective

Replace the two competing index pages with one: `/leaderboard` becomes a ranked
standings table (window return %, win %, realized P&L) sitting under a single
equity-curve comparison chart, both driven by one window control; the composite
score and the `/portfolios` card grid are deleted and `/portfolios` 301s here.

## Simplest Acceptable Version

Rebuild `LeaderboardPage` on the existing RPCs and `PortfolioComparisonChart`
(header + chart + 3-stat table), delete the portfolios index page and its card
grid, and add active-before-inactive ordering to `get_leaderboard_page`.

## Non-Goals

- Composite score, "Top Score" podium, card grid, equity/cash/buying-power on the index.
- Bot detail pages: `/recipes/$id` and `/portfolios/$id` keep their URLs and content.
- New tables or columns; bot privacy (bots are public by policy, `20261209200000`).
- The designer mock's light palette, Material-3 tokens, breakpoints, icon font, CDN.

## Decisions (grill rounds, 2026-12-10)

1. `/leaderboard` survives; `/portfolios` 301s to it. Sitemap entry + `head()` stay.
2. One `<h1>` "Leaderboard" + one subtitle line. Exactly 3 blocks: header/controls, chart, standings.
3. Row = rank, type badge, name (→ detail), return %, win %, realized P&L. Nothing else.
4. Default sort `return_pct`; `win_rate` and `realized_pnl` also sortable. Rank is per-sort.
5. Eligibility: rank only rows with a fill in the window; zero-trade rows pin below with a blank rank and "no trades this window".
6. The window control (7/30/90/ALL) re-queries chart **and** table. No client-side scaling.
7. Chart keeps all 16 `BENCHMARK_OPTIONS`, ≤5 series chosen by row checkbox; "Plot Top 5" = top 5 of the active sort + window; inspection is an in-flow `.voxel-trough` bar with a focusable marker.
8. Methodology is one footnote line under the table + link to `/how-it-works`.
9. Entity type comes from the RPC (`llm`/`system`/`user_bot`), never from the row's name.

## Verified Facts (measured 2026-12-10, primary)

- Live 30d population: 41 rows = **llm 5 / system 25 / user_bot 11**; 7 are 0-trade bots at exactly $10,000 with `score 0.00`.
- Composite = `0.5·trading + 0.3·conviction + 0.2·consistency` (llm) / `0.7·trading + 0.3·consistency`, where `conviction` is the model's self-reported confidence (`20261127120100_leaderboard_up_days_rpc.sql:129-133,420-432`); the return term saturates at +15% (`:381-390`).
- Return, win rate and realized P&L share one window (`t.executed_at >= start_date`, `:189`).
- `get_leaderboard_page` defaults to `composite_score` and ranks all rows; it returns `total_trades` and `active_days` but no `has_activity` (`20261201130000_leaderboard_sort_rank.sql`).
- `/portfolios` has no `head()`; `sitemap.xml:19` lists `/leaderboard` only. Funnel links: home CTA, how-to-start ×2, prompts, lab → `/leaderboard`; home card + how-it-works → `/portfolios`.

## Acceptance Criteria

- WHEN `GET /portfolios`, THE SYSTEM SHALL redirect 301 to `/leaderboard`.
- WHEN `/leaderboard` renders, THE SYSTEM SHALL show exactly 3 major blocks and one `h1`.
- WHEN a row has no fill and no return day inside the window (RPC `is_active = false`), THE SYSTEM SHALL render it after every ranked row with a blank rank and "no trades this window". (The first draft said `total_trades = 0`; that predicate would have unranked four active system books that only hold positions — `sys-future-forces` has 0 closed exits and `active_days = 23` live, so the implemented rule is `total_trades > 0 OR active_days > 0`.)
- WHEN the sort changes, THE SYSTEM SHALL re-rank active rows 1..N in the new order.
- WHEN the window tab changes, THE SYSTEM SHALL refetch chart and table; no row value may be scaled client-side.
- WHEN 5 series are plotted, THE SYSTEM SHALL refuse a sixth and state the cap in-flow.
- WHEN the feature is scanned, THE SYSTEM SHALL contain zero `bg-dark-*`/`text-dark-*`, zero non-`none` `rounded-*`, zero viewport breakpoints, zero `min-h-[`, zero Material Symbols, and zero font sizes outside 18/14/12.

## Red Tests (must fail today)

- `LeaderboardPage.test.tsx` — zero-trade row not ranked, pinned below, labelled.
- `LeaderboardPage.test.tsx` — rank follows the active sort.
- `LeaderboardPage.test.tsx` — window switch calls the server fn with the new window.
- `-page-surface-conventions.test.tsx` — 3 blocks, one `h1`, banned-class scan.
- `-sitemap.test.tsx` — `/portfolios` absent, `/leaderboard` present.

## Permitted Paths

- `apps/web/src/routes/leaderboard/index.tsx`, `apps/web/src/routes/portfolios/` (index → redirect; `$portfolioId.tsx` untouched)
- `apps/web/src/features/leaderboard/**`, `apps/web/src/features/portfolios/pages/PortfoliosPage*.tsx` (delete + tests)
- `apps/web/src/features/portfolios/components/PortfolioComparisonChart.tsx` (controlled-selection props only)
- `packages/database/index.ts` (`is_active` on the row type), `scripts/test_leaderboard_rpc.sh`, `db/tests/011_leaderboard_sort_test.sql`
- `apps/web/src/features/home/pages/HomePage.tsx`, `apps/web/src/routes/how-it-works.tsx` (retarget links/copy only)
- `apps/web/src/features/portfolios/components/{BenchmarkSelector,PortfolioComparisonChart}.tsx` (reuse, move imports only)
- `apps/web/public/sitemap.xml`, generated `routeTree.gen.ts`, colocated tests
- `specs/unified-leaderboard/**`

## Forbidden Red-Line Paths

- Any migration other than `20261210120000_leaderboard_active_first_rank.sql` (authorised by the user, 2026-12-10).
- `apps/engine/**`, `packages/ui-design-system/**`, `.github/workflows/**`, new dependencies.

## Verification Commands

- `cd apps/web && NODE_OPTIONS=--no-warnings pnpm test -- src/features/leaderboard src/routes/leaderboard`
- `pnpm biome check --write .` (repo root)
- `cd apps/web && pnpm typecheck`
- `pnpm build:web`
- `curl -s -o /dev/null -w '%{http_code}' http://localhost:3000/portfolios` → `301`

## Rollback

Revert the branch; `/portfolios` returns because the route file is restored. No
data migration is applied, so there is nothing to un-write.

## Changelog (v1 -> v2)

- **Permitted paths corrected**: `db/migrations/20261210120000_…` is now the authorised migration, and the RPC contract script + fixture joined the list — the first draft forbade the file the plan requires.
- **`PortfolioComparisonSelector` is kept, not deleted**: the chart still renders it in uncontrolled mode, so deleting it would break the component. `/leaderboard` passes `hideSelector` and drives selection through `selectedIds`/`onSelectionChange`; the row checkbox is the only picker on that page.
- **Sitemap criterion is a no-op**: `sitemap.xml` never listed `/portfolios`, so "absent" already holds. The redirect test carries that criterion instead.
- **`LeaderboardPodium` test swapped** for a `LeaderboardTable` test inside `design-standardization.test.tsx` (the podium no longer exists).

## Open

- Per-row description subtitle survives (truncated) unless rejected on review.
- Page size stays 10 (`LEADERBOARD_PAGE_SIZE`, `LeaderboardTable.tsx`).
- Comparison payload keeps its SSR prefetch + 4h cache.
- "Plot Top 5" selects the top five of the page in view; under a non-return sort it is labelled by the current ranking, not by return.
- **The `/portfolios` 301 is asserted at the route module, not end-to-end.** A fresh worktree has no `.env`, so every data route 500s there (`SUPABASE_AUTH_URL` missing) and the SSR router never reaches the redirect. Re-check against the deployed host: `curl -s -o /dev/null -w '%{http_code}' https://benchify.dev/portfolios`.
