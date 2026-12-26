-- 20261226000000_fractional_crypto_and_market_feeling_ticker.sql
--
-- Enable fractional NUMERIC(18, 8) spot crypto quantities alongside existing integer
-- equity trades, and scope market_feeling rows by (ticker, owner_id) for dual-asset
-- live intraday trading (SPY + BTC/USD).
--
-- Invariants:
--   - public.ledger_anchor_items.quantity is already NUMERIC; integer equity values
--     canonicalize identically under FM999999999999990.99999999.
--   - public.position_pnl is dropped and recreated in the same transaction with
--     security_invoker = true and existing SELECT grants preserved.
--   - public.execute_portfolio_trade remains SECURITY DEFINER, service_role-only.

BEGIN;

-- ---------------------------------------------------------------------------
-- 1. Fractional quantity columns (trades, portfolio_positions, outbox, receipts)
-- ---------------------------------------------------------------------------
DROP VIEW IF EXISTS public.position_pnl;
DROP VIEW IF EXISTS public.attestation_feed;

ALTER TABLE public.portfolio_positions
    ALTER COLUMN quantity TYPE NUMERIC(18, 8) USING quantity::numeric(18, 8);

ALTER TABLE public.trades
    ALTER COLUMN quantity TYPE NUMERIC(18, 8) USING quantity::numeric(18, 8);

ALTER TABLE public.trade_broadcasts
    ALTER COLUMN quantity TYPE NUMERIC(18, 8) USING quantity::numeric(18, 8);

ALTER TABLE public.order_attestations
    ALTER COLUMN attest_qty TYPE NUMERIC(18, 8) USING attest_qty::numeric(18, 8);

CREATE VIEW public.attestation_feed
    WITH (security_invoker = true) AS
SELECT
    (submitted_at AT TIME ZONE 'UTC')::date AS day,
    trade_id,
    client_order_id,
    order_id,
    activity_id,
    symbol,
    side,
    status,
    kind,
    attest_qty,
    filled_qty,
    filled_price,
    submitted_at,
    filled_at,
    refreshed_at,
    duplicate_of
FROM public.order_attestations;

GRANT SELECT ON public.attestation_feed TO anon, authenticated, service_role;

CREATE VIEW public.position_pnl
WITH (security_invoker = true)
AS
SELECT
    p.id AS position_id,
    p.portfolio_id,
    port.owner_id,
    p.ticker,
    p.quantity,
    p.average_cost_basis,
    m.price AS current_price,
    m.fetched_at AS price_fetched_at,
    (COALESCE(m.price, p.average_cost_basis) - p.average_cost_basis) * p.quantity AS unrealized_pnl_usd,
    CASE
        WHEN p.average_cost_basis > 0 THEN ((COALESCE(m.price, p.average_cost_basis) / p.average_cost_basis) - 1) * 100
        ELSE 0
    END AS unrealized_pnl_pct
FROM
    public.portfolio_positions p
JOIN
    public.portfolios port ON p.portfolio_id = port.id
LEFT JOIN
    public.market_data_cache m ON p.ticker = m.ticker;

ALTER VIEW public.position_pnl OWNER TO postgres;
GRANT SELECT ON public.position_pnl TO anon, authenticated, service_role;
COMMENT ON VIEW public.position_pnl IS 'Dynamically calculates unrealized P&L. SECURITY INVOKER enabled.';

-- ---------------------------------------------------------------------------
-- 2. execute_portfolio_trade: accept fractional NUMERIC p_quantity
-- ---------------------------------------------------------------------------
DROP FUNCTION IF EXISTS public.execute_portfolio_trade(
    UUID, TEXT, TEXT, INTEGER, NUMERIC, UUID, TEXT, UUID, JSONB, TEXT, TEXT, TEXT
);
DROP FUNCTION IF EXISTS public.execute_portfolio_trade(
    UUID, TEXT, TEXT, NUMERIC, NUMERIC, UUID, TEXT, UUID, JSONB, TEXT, TEXT, TEXT
);

CREATE OR REPLACE FUNCTION public.execute_portfolio_trade(
    p_portfolio_id UUID,
    p_ticker TEXT,
    p_signal TEXT,
    p_quantity NUMERIC,
    p_price NUMERIC,
    p_decision_id UUID DEFAULT NULL,
    p_reason TEXT DEFAULT NULL,
    p_idempotency_key UUID DEFAULT NULL,
    p_mark_prices JSONB DEFAULT NULL,
    p_alpaca_status TEXT DEFAULT NULL,
    p_reasoning_trace TEXT DEFAULT NULL,
    p_reasoning_source TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_ticker TEXT := UPPER(BTRIM(COALESCE(p_ticker, '')));
    v_signal TEXT := UPPER(BTRIM(COALESCE(p_signal, '')));
    v_alpaca_status TEXT := NULLIF(UPPER(BTRIM(COALESCE(p_alpaca_status, ''))), '');
    v_cash NUMERIC;
    v_sma NUMERIC;
    v_total_equity NUMERIC;
    v_pos_id UUID;
    v_pos_qty NUMERIC(18, 8) := 0;
    v_pos_avg_cost NUMERIC := 0;
    v_exec_qty NUMERIC(18, 8);
    v_total_cost NUMERIC;
    v_new_cash NUMERIC;
    v_new_sma NUMERIC;
    v_new_pos_qty NUMERIC(18, 8) := 0;
    v_new_avg_cost NUMERIC := 0;
    v_realized_pnl NUMERIC := NULL;
    v_realized_pnl_pct NUMERIC := NULL;
    v_positions_cost NUMERIC := 0;
    v_positions_mv NUMERIC := 0;
    v_new_realized NUMERIC;
    v_new_total_equity NUMERIC;
    v_trade_id UUID;
    v_existing RECORD;
BEGIN
    IF v_ticker = '' THEN
        RAISE EXCEPTION 'Ticker must be non-empty';
    END IF;
    IF v_signal NOT IN ('BUY', 'SELL') THEN
        RAISE EXCEPTION 'Invalid trade signal: %', p_signal;
    END IF;
    IF p_quantity IS NULL OR p_quantity = 'NaN'::numeric OR p_quantity <= 0 THEN
        RAISE EXCEPTION 'Quantity must be finite and positive, got %', p_quantity;
    END IF;
    IF p_price IS NULL OR p_price = 'NaN'::numeric OR p_price <= 0 OR p_price > 1000000000 THEN
        RAISE EXCEPTION 'Price must be finite and positive, got %', p_price;
    END IF;

    SELECT cash_balance, sma, total_equity
    INTO v_cash, v_sma, v_total_equity
    FROM public.portfolios
    WHERE id = p_portfolio_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Portfolio % not found', p_portfolio_id;
    END IF;

    IF p_idempotency_key IS NOT NULL THEN
        SELECT id, portfolio_id, ticker, quantity, total_cost, realized_pnl, realized_pnl_pct
        INTO v_existing
        FROM public.trades
        WHERE idempotency_key = p_idempotency_key;

        IF FOUND THEN
            IF v_existing.portfolio_id <> p_portfolio_id OR UPPER(v_existing.ticker) <> v_ticker THEN
                RAISE EXCEPTION 'Idempotency key % already used by another trade', p_idempotency_key;
            END IF;

            SELECT COALESCE(quantity, 0), COALESCE(average_cost_basis, 0)
            INTO v_new_pos_qty, v_new_avg_cost
            FROM public.portfolio_positions
            WHERE portfolio_id = p_portfolio_id AND ticker = v_ticker;

            RETURN jsonb_build_object(
                'trade_id', v_existing.id,
                'cash_balance', v_cash,
                'sma', v_sma,
                'total_equity', v_total_equity,
                'quantity', v_existing.quantity,
                'total_cost', v_existing.total_cost,
                'realized_pnl', v_existing.realized_pnl,
                'realized_pnl_pct', v_existing.realized_pnl_pct,
                'position_quantity', COALESCE(v_new_pos_qty, 0),
                'position_avg_cost', COALESCE(v_new_avg_cost, 0),
                'idempotent_replay', TRUE
            );
        END IF;
    END IF;

    SELECT id, quantity, average_cost_basis
    INTO v_pos_id, v_pos_qty, v_pos_avg_cost
    FROM public.portfolio_positions
    WHERE portfolio_id = p_portfolio_id AND ticker = v_ticker
    FOR UPDATE;

    IF v_signal = 'BUY' THEN
        v_exec_qty := ROUND(p_quantity, 8);
        v_total_cost := p_price * v_exec_qty;

        IF v_total_cost > v_cash THEN
            RAISE EXCEPTION 'Insufficient cash balance: need %, available %', v_total_cost, v_cash;
        END IF;

        v_new_cash := v_cash - v_total_cost;
        v_new_sma := GREATEST(0, v_new_cash);

        IF v_pos_id IS NOT NULL THEN
            v_new_pos_qty := v_pos_qty + v_exec_qty;
            v_new_avg_cost := ((v_pos_avg_cost * v_pos_qty) + v_total_cost) / v_new_pos_qty;
            UPDATE public.portfolio_positions
            SET quantity = v_new_pos_qty,
                average_cost_basis = v_new_avg_cost,
                last_updated_at = now()
            WHERE id = v_pos_id;
        ELSE
            v_new_pos_qty := v_exec_qty;
            v_new_avg_cost := p_price;
            INSERT INTO public.portfolio_positions (
                portfolio_id, ticker, quantity, average_cost_basis, last_updated_at
            )
            VALUES (
                p_portfolio_id, v_ticker, v_new_pos_qty, v_new_avg_cost, now()
            );
        END IF;
    ELSE
        IF v_pos_id IS NULL OR v_pos_qty <= 0 THEN
            RAISE EXCEPTION 'Position % not held in portfolio %', v_ticker, p_portfolio_id;
        END IF;

        v_exec_qty := LEAST(ROUND(p_quantity, 8), v_pos_qty);
        v_total_cost := p_price * v_exec_qty;
        v_new_cash := v_cash + v_total_cost;
        v_new_sma := GREATEST(0, v_new_cash);
        v_realized_pnl := (p_price - v_pos_avg_cost) * v_exec_qty;
        v_realized_pnl_pct := CASE
            WHEN v_pos_avg_cost > 0 THEN ((p_price / v_pos_avg_cost) - 1) * 100
            ELSE 0
        END;

        v_new_pos_qty := v_pos_qty - v_exec_qty;
        IF v_new_pos_qty <= 0.000000005 THEN
            DELETE FROM public.portfolio_positions WHERE id = v_pos_id;
            v_new_pos_qty := 0;
            v_new_avg_cost := 0;
        ELSE
            v_new_avg_cost := v_pos_avg_cost;
            UPDATE public.portfolio_positions
            SET quantity = v_new_pos_qty,
                last_updated_at = now()
            WHERE id = v_pos_id;
        END IF;
    END IF;

    INSERT INTO public.trades (
        portfolio_id,
        ticker,
        signal,
        quantity,
        price,
        total_cost,
        executed_at,
        decision_id,
        reasoning,
        realized_pnl,
        realized_pnl_pct,
        idempotency_key,
        alpaca_status,
        reasoning_trace,
        reasoning_source
    )
    VALUES (
        p_portfolio_id,
        v_ticker,
        v_signal,
        v_exec_qty,
        p_price,
        v_total_cost,
        now(),
        p_decision_id,
        p_reason,
        v_realized_pnl,
        v_realized_pnl_pct,
        p_idempotency_key,
        v_alpaca_status,
        p_reasoning_trace,
        p_reasoning_source
    )
    RETURNING id INTO v_trade_id;

    SELECT
        COALESCE(SUM(quantity * average_cost_basis), 0),
        COALESCE(SUM(
            quantity * CASE
                WHEN p_mark_prices IS NOT NULL
                    AND (p_mark_prices ->> UPPER(ticker)) IS NOT NULL
                    AND (p_mark_prices ->> UPPER(ticker))::numeric <> 'NaN'::numeric
                    AND (p_mark_prices ->> UPPER(ticker))::numeric > 0
                THEN (p_mark_prices ->> UPPER(ticker))::numeric
                WHEN UPPER(ticker) = v_ticker THEN p_price
                ELSE average_cost_basis
            END
        ), 0)
    INTO v_positions_cost, v_positions_mv
    FROM public.portfolio_positions
    WHERE portfolio_id = p_portfolio_id;

    v_new_realized := v_new_cash + v_positions_cost;
    v_new_total_equity := v_new_cash + v_positions_mv;

    UPDATE public.portfolios
    SET cash_balance = v_new_cash,
        sma = v_new_sma,
        total_equity = v_new_total_equity,
        buying_power = v_new_sma,
        excess_liquidity = v_new_sma,
        maintenance_margin = 0,
        realized = v_new_realized,
        last_updated_at = now()
    WHERE id = p_portfolio_id;

    RETURN jsonb_build_object(
        'trade_id', v_trade_id,
        'cash_balance', v_new_cash,
        'sma', v_new_sma,
        'total_equity', v_new_total_equity,
        'quantity', v_exec_qty,
        'total_cost', v_total_cost,
        'realized_pnl', v_realized_pnl,
        'realized_pnl_pct', v_realized_pnl_pct,
        'position_quantity', v_new_pos_qty,
        'position_avg_cost', v_new_avg_cost,
        'idempotent_replay', FALSE
    );
END;
$$;

ALTER FUNCTION public.execute_portfolio_trade(
    UUID, TEXT, TEXT, NUMERIC, NUMERIC, UUID, TEXT, UUID, JSONB, TEXT, TEXT, TEXT
) SET search_path = public;

REVOKE ALL ON FUNCTION public.execute_portfolio_trade(
    UUID, TEXT, TEXT, NUMERIC, NUMERIC, UUID, TEXT, UUID, JSONB, TEXT, TEXT, TEXT
) FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION public.execute_portfolio_trade(
    UUID, TEXT, TEXT, NUMERIC, NUMERIC, UUID, TEXT, UUID, JSONB, TEXT, TEXT, TEXT
) TO service_role;

-- ---------------------------------------------------------------------------
-- 3. Keep SQL anchor cohort in parity with anchoring/canonical.py
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.is_anchored_benchmark_owner(p_owner TEXT)
RETURNS BOOLEAN
LANGUAGE plpgsql
IMMUTABLE
SET search_path = public
AS $fn$
BEGIN
    IF p_owner IS NULL OR p_owner = 'test_model' THEN
        RETURN FALSE;
    END IF;

    -- anchor_archived_owner_ids_begin
    IF p_owner IN (
        'sys-daily-spy-MiniMax-M3',
        'sys-daily-spy-close-MiniMax-M3',
        'sys-daily-spy-deepseek-v4-flash',
        'sys-daily-spy-close-deepseek-v4-flash',
        'sys-daily-tlt-close-deepseek-v4-flash',
        'sys-daily-tlt-close-gpt-5.6-luna',
        'sys-daily-spy-close-jev-local-autoresearched',
        'sys-daily-spy-close-jev-four-regime-champion',
        'gpt-5.6-luna',
        'MiniMax-M3',
        'deepseek-v4-flash'
    ) THEN
        RETURN FALSE;
    END IF;
    -- anchor_archived_owner_ids_end

    RETURN (
        p_owner IN (
            'gpt-luna',
            'claude-haiku',
            'gemini-flash-lite',
            'deepseek-flash',
            'minimax-flash',
            'live-spy-trader',
            'live-btc-trader',
            'live-btc-jev'
        )
        OR LOWER(p_owner) LIKE 'sys-%'
        OR LOWER(p_owner) LIKE 'sys\_%' ESCAPE '\'
    );
END;
$fn$;

ALTER FUNCTION public.is_anchored_benchmark_owner(TEXT) SET search_path = public;
REVOKE ALL ON FUNCTION public.is_anchored_benchmark_owner(TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.is_anchored_benchmark_owner(TEXT) TO service_role;

-- ---------------------------------------------------------------------------
-- 4. Scope market_feeling rows by ticker & owner_id (defaults preserve SPY)
-- ---------------------------------------------------------------------------
ALTER TABLE public.market_feeling
    ADD COLUMN IF NOT EXISTS ticker TEXT NOT NULL DEFAULT 'SPY',
    ADD COLUMN IF NOT EXISTS owner_id TEXT NOT NULL DEFAULT 'live-spy-trader';

CREATE INDEX IF NOT EXISTS idx_market_feeling_ticker_owner_created
    ON public.market_feeling (ticker, owner_id, created_at DESC);

COMMENT ON COLUMN public.market_feeling.ticker IS 'Market instrument symbol for intraday thought rows (e.g. SPY, BTC/USD).';
COMMENT ON COLUMN public.market_feeling.owner_id IS 'Portfolio owner_id that produced this intraday thought row (e.g. live-spy-trader, live-btc-trader, live-btc-jev).';

COMMIT;

NOTIFY pgrst, 'reload schema';
