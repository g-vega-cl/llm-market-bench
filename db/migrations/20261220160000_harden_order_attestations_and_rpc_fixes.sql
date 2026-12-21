-- ============================================================================
-- Migration: 20261220160000_harden_order_attestations_and_rpc_fixes.sql
--
-- 1. Constrain public.order_attestations.status via CHECK (NOT VALID for safe
--    online rollout) covering every state written by the engine/reconciler.
-- 2. Add a monotonic BEFORE UPDATE trigger preventing terminal FILLED receipts
--    from being downgraded to SUBMITTED / PENDING_OPEN / SUBMITTING / ERROR.
-- 3. Fix close_daily_session_leg realized_pnl_pct to divide by entry cost basis
--    rather than exit notional, preserving the exact 15-arg signature,
--    SECURITY DEFINER, search_path, and service_role-only grants.
-- ============================================================================

ALTER TABLE public.order_attestations
    DROP CONSTRAINT IF EXISTS chk_order_attestations_status;

ALTER TABLE public.order_attestations
    ADD CONSTRAINT chk_order_attestations_status CHECK (
        status IN (
            'PENDING_OPEN',
            'SUBMITTING',
            'SUBMITTED',
            'FILLED',
            'CANCELED',
            'EXPIRED',
            'REJECTED',
            'ERROR',
            'DISABLED',
            'ABANDONED',
            'SUPERSEDED',
            'DUPLICATE',
            'UNKNOWN',
            'NO_MIRROR',
            'SKIPPED_NO_POSITION',
            'BACKFILLED'
        )
    ) NOT VALID;

CREATE OR REPLACE FUNCTION public.prevent_order_attestation_filled_downgrade()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public
AS $$
BEGIN
    IF OLD.status = 'FILLED' AND NEW.status IS DISTINCT FROM 'FILLED' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_order_attestations_prevent_filled_downgrade
    ON public.order_attestations;

CREATE TRIGGER trg_order_attestations_prevent_filled_downgrade
    BEFORE UPDATE ON public.order_attestations
    FOR EACH ROW
    EXECUTE FUNCTION public.prevent_order_attestation_filled_downgrade();

-- ---------------------------------------------------------------------------
-- Fix close_daily_session_leg realized_pnl_pct denominator (entry cost basis)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.close_daily_session_leg(
    p_portfolio_id UUID,
    p_trade_id UUID,
    p_entry_id UUID,
    p_ticker TEXT,
    p_signal TEXT,
    p_quantity INTEGER,
    p_price NUMERIC,
    p_realized NUMERIC,
    p_credit NUMERIC,
    p_executed_at TIMESTAMPTZ,
    p_alpaca_status TEXT,
    p_perf_date DATE,
    p_clear_position BOOLEAN,
    p_reasoning TEXT DEFAULT NULL,
    p_reasoning_source TEXT DEFAULT NULL
) RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_cash NUMERIC;
    v_existing trades%ROWTYPE;
    v_new_cash NUMERIC;
    v_entry_cost NUMERIC;
    v_basis NUMERIC;
    v_pct NUMERIC;
BEGIN
    IF p_signal NOT IN ('SELL', 'COVER') THEN
        RAISE EXCEPTION 'close_daily_session_leg: unsupported signal %', p_signal;
    END IF;

    SELECT * INTO v_existing FROM public.trades WHERE id = p_trade_id;
    IF FOUND THEN
        SELECT cash_balance INTO v_cash FROM public.portfolios WHERE id = p_portfolio_id;
        RETURN jsonb_build_object(
            'already', TRUE,
            'realized_pnl', v_existing.realized_pnl,
            'cash_balance', v_cash
        );
    END IF;

    SELECT cash_balance INTO v_cash FROM public.portfolios WHERE id = p_portfolio_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'close_daily_session_leg: portfolio % not found', p_portfolio_id;
    END IF;

    IF p_entry_id IS NOT NULL THEN
        SELECT COALESCE(NULLIF(total_cost, 0), price * quantity)
          INTO v_entry_cost
          FROM public.trades
         WHERE id = p_entry_id
           AND portfolio_id = p_portfolio_id;
    END IF;

    v_basis := CASE
        WHEN v_entry_cost IS NOT NULL AND v_entry_cost > 0 THEN v_entry_cost
        WHEN p_signal = 'SELL' AND p_quantity > 0 AND (p_quantity * p_price - p_realized) > 0
            THEN (p_quantity * p_price - p_realized)
        WHEN p_signal = 'COVER' AND p_quantity > 0 AND (p_quantity * p_price + p_realized) > 0
            THEN (p_quantity * p_price + p_realized)
        ELSE NULL
    END;

    v_pct := CASE
        WHEN v_basis IS NOT NULL AND v_basis > 0 THEN (p_realized / v_basis) * 100
        ELSE 0
    END;
    v_new_cash := v_cash + p_credit;

    INSERT INTO public.trades (
        id, portfolio_id, ticker, signal, quantity, price, total_cost,
        realized_pnl, realized_pnl_pct, alpaca_status, executed_at,
        ledger_note, reasoning, reasoning_source
    ) VALUES (
        p_trade_id, p_portfolio_id, p_ticker, p_signal, p_quantity, p_price,
        p_quantity * p_price, p_realized, v_pct, p_alpaca_status, p_executed_at,
        'session-exit:credited', p_reasoning, p_reasoning_source
    );

    UPDATE public.portfolios
       SET cash_balance = v_new_cash,
           total_equity = v_new_cash,
           realized = v_new_cash,
           buying_power = v_new_cash,
           excess_liquidity = v_new_cash,
           last_updated_at = now()
     WHERE id = p_portfolio_id;

    IF p_entry_id IS NOT NULL THEN
        UPDATE public.trades
           SET realized_pnl = p_realized,
               realized_pnl_pct = v_pct
         WHERE id = p_entry_id
           AND portfolio_id = p_portfolio_id
           AND realized_pnl IS NULL;
    END IF;

    IF p_clear_position THEN
        DELETE FROM public.portfolio_positions
         WHERE portfolio_id = p_portfolio_id AND ticker = p_ticker;
    END IF;

    INSERT INTO public.portfolio_performance (portfolio_id, date, total_equity, cash_balance, buying_power, sma, realized)
    VALUES (p_portfolio_id, p_perf_date, v_new_cash, v_new_cash, v_new_cash, 0, v_new_cash)
    ON CONFLICT (portfolio_id, date)
    DO UPDATE SET total_equity = EXCLUDED.total_equity,
                  cash_balance = EXCLUDED.cash_balance,
                  buying_power = EXCLUDED.buying_power,
                  realized = EXCLUDED.realized;

    RETURN jsonb_build_object('already', FALSE, 'realized_pnl', p_realized, 'cash_balance', v_new_cash);
END;
$$;

ALTER FUNCTION public.close_daily_session_leg(UUID, UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, DATE, BOOLEAN, TEXT, TEXT)
    SET search_path = public;
REVOKE ALL ON FUNCTION public.close_daily_session_leg(UUID, UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, DATE, BOOLEAN, TEXT, TEXT)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.close_daily_session_leg(UUID, UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, DATE, BOOLEAN, TEXT, TEXT)
    TO service_role;

NOTIFY pgrst, 'reload schema';
