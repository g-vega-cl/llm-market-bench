-- ============================================================================
-- Migration: 20261216190000_add_portfolio_open_equity.sql
--
-- Persist the session-open equity mark on each daily portfolio snapshot so the
-- since-open P&L is available without reconstructing it from per-ticker opens.
-- Written once per portfolio/day (first capture in the open window), never
-- overwritten by later intraday marks.
-- ============================================================================

BEGIN;

ALTER TABLE public.portfolio_performance
    ADD COLUMN IF NOT EXISTS open_equity NUMERIC;

COMMENT ON COLUMN public.portfolio_performance.open_equity IS
    'Session-open equity; captured once per portfolio and trading day and preserved through later intraday snapshot upserts.';

NOTIFY pgrst, 'reload schema';

COMMIT;
