-- ============================================================================
-- Migration: 20261215200000_restore_daily_session_long_only.sql
-- Route A: the `trades` ledger is the single source for SHORT legs.
-- The uncommitted 20261215180000 migration (applied in this DB) switched
-- `open_daily_session_leg` to write SHORT legs as negative
-- `portfolio_positions` rows. Under the ledger model a SHORT/COVER pair is
-- already an open leg in `trades`, and every valuation path reads it from
-- there; writing it to `portfolio_positions` as well would double-count it.
-- Restore the long-only position write (identical to 20261204190000) and keep
-- the service_role-only grants from 20261213180000.
-- ============================================================================

BEGIN;

CREATE OR REPLACE FUNCTION public.open_daily_session_leg(
    p_portfolio_id UUID,
    p_trade_id UUID,
    p_ticker TEXT,
    p_signal TEXT,
    p_quantity INTEGER,
    p_price NUMERIC,
    p_executed_at TIMESTAMPTZ,
    p_alpaca_status TEXT,
    p_perf_date DATE
) RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_cash NUMERIC;
    v_existing UUID;
    v_new_cash NUMERIC;
BEGIN
    IF p_signal NOT IN ('BUY', 'SHORT') THEN
        RAISE EXCEPTION 'open_daily_session_leg: unsupported signal %', p_signal;
    END IF;
    IF p_quantity <= 0 OR p_price <= 0 THEN
        RAISE EXCEPTION 'open_daily_session_leg: quantity and price must be positive';
    END IF;

    SELECT id INTO v_existing FROM public.trades WHERE id = p_trade_id;
    IF FOUND THEN
        SELECT cash_balance INTO v_cash FROM public.portfolios WHERE id = p_portfolio_id;
        RETURN jsonb_build_object('already', TRUE, 'cash_balance', v_cash);
    END IF;

    SELECT cash_balance INTO v_cash FROM public.portfolios WHERE id = p_portfolio_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'open_daily_session_leg: portfolio % not found', p_portfolio_id;
    END IF;

    v_new_cash := CASE WHEN p_signal = 'BUY' THEN v_cash - (p_quantity * p_price) ELSE v_cash END;

    INSERT INTO public.trades (
        id, portfolio_id, ticker, signal, quantity, price, total_cost,
        alpaca_status, executed_at, reasoning
    ) VALUES (
        p_trade_id, p_portfolio_id, p_ticker, p_signal, p_quantity, p_price,
        p_quantity * p_price, p_alpaca_status, p_executed_at,
        'session-entry:cash:' || to_char(v_new_cash, 'FM999999999990.00')
    );

    UPDATE public.portfolios
       SET cash_balance = v_new_cash,
           buying_power = v_new_cash,
           excess_liquidity = v_new_cash,
           last_updated_at = now()
     WHERE id = p_portfolio_id;

    IF p_signal = 'BUY' THEN
        INSERT INTO public.portfolio_positions (portfolio_id, ticker, quantity, average_cost_basis, last_updated_at)
        VALUES (p_portfolio_id, p_ticker, p_quantity, p_price, now())
        ON CONFLICT (portfolio_id, ticker)
        DO UPDATE SET quantity = EXCLUDED.quantity,
                      average_cost_basis = EXCLUDED.average_cost_basis,
                      last_updated_at = now();
    END IF;

    INSERT INTO public.portfolio_performance (portfolio_id, date, total_equity, cash_balance, buying_power, sma, realized)
    VALUES (p_portfolio_id, p_perf_date, v_cash, v_new_cash, v_new_cash, 0, v_new_cash)
    ON CONFLICT (portfolio_id, date)
    DO UPDATE SET cash_balance = EXCLUDED.cash_balance,
                  buying_power = EXCLUDED.buying_power,
                  realized = EXCLUDED.realized;

    RETURN jsonb_build_object('already', FALSE, 'cash_balance', v_new_cash);
END;
$$;

REVOKE ALL ON FUNCTION public.open_daily_session_leg(UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, TIMESTAMPTZ, TEXT, DATE)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.open_daily_session_leg(UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, TIMESTAMPTZ, TEXT, DATE)
    TO service_role;

NOTIFY pgrst, 'reload schema';

COMMIT;
