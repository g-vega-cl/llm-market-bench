-- ============================================================================
-- Migration: 20261229220714_allow_hold_daily_predictions.sql
--
-- Allow the confidence gate's HOLD direction to persist in daily_predictions.
-- The Nov 9 allow-hold migration also replaces get_llm_leaderboard_metrics with
-- a body that later migrations have superseded, so it must not be replayed on
-- production. This migration changes only the predicted_direction constraint.
-- ============================================================================

DO $$
DECLARE
    chk_name TEXT;
BEGIN
    SELECT conname INTO chk_name
    FROM pg_constraint
    WHERE conrelid = 'public.daily_predictions'::regclass
      AND contype = 'c'
      AND pg_get_constraintdef(oid) LIKE '%predicted_direction%';

    IF chk_name IS NOT NULL THEN
        EXECUTE 'ALTER TABLE public.daily_predictions DROP CONSTRAINT ' || quote_ident(chk_name);
    END IF;
END $$;

ALTER TABLE public.daily_predictions
    ADD CONSTRAINT daily_predictions_predicted_direction_check
    CHECK (predicted_direction IN ('UP', 'DOWN', 'HOLD'));

NOTIFY pgrst, 'reload schema';
