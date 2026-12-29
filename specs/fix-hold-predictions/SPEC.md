# Fix confidence-gated HOLD predictions rejected by daily_predictions

## Objective
Make the production `daily_predictions` schema accept the `HOLD` direction the
confidence gate already emits, using a constraint-only migration that does not
roll back newer leaderboard RPCs.

## Metric
`db/migrations` has a post-leaderboard constraint-only allow-HOLD migration;
the prod primary + MiniPC replica show `CHECK (predicted_direction IN ('UP',
'DOWN', 'HOLD'))`; rolled-back HOLD insert succeeds; hold/migration tests pass.

## Invariants
- HOLD rows still execute no trade in the TLT/SPY session lanes.
- Current `get_llm_leaderboard_metrics` RPC behavior is unchanged.
- Replay of all migrations stays valid and idempotent.
- No historical prediction backfill.

## Simplest Acceptable Version
Add one idempotent SQL migration that drops/re-adds only the
`daily_predictions_predicted_direction_check` constraint, plus a static
contract test requiring it to be newer than the latest leaderboard RPC.

## Non-goals
- Changing the 56% confidence threshold.
- Changing proxy timeouts or fixing the proxy failover logger.
- Backfilling today's missing TLT prediction rows.

## Acceptance Criteria
- WHEN the new migration is applied, THE DATABASE SHALL accept `UP`, `DOWN`,
  and `HOLD` in `daily_predictions.predicted_direction`.
- WHEN the migration is replayed from scratch, THE SCHEMA SHALL remain valid
  with the latest leaderboard RPC intact.
- WHEN a HOLD prediction is produced by the predictor, THE WRITE SHALL succeed
  instead of failing with check constraint `23514`.

## Permitted Paths
- `db/migrations/<new>_allow_hold_daily_predictions.sql`
- `apps/engine/tests/test_daily_predictions_hold_constraint.py`
- `specs/fix-hold-predictions/SPEC.md`

## Forbidden Red-Line Paths
- modifying existing migrations under `db/migrations/`

## Verification Commands
- `cd apps/engine && ./.venv/bin/python3 -m pytest tests/test_daily_predictions_hold_constraint.py tests/test_daily_predictor_hold.py tests/test_migration_sql_contracts.py`
- `./.agents/skills/verify/scripts/verify.sh` (with `ALLOW_REDLINE_EDIT=1`)
