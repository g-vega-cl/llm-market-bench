-- ============================================================================
-- Migration: 20261204190000_atomic_daily_session_legs.sql
-- Description: One transaction per daily-session leg. The lane used to write a
--              trade, move cash, stamp the entry and clear the position as four
--              separate PostgREST calls; a failure between any two left a book
--              that disagreed with itself, and the recovery needed a marker, a
--              compare-and-set and a sweep to guess its way back. A losing close
--              larger than residual cash could not even be represented once the
--              balance was clamped at zero.
--
--              These two functions move the whole leg into one statement
--              sequence: the trade row, the cash delta (under a row lock, so a
--              concurrent writer cannot lose an update), the entry stamp, the
--              position and the session snapshot commit together or not at all.
--              The deterministic leg id is the idempotency claim: a second
--              caller gets the first caller's numbers and writes nothing.
-- ============================================================================

BEGIN;

-- Open a leg: insert the entry trade, debit the cash (long only) and create the
-- position (long only), atomically.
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

    -- Cash moves; equity keeps carrying the position until the marks loop moves it.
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

-- Close a leg: insert the exit trade, apply the cash delta, stamp the entry and
-- clear the position, atomically. `p_credit` is the cash delta, which is the full
-- proceeds for a long and the realized PnL for a virtual short.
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
    p_clear_position BOOLEAN
) RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_cash NUMERIC;
    v_existing trades%ROWTYPE;
    v_new_cash NUMERIC;
    v_pct NUMERIC;
BEGIN
    IF p_signal NOT IN ('SELL', 'COVER') THEN
        RAISE EXCEPTION 'close_daily_session_leg: unsupported signal %', p_signal;
    END IF;

    -- The deterministic leg id is the claim, not a suggestion: a retry returns the
    -- first caller's numbers instead of paying the same leg twice.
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

    v_pct := CASE
        WHEN p_quantity > 0 AND p_price > 0 THEN (p_realized / (p_quantity * p_price)) * 100
        ELSE 0
    END;
    v_new_cash := v_cash + p_credit;

    INSERT INTO public.trades (
        id, portfolio_id, ticker, signal, quantity, price, total_cost,
        realized_pnl, realized_pnl_pct, alpaca_status, executed_at, reasoning
    ) VALUES (
        p_trade_id, p_portfolio_id, p_ticker, p_signal, p_quantity, p_price,
        p_quantity * p_price, p_realized, v_pct, p_alpaca_status, p_executed_at,
        'session-exit:credited'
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

GRANT EXECUTE ON FUNCTION public.open_daily_session_leg(UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, TIMESTAMPTZ, TEXT, DATE)
    TO service_role, authenticated;
GRANT EXECUTE ON FUNCTION public.close_daily_session_leg(UUID, UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, DATE, BOOLEAN)
    TO service_role, authenticated;

COMMIT;
