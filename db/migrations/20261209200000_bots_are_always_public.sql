-- ============================================================================
-- Migration: 20261209200000_bots_are_always_public.sql
-- Description:
--   Bots have no privacy switch. Backfill every existing row public and add a
--   CHECK constraint so a future insert or update cannot store is_public =
--   FALSE. The column stays because the RLS SELECT policy and every
--   leaderboard RPC read it; it is now a constant-true flag, not an owner
--   setting.
--
--   One legacy "2-Stage Research -> Trade Decision" row predates the
--   single-stage rule. `strategy_recipes_single_stage_check` was added NOT
--   VALID, but a NOT VALID check is still enforced on UPDATE, so backfilling
--   that row would abort. Retire it with `archived_at` (the product's remaining
--   way to keep a row out of public surfaces) and re-add the single-stage check
--   NOT VALID around the backfill, preserving its intent for new rows without
--   validating the legacy violation.
-- ============================================================================

ALTER TABLE public.strategy_recipes
    DROP CONSTRAINT IF EXISTS strategy_recipes_single_stage_check;

-- Archive the one unsupported multi-stage graph (the legacy system row) now
-- that publication is no longer the hiding mechanism. Archived rows stay out
-- of the gallery, prompts library and leaderboard through their existing
-- filters. Scoped by name and system owner so no user bot is ever archived by
-- a shape predicate.
UPDATE public.strategy_recipes
SET archived_at = COALESCE(archived_at, NOW()),
    is_live = FALSE,
    turbo_expires_at = NULL
WHERE archived_at IS NULL
  AND user_id = '00000000-0000-0000-0000-000000000000'
  AND name = '2-Stage Research -> Trade Decision'
  AND jsonb_typeof(graph_json -> 'stages') = 'array'
  AND jsonb_array_length(graph_json -> 'stages') <> 1;

UPDATE public.strategy_recipes
SET is_public = TRUE
WHERE is_public IS DISTINCT FROM TRUE;

ALTER TABLE public.strategy_recipes
    ALTER COLUMN is_public SET DEFAULT TRUE;

ALTER TABLE public.strategy_recipes
    ADD CONSTRAINT strategy_recipes_single_stage_check
    CHECK (
        jsonb_typeof(graph_json -> 'stages') IS NULL
        OR jsonb_array_length(graph_json -> 'stages') = 1
    ) NOT VALID;

ALTER TABLE public.strategy_recipes
    DROP CONSTRAINT IF EXISTS strategy_recipes_public_only;

ALTER TABLE public.strategy_recipes
    ADD CONSTRAINT strategy_recipes_public_only CHECK (is_public);

-- Archived rows keep is_public = TRUE (the flag is now constant), so the anon
-- read policy must use archived_at to keep a removed bot out of direct REST
-- reads. App-level queries already filter archived_at; this closes the gap.
DROP POLICY IF EXISTS "Allow public read on templates and public recipes"
    ON public.strategy_recipes;
CREATE POLICY "Allow public read on templates and public recipes"
    ON public.strategy_recipes FOR SELECT
    USING ((is_public = TRUE AND archived_at IS NULL) OR is_template = TRUE);

NOTIFY pgrst, 'reload schema';
