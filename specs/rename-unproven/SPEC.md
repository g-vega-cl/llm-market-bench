# Rename NO EDGE verdict label to UNPROVEN

## Objective
Display the stored `NO EDGE` trust-audit verdict as `UNPROVEN` wherever a visitor sees a verdict, so a positive-excess book is not labelled as having no edge.

## Metric
Targeted vitest tests pass for the label map, trust-audits table, and Arena significance banner; no user-facing `NO EDGE` / `No Edge` string remains.

## Invariants
- Stored verdict enum `NO EDGE` in `portfolio_trust_audits`, API payloads, and engine logic is unchanged.
- `VERDICT_TIER`, Arena eligibility, ranking, and sort behaviour are unchanged.
- `PROMOTED`, `COLLECTING DATA`, and `DECAYING` labels are unchanged.

## Simplest Acceptable Version
Add a `VERDICT_LABEL` display map beside `VERDICT_TIER` in `arena-timeline.ts` and read it in the table verdict cell/filter option and the Arena banner count.

## Non-goals
- No database migration or engine change.
- No rework of the `p_seq` / `q_bh` explanation copy.

## Acceptance Criteria
- WHEN a row's verdict is `NO EDGE`, THE SYSTEM SHALL render `UNPROVEN` in the Verdict Gate column.
- WHEN the verdict filter offers the state, THE SYSTEM SHALL label it `UNPROVEN (n)` while keeping the option value `NO EDGE`.
- WHEN the Arena banner counts that state, THE SYSTEM SHALL render `n UNPROVEN`.
- WHEN any other verdict renders, THE SYSTEM SHALL keep its existing label.

## Permitted Paths
- `apps/web/src/features/leaderboard/lib/arena-timeline.ts`
- `apps/web/src/features/leaderboard/lib/arena-timeline.test.ts`
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.tsx`
- `apps/web/src/features/leaderboard/components/PortfolioTrustAuditsTable.test.tsx`
- `apps/web/src/features/leaderboard/components/ArenaChartPanel.tsx`
- `apps/web/src/features/leaderboard/components/ArenaChartPanel.test.tsx`
- `apps/web/src/features/leaderboard/components/CohortDistributionPlot.tsx`
- `apps/web/src/features/leaderboard/components/CohortDistributionPlot.test.tsx`

## Forbidden Red-Line Paths
- `db/migrations/*`
- `apps/engine/audit/strategy_trust.py`
- `packages/database/index.ts`

## Verification Commands
- `pnpm --filter web typecheck`
- `cd apps/web && npx vitest run src/features/leaderboard/lib/arena-timeline.test.ts src/features/leaderboard/components/PortfolioTrustAuditsTable.test.tsx src/features/leaderboard/components/ArenaChartPanel.test.tsx`
