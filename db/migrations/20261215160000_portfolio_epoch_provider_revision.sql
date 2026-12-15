-- ============================================================================
-- Migration: 20261215160000_portfolio_epoch_provider_revision.sql
-- Provider-published minor/snapshot revision for each model epoch.
--
-- Stored separately from `model_id` (the configured alias) because inference
-- responses echo the alias: only provider catalogs expose a distinct build code
-- (Gemini `version`, DeepSeek `name`). Populated by
-- `main.py model-epoch --slot <slot>` via core.llm.model_catalog, and backfilled
-- below for the open Gemini / DeepSeek epochs seeded on 2026-12-15. NULL means
-- the provider publishes no separate code or the epoch predates capture.
-- ============================================================================

SET lock_timeout = '3s';

ALTER TABLE public.portfolio_model_epochs
    ADD COLUMN IF NOT EXISTS provider_revision TEXT;

COMMENT ON COLUMN public.portfolio_model_epochs.provider_revision IS
    'Provider-published minor/snapshot revision code for this epoch (e.g. Gemini catalog version or DeepSeek catalog name); NULL when the provider publishes none or the epoch predates capture.';

UPDATE public.portfolio_model_epochs
   SET provider_revision = '3.5-flash-lite-07-2026'
 WHERE model_id = 'gemini-3.5-flash-lite'
   AND ended_at IS NULL
   AND provider_revision IS NULL;

UPDATE public.portfolio_model_epochs
   SET provider_revision = 'DeepSeek-V4.1-Flash'
 WHERE model_id = 'deepseek-flash'
   AND ended_at IS NULL
   AND provider_revision IS NULL;

NOTIFY pgrst, 'reload schema';
