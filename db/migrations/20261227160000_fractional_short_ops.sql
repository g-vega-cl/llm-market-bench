-- ============================================================================
-- Migration: 20261227160000_fractional_short_ops.sql
--
-- Widen atomic SHORT / COVER RPCs (`open_system_short`, `close_system_short`)
-- from INTEGER to NUMERIC(18, 8) and add optional `p_reasoning_trace` so both
-- integer equity books (SPY, system portfolios) and 24/7 fractional crypto
-- books (`live-btc-trader`, `live-btc-jev`) share the same atomic short ledger.
--
-- Invariants:
--   - `portfolio_positions` stays long-only (`quantity >= 0`).
--   - Open shorts remain `trades` rows with `signal = 'SHORT'` and
--     `realized_pnl IS NULL`, closed symmetrically by `COVER`.
--   - Both functions remain SECURITY DEFINER, search_path = public, and
--     executable by service_role only.
-- ============================================================================

DROP FUNCTION IF EXISTS public.open_system_short(
    UUID, UUID, TEXT, INTEGER, NUMERIC, TIMESTAMPTZ, TEXT, TEXT, TEXT
);
DROP FUNCTION IF EXISTS public.open_system_short(
    UUID, UUID, TEXT, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, TEXT, TEXT, TEXT
);

CREATE OR REPLACE FUNCTION public.open_system_short(
    p_portfolio_id UUID,
    p_trade_id UUID,
    p_ticker TEXT,
    p_quantity NUMERIC,
    p_price NUMERIC,
    p_executed_at TIMESTAMPTZ,
    p_alpaca_status TEXT DEFAULT NULL,
    p_reasoning TEXT DEFAULT NULL,
    p_reasoning_source TEXT DEFAULT NULL,
    p_reasoning_trace TEXT DEFAULT NULL
) RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_cash NUMERIC;
    v_reserved NUMERIC := 0;
    v_available NUMERIC := 0;
    v_qty NUMERIC(18, 8);
    v_notional NUMERIC;
    v_sym TEXT := UPPER(TRIM(COALESCE(p_ticker, '')));
    v_existing UUID;
BEGIN
    IF v_sym = ''
        OR p_quantity IS NULL
        OR p_quantity = 'NaN'::numeric
        OR p_quantity <= 0
        OR p_price IS NULL
        OR p_price = 'NaN'::numeric
        OR p_price <= 0
    THEN
        RAISE EXCEPTION 'open_system_short: invalid ticker, quantity, or price';
    END IF;

    v_qty := ROUND(p_quantity, 8);
    IF v_qty <= 0 THEN
        RAISE EXCEPTION 'open_system_short: rounded quantity must be positive';
    END IF;

    SELECT cash_balance INTO v_cash
      FROM public.portfolios
     WHERE id = p_portfolio_id
       FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'open_system_short: portfolio % not found', p_portfolio_id;
    END IF;

    SELECT id INTO v_existing FROM public.trades WHERE id = p_trade_id;
    IF FOUND THEN
        RETURN jsonb_build_object(
            'ok', TRUE,
            'already', TRUE,
            'trade_id', p_trade_id,
            'cash_balance', v_cash
        );
    END IF;

    WITH cover_totals AS (
        SELECT UPPER(TRIM(ticker)) AS ticker, COALESCE(SUM(quantity), 0) AS covered_qty
          FROM public.trades
         WHERE portfolio_id = p_portfolio_id
           AND signal = 'COVER'
           AND quantity > 0
         GROUP BY UPPER(TRIM(ticker))
    ),
    short_lots AS (
        SELECT
            UPPER(TRIM(ticker)) AS ticker,
            quantity,
            price,
            realized_pnl,
            SUM(quantity) OVER (
                PARTITION BY UPPER(TRIM(ticker))
                ORDER BY executed_at ASC, id ASC
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
            ) AS cum_short_qty
          FROM public.trades
         WHERE portfolio_id = p_portfolio_id
           AND signal = 'SHORT'
           AND quantity > 0
    )
    SELECT COALESCE(SUM(
        LEAST(s.quantity, GREATEST(0, s.cum_short_qty - COALESCE(c.covered_qty, 0))) * s.price
    ), 0)
      INTO v_reserved
      FROM short_lots s
      LEFT JOIN cover_totals c ON c.ticker = s.ticker
     WHERE s.realized_pnl IS NULL;

    v_notional := v_qty * p_price;
    v_available := GREATEST(0, COALESCE(v_cash, 0) - v_reserved);

    IF v_notional > v_available + 0.000001 THEN
        RETURN jsonb_build_object(
            'ok', FALSE,
            'reason', 'insufficient_deployable_cash',
            'available', v_available,
            'reserved', v_reserved,
            'notional', v_notional,
            'cash_balance', v_cash
        );
    END IF;

    INSERT INTO public.trades (
        id, portfolio_id, ticker, signal, quantity, price, total_cost,
        executed_at, reasoning, reasoning_source, reasoning_trace, alpaca_status
    ) VALUES (
        p_trade_id, p_portfolio_id, v_sym, 'SHORT', v_qty, p_price, v_notional,
        p_executed_at, p_reasoning, p_reasoning_source, p_reasoning_trace, p_alpaca_status
    );

    RETURN jsonb_build_object(
        'ok', TRUE,
        'already', FALSE,
        'trade_id', p_trade_id,
        'cash_balance', v_cash,
        'reserved', v_reserved + v_notional
    );
END;
$$;

ALTER FUNCTION public.open_system_short(UUID, UUID, TEXT, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, TEXT, TEXT, TEXT)
    SET search_path = public;
REVOKE ALL ON FUNCTION public.open_system_short(UUID, UUID, TEXT, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, TEXT, TEXT, TEXT)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.open_system_short(UUID, UUID, TEXT, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, TEXT, TEXT, TEXT)
    TO service_role;

DROP FUNCTION IF EXISTS public.close_system_short(
    UUID, UUID, UUID, TEXT, INTEGER, NUMERIC, TIMESTAMPTZ, TEXT, TEXT, TEXT
);
DROP FUNCTION IF EXISTS public.close_system_short(
    UUID, UUID, UUID, TEXT, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, TEXT, TEXT, TEXT
);

CREATE OR REPLACE FUNCTION public.close_system_short(
    p_portfolio_id UUID,
    p_cover_trade_id UUID,
    p_short_trade_id UUID,
    p_ticker TEXT,
    p_quantity NUMERIC,
    p_price NUMERIC,
    p_executed_at TIMESTAMPTZ,
    p_alpaca_status TEXT DEFAULT NULL,
    p_reasoning TEXT DEFAULT NULL,
    p_reasoning_source TEXT DEFAULT NULL,
    p_reasoning_trace TEXT DEFAULT NULL
) RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_cash NUMERIC;
    v_new_cash NUMERIC;
    v_qty NUMERIC(18, 8);
    v_existing trades%ROWTYPE;
    v_short trades%ROWTYPE;
    v_realized_pnl NUMERIC;
    v_realized_pnl_pct NUMERIC;
    v_has_open_longs BOOLEAN := FALSE;
    v_sym TEXT := UPPER(TRIM(COALESCE(p_ticker, '')));
BEGIN
    IF v_sym = ''
        OR p_quantity IS NULL
        OR p_quantity = 'NaN'::numeric
        OR p_quantity <= 0
        OR p_price IS NULL
        OR p_price = 'NaN'::numeric
        OR p_price <= 0
    THEN
        RAISE EXCEPTION 'close_system_short: invalid ticker, quantity, or price';
    END IF;

    v_qty := ROUND(p_quantity, 8);

    SELECT cash_balance INTO v_cash
      FROM public.portfolios
     WHERE id = p_portfolio_id
       FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'close_system_short: portfolio % not found', p_portfolio_id;
    END IF;

    SELECT * INTO v_existing FROM public.trades WHERE id = p_cover_trade_id;
    IF FOUND THEN
        RETURN jsonb_build_object(
            'ok', TRUE,
            'already', TRUE,
            'trade_id', p_cover_trade_id,
            'realized_pnl', v_existing.realized_pnl,
            'cash_balance', v_cash
        );
    END IF;

    SELECT * INTO v_short
      FROM public.trades
     WHERE id = p_short_trade_id
       AND portfolio_id = p_portfolio_id
       AND signal = 'SHORT'
       FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'close_system_short: short trade % not found for portfolio %', p_short_trade_id, p_portfolio_id;
    END IF;

    IF UPPER(TRIM(v_short.ticker)) <> v_sym THEN
        RAISE EXCEPTION 'close_system_short: ticker mismatch (% vs %)', v_sym, v_short.ticker;
    END IF;

    IF ABS(v_qty - v_short.quantity) > 0.000000005 THEN
        RAISE EXCEPTION 'close_system_short: cover quantity % does not match short quantity %', v_qty, v_short.quantity;
    END IF;

    IF v_short.realized_pnl IS NOT NULL THEN
        RETURN jsonb_build_object(
            'ok', FALSE,
            'reason', 'already_closed',
            'trade_id', p_short_trade_id,
            'cash_balance', v_cash
        );
    END IF;

    v_realized_pnl := (v_short.price - p_price) * v_short.quantity;
    v_realized_pnl_pct := CASE
        WHEN v_short.price > 0 THEN ((v_short.price - p_price) / v_short.price) * 100
        ELSE 0
    END;
    v_new_cash := COALESCE(v_cash, 0) + v_realized_pnl;

    SELECT EXISTS (
        SELECT 1
          FROM public.portfolio_positions
         WHERE portfolio_id = p_portfolio_id
           AND quantity > 0
    ) INTO v_has_open_longs;

    UPDATE public.trades
       SET realized_pnl = v_realized_pnl,
           realized_pnl_pct = v_realized_pnl_pct
     WHERE id = p_short_trade_id
       AND portfolio_id = p_portfolio_id
       AND realized_pnl IS NULL;

    UPDATE public.portfolios
       SET cash_balance = v_new_cash,
           buying_power = v_new_cash,
           excess_liquidity = v_new_cash,
           realized = CASE WHEN v_has_open_longs THEN realized ELSE v_new_cash END,
           last_updated_at = now()
     WHERE id = p_portfolio_id;

    INSERT INTO public.trades (
        id, portfolio_id, ticker, signal, quantity, price, total_cost,
        realized_pnl, realized_pnl_pct, executed_at, reasoning, reasoning_source, reasoning_trace, alpaca_status
    ) VALUES (
        p_cover_trade_id, p_portfolio_id, v_sym, 'COVER', v_short.quantity, p_price, v_short.quantity * p_price,
        v_realized_pnl, v_realized_pnl_pct, p_executed_at, p_reasoning, p_reasoning_source, p_reasoning_trace, p_alpaca_status
    );

    RETURN jsonb_build_object(
        'ok', TRUE,
        'already', FALSE,
        'trade_id', p_cover_trade_id,
        'realized_pnl', v_realized_pnl,
        'realized_pnl_pct', v_realized_pnl_pct,
        'cash_balance', v_new_cash
    );
END;
$$;

ALTER FUNCTION public.close_system_short(UUID, UUID, UUID, TEXT, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, TEXT, TEXT, TEXT)
    SET search_path = public;
REVOKE ALL ON FUNCTION public.close_system_short(UUID, UUID, UUID, TEXT, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, TEXT, TEXT, TEXT)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.close_system_short(UUID, UUID, UUID, TEXT, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, TEXT, TEXT, TEXT)
    TO service_role;

NOTIFY pgrst, 'reload schema';
