-- ============================================================================
-- Migration: 20261224103000_etoro_orders.sql
--
-- Dedicated execution ledger for eToro mirror orders (demo and real modes).
-- Tracks exact eToro positionIDs opened by Benchify so exits close strictly
-- our own managed positions and never touch pre-existing personal positions.
-- Service-role only: never expose real-money execution rows to anon/auth.
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.etoro_orders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trade_id UUID NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('demo', 'real')),
    owner_id TEXT NOT NULL,
    source_ticker TEXT NOT NULL,
    source_signal TEXT NOT NULL CHECK (source_signal IN ('BUY', 'SELL', 'SHORT', 'COVER')),
    execution_ticker TEXT NOT NULL,
    execution_action TEXT NOT NULL CHECK (execution_action IN ('OPEN_LONG', 'CLOSE_POSITION')),
    instrument_id BIGINT,
    x_request_id UUID NOT NULL,
    amount_usd NUMERIC(14, 2),
    units NUMERIC(18, 8),
    remaining_units NUMERIC(18, 8),
    remaining_amount_usd NUMERIC(14, 2),
    fill_price NUMERIC(14, 6),
    etoro_order_id BIGINT,
    etoro_position_id BIGINT,
    parent_order_row_id UUID REFERENCES public.etoro_orders(id),
    closed_at TIMESTAMPTZ,
    status TEXT NOT NULL CHECK (
        status IN ('SUBMITTING', 'SUBMITTED', 'FILLED', 'REJECTED', 'SKIPPED', 'ERROR')
    ),
    error_code INTEGER,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (trade_id, mode)
);

CREATE INDEX IF NOT EXISTS idx_etoro_orders_open_positions
    ON public.etoro_orders (mode, owner_id, source_ticker)
    WHERE execution_action = 'OPEN_LONG' AND status = 'FILLED' AND closed_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_etoro_orders_pending
    ON public.etoro_orders (mode, status, created_at)
    WHERE status IN ('SUBMITTING', 'SUBMITTED');

ALTER TABLE public.etoro_orders ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "etoro_orders_service_role_all" ON public.etoro_orders;
CREATE POLICY "etoro_orders_service_role_all"
    ON public.etoro_orders
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

REVOKE ALL ON public.etoro_orders FROM PUBLIC, anon, authenticated;
GRANT ALL ON public.etoro_orders TO service_role;
