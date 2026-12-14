# Hero Significance Proof in the Evidence Band

## Objective

Make the homepage evidence band state the statistical result instead of only the
receipt counts: how many audited strategies clear the promotion bar, and for the
strongest candidate, its excess vs SPY, beta, peek-safe p, multiple-testing-adjusted
q, and sessions collected against sessions needed.

The band currently reads `43 audited · N fills · Alpaca 70% · As of 2026-12-12`,
which proves execution integrity but says nothing about edge. A 90-day return can
look like luck; the band should say so plainly. No statistical threshold or engine
math changes — the new strip reads the materialised `portfolio_trust_audits` fields
verbatim and only counts, selects, and formats them.

## Verified facts

| # | Fact | Measurement | Date |
|---|---|---|---|
| 1 | Live trust audit holds 43 rows (one per portfolio, `portfolio_id` PK) for `as_of_date = 2026-12-12`: 0 `PROMOTED`, 0 `DECAYING`, 9 `NO EDGE`, 34 `COLLECTING DATA` | `portfolio_trust_audits` via archive PostgREST | 2026-12-14 |
| 2 | Best row by lowest `p_seq` is `d282af37-5184-4aee-bf07-1ab63e0daeeb`: excess `+13.5535%`, beta `-0.0022`, `p_seq` `0.796112`, `q_bh` `0.584226`, `p_hac` `0.054796`, `live_days` 42, `days_needed` 163, verdict `COLLECTING DATA` | same query | 2026-12-14 |
| 3 | Cohort extremes: min `p_seq` 0.796112, min `q_bh` 0.584226, min `p_hac` 0.054796, max `excess_return_pct` 13.5535; 10 rows have >= 60 live days and 40 have >= 10 trades; 9 meet both | same query | 2026-12-14 |
| 4 | Web reads the table via `fetchTrustAudits()` into `Record<portfolio_id, PortfolioTrustAudit>`; no date filter needed because the table is upserted one row per portfolio | `apps/web/src/features/leaderboard/api/fetch-trust-audits.ts:37-60`, `db/migrations/20261211231000_create_portfolio_trust_audits.sql:8` | 2026-12-14 |
| 5 | The evidence band is the footer `SceneStage`: `section[aria-labelledby="summary-heading"]` with h2 `Audited Strategies`, `LeaderboardReceiptsStrip`, `SceneHudControls` | `apps/web/src/features/leaderboard/pages/LeaderboardPage.tsx:519-541` | 2026-12-14 |
| 6 | Scroll position is tight: on 390x844 the first winner card starts at 210 and all three end by 687; the band is below the standings | commit `ea699678` message, measured on the built page | 2026-12-14 |
| 7 | `LeaderboardReceiptsStrip.tsx` already uses one typography pair (`text-xs` + `font-normal` + `font-mono`); page tests pin the band order and the receipts text | `LeaderboardReceiptsStrip.tsx:61`, `LeaderboardPage.test.tsx:270-319,574-579` | 2026-12-14 |
| 8 | `PortfolioTrustAudit` already carries every field the strip needs (`verdict`, `excess_return_pct`, `capm_beta`, `p_seq`, `q_bh`, `live_days`, `days_needed`, `cohort_size`) | `packages/database/index.ts:203-234` | 2026-12-14 |

## Simplest acceptable version

Add a pure helper `summarizeSignificance(audits)` and one new component
`LeaderboardSignificanceStrip` rendered inside the existing summary band section,
before `LeaderboardReceiptsStrip`. Two lines, same `voxel-trough` pill style and
mono text size as the receipts strip, wrapping on narrow screens:

1. `{promoted} of {n} pass the promotion bar`
2. `Best of {n}: {signed excess}% vs SPY · β {beta} · p-seq {p_seq} · q-BH {q_bh} · {live_days}/{days_needed} sessions`

Current data renders:

- `0 of 43 pass the promotion bar`
- `Best of 43: +13.6% vs SPY · β 0.00 · p-seq 0.796 · q-BH 0.584 · 42/163 sessions`

### Selection and formatting rules (all from stored fields, no derived statistics)

- `n = audits.length` (the same denominator the receipts strip calls `audited`).
- `promoted = count(verdict === 'PROMOTED')`.
- **Best** = the audit with the lowest finite `p_seq`; ties break by higher
  `excess_return_pct`, then more `live_days`, then ascending `portfolio_id`.
  Exclude any entry whose `p_seq`, `excess_return_pct`, `capm_beta`, or `q_bh` is
  not a finite number (cached payload guard), and render nothing if no entry survives.
- Excess: always sign-prefixed (`+` for zero and positive), one decimal, `%`
  (`+13.6%`, `-2.4%`, `+0.0%`).
- `p_seq` and `q_bh`: three decimals (`0.796`, `0.584`).
- Beta: two decimals (`0.00`, `-0.00` normalised to `0.00`).
- Horizon: `{live_days}/{days_needed} sessions` when `days_needed` is a positive
  finite number; otherwise `{live_days} sessions` only (no slash, no invented target).
- Copy is fixed English, no pluralising: `1 of 43 pass...` still uses `pass`.

## Non-goals

- No change to `apps/engine/audit/strategy_trust.py` math, thresholds, verdicts, or
  `portfolio_trust_audits` schema/migrations.
- No new statistics in the browser: the strip never computes alpha, p-values,
  Sharpe, IR, or days needed; it only reads and formats materialised columns
  (`concepts/zero-frontend-compute`).
- No deflated Sharpe / PBO metric, no new table or RPC.
- No new block above the chart or cards; the band stays in the footer and its
  position/order relative to standings is unchanged (fold measurements in fact #6).
- No change to receipts-strip copy or ordering, and no change to per-card trust
  metrics.
- No new colours, typography pair, or inline styles; reuse `.voxel-trough` and the
  existing `text-xs font-normal font-mono` tier.

## Acceptance criteria

- WHEN `initialTrustAudits` is non-empty, THE SYSTEM SHALL render
  `[data-testid="significance-summary"]` inside the footer band's
  `section[aria-labelledby="summary-heading"]`, before the receipts strip.
- WHEN 43 audits with 0 `PROMOTED` render, THE SYSTEM SHALL show
  `0 of 43 pass the promotion bar`.
- WHEN the best row is fact #2, THE SYSTEM SHALL show
  `Best of 43: +13.6% vs SPY · β 0.00 · p-seq 0.796 · q-BH 0.584 · 42/163 sessions`.
- WHEN two rows share the lowest `p_seq`, THE SYSTEM SHALL pick the higher
  `excess_return_pct`, then more `live_days`, then the lower `portfolio_id`.
- WHEN the best row has `days_needed = null`, THE SYSTEM SHALL omit the target and
  render `{live_days} sessions` only.
- WHEN an audit entry is missing or carries a non-finite numeric field, THE SYSTEM
  SHALL exclude it and render no `NaN`/`undefined`/`Infinity` text.
- WHEN `initialTrustAudits` is empty, THE SYSTEM SHALL render no
  `significance-summary` element; the existing `Live SPY audit pending post-close
  run` receipts line remains.
- WHEN the full web suite runs, THE SYSTEM SHALL keep the existing receipts-strip
  assertions and the band-order assertions green.
- WHEN the page renders at 390x844, THE SYSTEM SHALL not move the chart, cards, or
  the band above the existing footer position (measure `[data-stage-variant="footer"]`
  offset before/after).

## Permitted paths

- `apps/web/src/features/leaderboard/lib/significance-summary.ts` (new pure helper)
- `apps/web/src/features/leaderboard/lib/significance-summary.test.ts` (new)
- `apps/web/src/features/leaderboard/components/LeaderboardSignificanceStrip.tsx` (new)
- `apps/web/src/features/leaderboard/components/LeaderboardSignificanceStrip.test.tsx` (new)
- `apps/web/src/features/leaderboard/pages/LeaderboardPage.tsx` (+ test)
- `specs/hero-significance/SPEC.md`
- `wiki/entities/leaderboard.md` (describe the significance line beside the receipts
  hero strip)

## Forbidden red-line paths

- `db/migrations/**`, `packages/database/**`
- `apps/engine/**`
- `.github/workflows/**`
- `packages/ui-design-system/**`
- `apps/web/src/features/leaderboard/api/**` (no new read; reuse the seeded audits)

## Verification commands

- `cd apps/web && NODE_OPTIONS="--no-warnings --no-deprecation" npx vitest run src/features/leaderboard/lib/significance-summary.test.ts src/features/leaderboard/components/LeaderboardSignificanceStrip.test.tsx src/features/leaderboard/pages/LeaderboardPage.test.tsx`
- `pnpm biome check apps/web/src/features/leaderboard/lib/significance-summary.ts apps/web/src/features/leaderboard/lib/significance-summary.test.ts apps/web/src/features/leaderboard/components/LeaderboardSignificanceStrip.tsx apps/web/src/features/leaderboard/components/LeaderboardSignificanceStrip.test.tsx apps/web/src/features/leaderboard/pages/LeaderboardPage.tsx apps/web/src/features/leaderboard/pages/LeaderboardPage.test.tsx`
- `pnpm --filter web typecheck`
- `pnpm build:web`
- `cd apps/web && pnpm test --maxWorkers=4 --coverage`
- `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py`

## Rollback

Revert the branch. The strip is additive and reads fields already present in the
SSR payload; no migration, RPC, or engine change to unwind.
