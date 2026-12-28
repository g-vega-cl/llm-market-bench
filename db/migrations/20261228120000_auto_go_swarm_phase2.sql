-- ============================================================================
-- Migration: 20261228120000_auto_go_swarm_phase2.sql
--
-- Phase 2 foundation for the Auto-Go Research Swarm (30 total slots):
--   Add isolated `public.swarm_predictions` table for the 10 predictor slots
--   (4 daily SPY, 2 daily TLT, 2 daily 3-up/3-down stock pickers, 2 weekly
--   sector predictors) with RLS and explicit PostgREST read grants so `/swarm`
--   can display predictions, hit rates, and Brier scores without ever writing
--   to main `daily_predictions`, `daily_stock_baskets`, or `sector_predictions`.
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.swarm_predictions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id TEXT NOT NULL REFERENCES public.swarm_slots(owner_id) ON DELETE CASCADE,
    portfolio_id UUID REFERENCES public.portfolios(id) ON DELETE SET NULL,
    lane TEXT NOT NULL
        CHECK (lane IN ('daily_spy', 'daily_tlt', 'daily_picks', 'weekly_sector')),
    epoch_number INTEGER NOT NULL DEFAULT 1 CHECK (epoch_number >= 1),
    target_date DATE NOT NULL,
    ticker TEXT NOT NULL,
    direction TEXT NOT NULL
        CHECK (direction IN ('UP', 'DOWN', 'HOLD', 'LONG_SHORT')),
    confidence NUMERIC(5, 2) NOT NULL DEFAULT 50.00
        CHECK (confidence >= 0 AND confidence <= 100),
    payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    prompt_variant_tag TEXT,
    entry_price NUMERIC(14, 4),
    exit_price NUMERIC(14, 4),
    actual_return_pct NUMERIC(10, 4),
    is_correct BOOLEAN,
    brier_score NUMERIC(6, 4),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'entered', 'settled', 'flat', 'error')),
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    settled_at TIMESTAMPTZ,
    UNIQUE (owner_id, target_date)
);

CREATE INDEX IF NOT EXISTS idx_swarm_predictions_owner_date
    ON public.swarm_predictions (owner_id, target_date DESC);

CREATE INDEX IF NOT EXISTS idx_swarm_predictions_lane_status
    ON public.swarm_predictions (lane, status, target_date DESC);

ALTER TABLE public.swarm_predictions ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Public read access for swarm_predictions" ON public.swarm_predictions;
CREATE POLICY "Public read access for swarm_predictions"
    ON public.swarm_predictions FOR SELECT
    USING (true);

DROP POLICY IF EXISTS "Service role write access for swarm_predictions" ON public.swarm_predictions;
CREATE POLICY "Service role write access for swarm_predictions"
    ON public.swarm_predictions FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

GRANT SELECT ON public.swarm_predictions TO anon, authenticated;
GRANT ALL ON public.swarm_predictions TO service_role;
