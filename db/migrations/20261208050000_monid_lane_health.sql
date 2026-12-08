-- Monid dead-lane breaker state: a per-lane store clock, an attempt stamp and an escalating
-- pause. Column adds only — no table is created, so the existing RLS grants are unchanged.
--
-- The engine reads this row with `select *` through PostgREST on the primary, so the schema
-- cache must be reloaded here; without the NOTIFY every write of the new columns returns
-- PGRST204 and the breaker silently never persists.

ALTER TABLE public.monid_lane_state
    ADD COLUMN IF NOT EXISTS last_store_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS last_attempt_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS paused_until TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS pause_streak SMALLINT NOT NULL DEFAULT 0;

COMMENT ON COLUMN public.monid_lane_state.last_store_at IS
    'Newest intraday_market_news row this lane stored; the dead-lane breaker''s clock';
COMMENT ON COLUMN public.monid_lane_state.last_attempt_at IS
    'Last cycle that actually ran this lane (a paused lane does not advance it)';
COMMENT ON COLUMN public.monid_lane_state.paused_until IS
    'Dead-lane pause; the lane is skipped while now < paused_until, then retried';
COMMENT ON COLUMN public.monid_lane_state.pause_streak IS
    'Consecutive pauses without a store; drives the 1/2/4/8/16h escalation';

-- Every lane needs a row: the breaker reads `last_store_at` per lane, and reddit/papers have
-- none today. `ON CONFLICT (lane)` needs no new constraint — lane is already the primary key.
INSERT INTO public.monid_lane_state (lane)
VALUES ('news'), ('reddit'), ('papers')
ON CONFLICT (lane) DO NOTHING;

-- Start the clock for rows that predate the column. Guarded so a re-apply cannot un-pause a
-- dead lane or reset a live one.
UPDATE public.monid_lane_state
   SET last_store_at = now(),
       last_attempt_at = now()
 WHERE last_store_at IS NULL;

NOTIFY pgrst, 'reload schema';
