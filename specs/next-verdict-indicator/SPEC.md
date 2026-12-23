# Next Verdict Indicator

## Objective
Show on `/` how far the collecting cohort is from the verdict/Arena gate (60 live sessions, 10 trades, >=95% independent ledger, auditor pass) so visitors know when the first books will leave `COLLECTING DATA`.

## Metric
`cd apps/web && pnpm test --maxWorkers=4`, `pnpm biome check`, and `pnpm --filter web typecheck` pass; `/qa` at 360x800 and 1280x900 shows the next-verdict strip on `/`.

## Invariants
- Every number comes from stored `live_days`, `total_trades`, `alpaca_match_pct`, `auditor_passed`, and `verdict`; no recomputation of statistical metrics.
- Verdict labels, Arena eligibility, sorting, table rows, chart geometry, and schema/RPC stay unchanged.
- `arena-significance-bar` keeps its existing content and test ballot (no `·` inside it).

## Simplest Acceptable Version
Add one monospace row under the significance counts inside the same recessed trough: the nearest `COLLECTING DATA` book (fewest missing gate counts) with its `live/60 sessions`, `trades/10 trades`, `match% ledger`, and `collecting/audited collecting`.

## Non-goals
- No calendar-day ETA, no `days_needed` or statistical-power projection.
- No per-row progress bars, no new RPC, no schema migration.
- No changes to `/how-it-works`, portfolio pages, or receipt tape.

## Acceptance Criteria
- WHEN trust audits include `COLLECTING DATA` books, THE SYSTEM SHALL render `data-testid="arena-next-verdict"` with `Next verdict in N session(s): <name> <live>/60 sessions <trades>/10 trades <match>% ledger <collecting>/<audited> collecting`.
- WHEN the nearest collecting book is short only on trades, THE SYSTEM SHALL phrase the gap as `in N trade(s)`; when short on both, `in N session(s) + M trade(s)`.
- WHEN no collecting book exists or the audits map is empty, THE SYSTEM SHALL render no next-verdict row.
- WHEN the nearest book has no display name in `payload.portfolios`, THE SYSTEM SHALL fall back to its `portfolio_id`.
- WHEN ledger match is fractional, THE SYSTEM SHALL show at most one decimal (e.g. `94.4% ledger`).

## Permitted Paths
- `apps/web/src/features/leaderboard/lib/significance-summary.ts`
- `apps/web/src/features/leaderboard/lib/significance-summary.test.ts`
- `apps/web/src/features/leaderboard/components/ArenaChartPanel.tsx`
- `apps/web/src/features/leaderboard/components/ArenaChartPanel.test.tsx`
- `wiki/entities/leaderboard.md`
- `specs/next-verdict-indicator/SPEC.md`

## Forbidden Red-Line Paths
- `db/migrations/*`
- `.github/workflows/*`

## Verification Commands
- `cd apps/web && pnpm test --maxWorkers=4`
- `pnpm biome check`
- `pnpm --filter web typecheck`
