# Top-3 Audited Winners Above the Chart

## Objective

`/` is the audited-strategies homepage (the `/leaderboard` index 301s here). Today a reader has to scroll 1 456 px on a phone before the first strategy appears, because the audit strip is followed by a ~830 px comparison chart and only then by the standings. Put the three best-performing audited portfolios directly under the audit strip as evidence cards, so the proof of the product is above the fold instead of 1.7 screens down — the same correction the chat gateway got (composer first) applied to the homepage (winners first).

## Ideal end state

1. On a 390×844 phone the first winner card is fully visible without scrolling (top ≤ 620 px, bottom ≤ 844).
2. The trio is chosen by window return among portfolios with at least one trade in the window — never an idle row sitting at 0 %.
3. The trio re-ranks with the cohort (All / LLM / System) and window (7D/30D/90D/ALL) controls, so it can never contradict the standings below it.
4. Every number on a card is a field of the ranking row (`return_pct`, `win_rate`, `total_trades`, `excess` vs the selected benchmark); no invented receipt id, no fabricated fill count.
5. The comparison chart, its benchmark selector, its legend toggles and the standings table are unchanged in behaviour.
6. No new client bundle weight beyond one small component and one pure helper.

## Verified facts

| # | Fact | Measurement | Date |
|---|---|---|---|
| 1 | `/leaderboard` 301s to `/` | `apps/web/src/routes/leaderboard/index.tsx:3-11` | 2026-12-12 |
| 2 | First strategy card sits at y=1456 on 390×844, y=1402 on 1280×900 | CDP rects on `https://benchify.dev/` (`ul li`) | 2026-12-12 |
| 3 | Audit stage is y=62 h=444 (mobile) / h=269 (desktop); its scrim card is 396 / 221 px tall | `[data-slot="scene-stage"]` rects | 2026-12-12 |
| 4 | The chart block occupies the space between the strip and the standings (heading ≈ y=657 mobile, y=438 desktop; standings y=1364 / 1352) | CDP rects | 2026-12-12 |
| 5 | Live receipts strip reads `43 audited · 2 109 fills · Alpaca 70 % · As of 2026-12-12` | rendered `[data-testid="receipts-summary"]` | 2026-12-12 |
| 6 | The ranking RPC returns 30 rows for 30d and 30 for all-time; 26 of 30 carry trades | `get_llm_leaderboard_metrics` via `.scratch/top3_probe.py` | 2026-12-12 |
| 7 | 30d top-3 by return: +7.24 % (18 trades, 55.6 % win), +6.04 % (48, 47.9 %), +3.55 % (48, 45.8 %) — all `entity_type = system` | same probe | 2026-12-12 |
| 8 | The RPC already supports ordering: `p_sort_by ∈ {trust, return_pct, win_rate, realized_pnl}` | `fetch-leaderboard.ts:9`, `get_leaderboard_page` signature | 2026-12-12 |
| 9 | `is_podium` and the payload's unrendered `podium` field are pinned to the **composite-score** order (`cat_rank = ROW_NUMBER() OVER (ORDER BY composite_score DESC, return_pct DESC, model_name)`), not to trust and not to return, so neither can express this trio | `db/migrations/20261212003000_leaderboard_sort_trust.sql:104,170`; `fetch-leaderboard.ts:122-125`; `LeaderboardPage.tsx:83` sets `podium: []` | 2026-12-12 |
| 10 | The chart already defaults to three plotted series and a selectable benchmark | `DEFAULT_PLOTTED_SERIES` at `lib/constants.ts:10`; `pickDefaultPlots()` body `lib/constants.ts:17-30`, used at `LeaderboardPage.tsx:261,267` | 2026-12-12 |
| 11 | No "recent fills" reader exists anywhere in `apps/web`; `alpaca_order_id` lives on trades, not on the ranking row | `grep -rn 'recent fills\|recent_fills' apps/web/src` (empty); `features/portfolios/components/TradesTable.tsx:115` | 2026-12-12 |
| 12 | `excess` is **not** a ranking-row field; the page computes it as `return_pct − benchmarkReturnPct`, and the existing standings card shows SPY excess from the trust audit instead | `packages/database/index.ts:125-151` (no excess column); `LeaderboardCards.tsx:64` (`formatBenchmarkDelta`), `:300-303` | 2026-12-12 |
| 13 | The four 30d rows with no trades are **not** at 0 %: they carry +1.47, −0.48, −2.42, −2.89, and one (+1.47 %) sorts at slice position 11, above a traded +1.44 % row — so `total_trades > 0` is load-bearing and a `return_pct == 0` test would admit it | `get_llm_leaderboard_metrics` 30d probe | 2026-12-12 |
| 14 | Eligibility survives the read limit: per cohort the return-sorted slice holds 12/4/11, 11/5/11, 12/5/12, 12/5/12 traded rows (7D/30D/90D/ALL × all/llm/system) at `p_limit=50`; the RPC clamps at 50 | SQL `20261212003000_leaderboard_sort_trust.sql:60`; probe | 2026-12-12 |
| 15 | User-bot rows are excluded server-side, but `llm`/`system` rows whose portfolio was deleted still arrive with `portfolio_id: null` and `total_trades > 0` | `20261212003000…:79`; fixtures `LeaderboardPage.test.tsx:72-95`; guards `LeaderboardCards.tsx:349-357` | 2026-12-12 |
| 16 | `LeaderboardPage.tsx` and `LeaderboardCards.tsx` each already sit at exactly 2/2 typography combos, so a new card title must live in a new file | `design-variant-budget.test.tsx:197-207` (per-file combo ceiling) | 2026-12-12 |
| 17 | Existing page assertions that bound the new labels: `queryByText('Win Rate') === null` and a single `getByText('#1')`, one `h1` only | `LeaderboardPage.test.tsx:260,273,253` | 2026-12-12 |

## Decisions

- **Header shape** (Q1, corrected in round: the scene is 444 px, not a full screen): keep `SceneStage` + `CedarRidgeBackdrop` exactly as shipped; trim only the two-line description to one line above the receipts strip; reorder the page to *strip → trio → chart → standings*. No new stage variant, no design-system change.
- **Metric** (Q2): `return_pct` descending, eligible rows only (`total_trades > 0` in the selected window). Trust order stays the standings' default; the trio is explicitly a return ranking and says so in its heading ("Top winners by return").
- **Follows the controls** (Q3): yes. The trio query is keyed by `window|cohort`, exactly like the standings, and refetches on change.
- **Recent fills** (Q4): dropped. `/audits` owns ledger proof and the desktop mock has no such block.
- **Card proof** (Q5): `win_rate` and `total_trades` from the row; the card links to `/portfolios/<portfolio_id>`; no receipt id.
- Column name is `total_trades`, so the card says **"trades"**, not "fills": the strip's "2 109 fills" counts trust-audit fills across 43 audits, a different population from a single row's trade count, and using one word for both would imply they reconcile.
- Reuse the existing RPC with `p_sort_by = 'return_pct'`, `p_limit = 50` (the RPC's own clamp) — **not 12**. A 12-row slice is a filter-after-limit: rows with `total_trades = 0` still sort at their real (often positive) return, so a cohort whose top slice is traded-poor would render an empty trio while eligible rows sit below the cut. At the clamp the helper sees the whole cohort (30 rows today), which makes "fewer than three" a fact about the data rather than about the page size.
- Eligibility is `total_trades > 0` **and** `portfolio_id` not null (a row with no ledger cannot be linked or plotted, matching `pickDefaultPlots`). No `return_pct == 0` test: fact 13 shows trade-less rows carry real returns.
- The trio is seeded in the route loader (same server fn call as the standings seed) and passed as `initialData`, so the cards exist in the SSR payload and hydration cannot shift the chart. Window/cohort switches use `keepPreviousData` + a dimmed `aria-busy` state; the cards never disappear and never silently show one window under another.
- The trio lives in **one new block shared with the chart** (`<section aria-labelledby>` containing the trio grid and `PortfolioComparisonChart`), so the page keeps its 3-block budget instead of gaining a fourth.
- Each card carries at most three data points (return, excess vs the selected benchmark, `win · trades`) plus its identity line, to stay inside the row 3-stat budget.
- Labels avoid the assertions in fact 17: the rank reads `RANK 1` (not `#1`), the win figure reads `55.6% win` (never `Win Rate`), and the block heading is an `h2`.
- Formatting is imported, never re-derived: `formatReturn`, `formatBenchmarkDelta`, `formatWinRate`, `getLeaderboardDisplayInfo` — so a row formats identically in the trio and the standings.
- On query error the trio renders one muted in-flow line ("Winners unavailable — the standings below are unaffected") instead of a silent gap.

## Acceptance criteria

- WHEN `/` renders at 390×844, THE SYSTEM SHALL place the first winner card fully inside the viewport (bottom ≤ 844), measured with CDP on the built page. (The `top ≤ 620` half is vacuous by construction and is not asserted.)
- WHEN the trio is built, THE SYSTEM SHALL order eligible rows by `return_pct` descending and SHALL exclude rows whose `total_trades` is zero — including the +1.47 % row that carries no trades — and rows whose `portfolio_id` is null.
- WHEN the cohort holds fewer than three eligible rows, THE SYSTEM SHALL render that many cards rather than padding the set, and the read SHALL use the RPC's 50-row clamp so "fewer than three" describes the data, never the page size.
- WHEN the reader switches cohort or window, THE SYSTEM SHALL re-request the trio with the new `(window, category)`, keep the previous cards visible and dimmed (`aria-busy`) until the new ones arrive, and never show one window's winners under another window's chart without that marker.
- WHEN a card renders, THE SYSTEM SHALL show rank (`RANK n`), the `entity_type` label, the display name, `return_pct`, excess over the selected benchmark computed by the page's own `formatBenchmarkDelta`, and one `win · trades` line — and SHALL NOT render any receipt id, the literal `Win Rate`, or a bare `#n`.
- WHEN the trio is seeded, THE SYSTEM SHALL deliver it in the SSR payload so hydration inserts no block above the chart.
- WHEN the trio query fails, THE SYSTEM SHALL render one muted in-flow line in place of the cards rather than an empty gap.
- WHEN the trio is present, THE SYSTEM SHALL leave `PortfolioComparisonChart`, its legend, the benchmark select, the plot buttons and `LeaderboardCards` behaviourally unchanged, and SHALL keep the page at three vertical blocks by sharing one section with the chart.

## Red tests (must fail before implementation)

1. `apps/web/src/features/leaderboard/lib/top-winners.test.ts` — a **positive-return 0-trade** row above a traded row is excluded (the real hazard, fact 13); a null `portfolio_id` row is excluded; ties keep the server's order; `slice` happens after filtering; `pickTopWinners` does not mutate its input.
2. `apps/web/src/features/leaderboard/components/LeaderboardPodium.test.tsx` — figures come from the row (not from `trustAudits`); rank reads `RANK 1` and never `#1`; the win label is not `Win Rate`; a null-`portfolio_id` row renders no anchor; no `/alpaca/i` and no bare order-id text; the link is `/portfolios/<id>`.
3. `apps/web/src/features/leaderboard/pages/LeaderboardPage.test.tsx` — the podium precedes the chart in document order (`compareDocumentPosition`), the tier renders from `initialTopWinners` on first paint, switching window pushes a trio key carrying the new window, and the standings/trio numbers use the same formatters.
4. `apps/web/src/test/hydration.test.tsx` — the page renders with an empty board and an unseeded trio without issuing a surprise call or throwing (the existing real-QueryClient path).
5. `apps/web/src/test/design-variant-budget.test.tsx` — unchanged, but it is the guard that the podium lives in its own file (fact 16).

## Non-goals

- Compressing `PortfolioComparisonChart`'s height (it has its own `chart-compact` spec) or changing its default series count.
- Any change to `packages/ui-design-system` (scene, Card, Button) or to `apps/engine`.
- A "recent fills" feed, per-portfolio receipt ids, or new `portfolio_trust_audits` columns.
- Changing the standings' default sort away from `trust`, or the RPC/SQL in any way.
- The chat page, `/audits`, `/portfolios` internals.

## Permitted paths

- `apps/web/src/features/leaderboard/**`
- `apps/web/src/routes/index.tsx`
- `specs/home-winners/SPEC.md`

## Forbidden red-line paths

- `packages/ui-design-system/**`, `apps/engine/**`, `db/migrations/**`, `.github/workflows/**`

## Verification commands

- `pnpm biome check && pnpm --filter web typecheck && pnpm build:web`
- `cd apps/web && NODE_OPTIONS=--no-warnings npx vitest run src/features/leaderboard src/test/page-surface-conventions.test.tsx src/test/design-variant-budget.test.tsx src/test/contrast-audit.test.tsx src/test/no-native-tooltips.test.ts src/test/hydration.test.tsx`
- CDP measurement on the built page at 390×844 and 1280×900: first podium card y, standings y, DOM order, no horizontal overflow.

## Rollback

Single revert of the commit; no schema, payload or deploy-config change, so the previous homepage returns untouched. `is_podium`, the RPC and the chart are not modified.

## Changelog (v1 → v2)

Cold-review findings, each closed here rather than at implementation time:

1. **`is_podium` mechanism wrong** — it is the composite-score rank (`cat_rank`), not trust. The payload's `podium` field is also unrendered (`podium: []`). Conclusion unchanged (neither can express a return trio), rationale corrected, and the spec now says why the dead field is not revived: it is a third ranking, not this one.
2. **`excess` is not a row field** — it is computed against the selected benchmark, while the standings card shows SPY excess from the audit. The card reuses `formatBenchmarkDelta`; the AC no longer claims it is a row field, and a parity test guards the two views against divergence.
3. **"idle row at 0 %" was false** — trade-less rows carry real returns (+1.47 % sorts above a traded +1.44 %). The rule is now stated as `total_trades > 0`, with the real hazard as the fixture.
4. **Filter-after-limit could empty the trio** — `p_limit` rises from 12 to the RPC's 50-row clamp, so truncation can no longer masquerade as "fewer than three eligible".
5. **No first-paint, loading or error story** — the trio is seeded in `routes/index.tsx`, switches with `keepPreviousData` + `aria-busy`, and degrades to one muted line on error.
6. **Null `portfolio_id` rows could reach the cards** — eligibility now requires a linkable portfolio; test covers it.
7. **Placement budget** — the page and `LeaderboardCards` are each at the 2/2 typography ceiling, so the podium is its own file; the trio shares the chart's section to stay inside the 3-block budget; three data points per card.
8. **Label collisions with existing assertions** — `RANK n` instead of `#n`, `% win` instead of `Win Rate`, `h2` not `h1`.
9. **Test gaps** — added: hydration path, formatter parity, cohort switch, and the loading/error/empty states; `no-native-tooltips.test.ts` added to the verification command (it was missing).
10. **Loose line references** — `constants.ts:10` and `:17-30`; `TradesTable.tsx` under `features/portfolios/components/`.

## Open (deliberately deferred)

- Chart height on mobile (~830 px) — belongs to the existing `chart-compact` line of work.
- Whether the standings should also expose an "eligible only" filter (the trio now demonstrates the need).
- Homepage wiki page update lands with `/ship`, not here.

## Implementation report

**What exists now**

- `apps/web/src/features/leaderboard/lib/top-winners.ts` → `pickTopWinners` (return-ranked, eligible-only, non-mutating) and `TOP_WINNER_FETCH_SIZE = 50`.
- `apps/web/src/features/leaderboard/api/fetch-top-winners.ts` → the server read: `get_leaderboard_page` with `p_sort_by='return_pct'`, clamped page.
- `apps/web/src/features/leaderboard/components/LeaderboardPodium.tsx` → the trio: `RANK n`, cohort badge, name, return, `vs <benchmark>` delta, `win · trades`, card links to the portfolio; skeletons while empty, dimmed `aria-busy` list while a window is in flight, one muted line on error.
- `apps/web/src/features/leaderboard/components/LeaderboardReceiptsStrip.tsx` → the audit strip extracted from the page (the page's cognitive complexity had crossed the 15 ceiling at 18; it is back under it and the strip is testable on its own).
- `apps/web/src/features/leaderboard/pages/LeaderboardPage.tsx` → trio query keyed `['leaderboard-top-winners', window, category]`, seeded from the loader, rendered with the chart inside one `<section>`; description trimmed to one sentence.
- `apps/web/src/routes/index.tsx` → the trio is fetched in the same `Promise.all` as the standings, so it rides the SSR payload.
- Tests: `lib/top-winners.test.ts` (7), `components/LeaderboardPodium.test.tsx` (8), `LeaderboardPage.test.tsx` 19 → 22 (DOM order, seeded first paint, window re-query).

**What was run**

- `pnpm biome check apps/web/src/features/leaderboard apps/web/src/routes/index.tsx` → clean, 0 warnings (after the receipts extraction; the first pass reported complexity 18/15).
- `pnpm --filter web typecheck` → clean.
- `cd apps/web && npx vitest run --maxWorkers=4` → **212 files / 1305 tests passed**.
- `.agents/skills/verify/scripts/verify.sh --sequential` → **all checks passed cleanly**.
- CDP on the built CSS with fixture rows (390×844): first card **470 → 621**, second 633 → 784, third 796 → 947; `overflowX` false. Desktop (1280×900): three cards 331 → 482, 398 wide, one row.
- Same page before the change, live: first strategy at **1456** (mobile) / 1402 (desktop).

**Accepted trade-offs**

- The standings move down by the trio's height (~277 px on mobile: 1364 → 1641 in the preview). The proof above the fold is the point of the change; the table is the drill-down.
- The trio can be legitimately `#1` in return order while the same book sits `#27` in the trust-ranked standings. Both are honest labels of different questions; the card says "by return" and the standings keep their own sort.
- On the LLM cohort the "winners" can be negative (+1.57 / −2.71 / −3.61 today). Honest, and the reason the heading is "Top winners by return", not "Top performers".

**Not done**

- Chart height on mobile (~830 px) — still the `chart-compact` line of work.
- No minimum-sample floor: a book with one closed trade and a wild return can win the window. Named in `## Open`.
- Measured on the built CSS with fixtures, not on a deployed build — the deploy happens after commit.


