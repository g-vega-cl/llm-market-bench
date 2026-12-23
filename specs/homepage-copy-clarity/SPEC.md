# Homepage Copy Clarity

## Objective
Make `/` readable for a visitor without quant context: no projected `days_needed` horizon, plain-language significance labels, and independent-ledger wording instead of Alpaca.

## Metric
`cd apps/web && pnpm test --maxWorkers=4` passes, `pnpm biome check`, `pnpm --filter web typecheck`, and `/qa` at 360x800 and 1280x900 show no `Live / Needed`, `days_needed`, or `Alpaca` on `/`.

## Invariants
- Every number stays a materialised column; no frontend math changes.
- Verdict gates, Arena eligibility, sorting, and row navigation are unchanged.
- Internal `alpaca_*` fields and database schema stay untouched.
- No change to how-it-works, portfolio, or audit pages.

## Simplest Acceptable Version
Replace the Live/Needed column with `Live sessions` (`42 sessions`, no bar), rename p_seq/q_bh headers with a one-line explainer, and swap homepage/footer Alpaca labels to `Independent ledger`.

## Non-goals
- No migration, no renaming of `alpaca_*` columns.
- No redesign of the table, chart, or receipt tape.

## Acceptance Criteria
- WHEN `/` renders the audits table, THE SYSTEM SHALL show `Live sessions` with the stored `live_days` count and no days-needed target or progress bar.
- WHEN `/` renders significance, THE SYSTEM SHALL label `p_seq` as `Chance it's luck (p_seq)` and `q_bh` as `Adjusted chance (q_bh)` with a plain-language explanation that lower is better and under 0.05 clears the bar.
- WHEN `/` renders ledger proof, THE SYSTEM SHALL say `Independent ledger` and `independent ledger` instead of `Alpaca` in the table, footer strip, Arena chart copy, homepage meta, and shared footer.
- WHEN the Arena significance banner renders, THE SYSTEM SHALL show `Chance it's luck 0.796` with no `42/163d` horizon.

## Permitted Paths
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.tsx`
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.test.tsx`
- `apps/web/src/features/leaderboard/components/ArenaChartPanel.tsx`
- `apps/web/src/features/leaderboard/components/ArenaChartPanel.test.tsx`
- `apps/web/src/features/leaderboard/components/LeaderboardReceiptsStrip.tsx`
- `apps/web/src/features/leaderboard/pages/LeaderboardPage.test.tsx`
- `apps/web/src/features/legal/SiteFooter.tsx`
- `apps/web/src/routes/index.tsx`
- `apps/web/src/routes/__root.tsx`
- `wiki/entities/leaderboard.md`
- `specs/homepage-copy-clarity/SPEC.md`

## Forbidden Red-Line Paths
- `db/migrations/*`
- `.github/workflows/*`

## Verification Commands
- `cd apps/web && pnpm test --maxWorkers=4`
- `pnpm biome check`
- `pnpm --filter web typecheck`
