-- ============================================================================
-- Migration: 20261226030000_create_live_trader_bars.sql
-- Description: Persistent 1-minute bar history for the live-trader candles
--              chart. Engine tape pollers upsert real Alpaca bars here so the
--              web chart can scroll beyond the 60-bar SSE window.
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.live_trader_bars (
    ticker TEXT NOT NULL,
    bar_time TIMESTAMPTZ NOT NULL,
    open NUMERIC(20, 8) NOT NULL,
    high NUMERIC(20, 8) NOT NULL,
    low NUMERIC(20, 8) NOT NULL,
    close NUMERIC(20, 8) NOT NULL,
    volume NUMERIC(24, 8) NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (ticker, bar_time)
);

ALTER TABLE public.live_trader_bars ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Allow public read on live_trader_bars" ON public.live_trader_bars;
CREATE POLICY "Allow public read on live_trader_bars"
    ON public.live_trader_bars FOR SELECT
    USING (true);

DROP POLICY IF EXISTS "Allow service_role full access on live_trader_bars" ON public.live_trader_bars;
CREATE POLICY "Allow service_role full access on live_trader_bars"
    ON public.live_trader_bars FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

GRANT SELECT ON public.live_trader_bars TO anon, authenticated;
GRANT ALL ON public.live_trader_bars TO service_role;
