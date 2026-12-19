-- 20261219140000_trade_reasoning_snapshot.sql
--
-- Make trades.reasoning a write-once, human-readable rationale snapshot:
--   1. Add public.trades.ledger_note TEXT for crash-recovery markers (session-*),
--      isolating bookkeeping from rationale and on-chain reasoning_sha256 hashes.
--   2. Add public.trades.reasoning_source TEXT (CHECK-constrained) alongside the
--      existing decision_id column to disambiguate provenance without breaking readers.
--   3. Extend execute_portfolio_trade, open_daily_session_leg, close_daily_session_leg,
--      and execute_sector_rebalance with p_reasoning / p_reasoning_source parameters
--      (default NULL for caller compatibility) and route session-* markers to ledger_note.
--   4. Simplify enqueue_trade_broadcasts to prefer NEW.reasoning when reasoning_source
--      is stamped, keeping the legacy lookup only for pre-cutoff NULL rows.
--   5. Backfill ONLY unanchored rows (never mutating trades already referenced by
--      ledger_anchor_items or covered by daily_ledger_seals for anchored owners).

BEGIN;

ALTER TABLE public.trades
    ADD COLUMN IF NOT EXISTS ledger_note TEXT DEFAULT NULL,
    ADD COLUMN IF NOT EXISTS reasoning_source TEXT DEFAULT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'trades_reasoning_source_check'
          AND conrelid = 'public.trades'::regclass
    ) THEN
        ALTER TABLE public.trades
            ADD CONSTRAINT trades_reasoning_source_check
            CHECK (
                reasoning_source IS NULL OR reasoning_source IN (
                    'decision',
                    'stock_pick',
                    'daily_prediction',
                    'sector_prediction',
                    'live_intraday',
                    'mechanical',
                    'system_op'
                )
            );
    END IF;
END $$;

COMMENT ON COLUMN public.trades.ledger_note IS
    'Operational bookkeeping and crash-recovery markers (e.g. session-entry:cash, session-exit:pending/credited), isolated from reasoning.';
COMMENT ON COLUMN public.trades.reasoning_source IS
    'Provenance of trades.reasoning and meaning of trades.decision_id (decision -> decisions.id, stock_pick -> daily_stock_baskets.id).';

CREATE INDEX IF NOT EXISTS idx_trades_pending_ledger_note
    ON public.trades (portfolio_id)
    WHERE ledger_note LIKE 'session-exit:pending%';

-- ---------------------------------------------------------------------------
-- 1. execute_portfolio_trade: accept optional p_reasoning_source
-- ---------------------------------------------------------------------------
DROP FUNCTION IF EXISTS public.execute_portfolio_trade(
    UUID, TEXT, TEXT, INTEGER, NUMERIC, UUID, TEXT, UUID, JSONB, TEXT, TEXT
);
DROP FUNCTION IF EXISTS public.execute_portfolio_trade(
    UUID, TEXT, TEXT, INTEGER, NUMERIC, UUID, TEXT, UUID, JSONB, TEXT, TEXT, TEXT
);

CREATE OR REPLACE FUNCTION public.execute_portfolio_trade(
    p_portfolio_id UUID,
    p_ticker TEXT,
    p_signal TEXT,
    p_quantity INTEGER,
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
    v_pos_qty INTEGER := 0;
    v_pos_avg_cost NUMERIC := 0;
    v_exec_qty INTEGER;
    v_total_cost NUMERIC;
    v_new_cash NUMERIC;
    v_new_sma NUMERIC;
    v_new_pos_qty INTEGER := 0;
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
    IF p_quantity IS NULL OR p_quantity <= 0 THEN
        RAISE EXCEPTION 'Quantity must be positive, got %', p_quantity;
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
        v_exec_qty := p_quantity;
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

        v_exec_qty := LEAST(p_quantity, v_pos_qty);
        v_total_cost := p_price * v_exec_qty;
        v_new_cash := v_cash + v_total_cost;
        v_new_sma := GREATEST(0, v_new_cash);
        v_realized_pnl := (p_price - v_pos_avg_cost) * v_exec_qty;
        v_realized_pnl_pct := CASE
            WHEN v_pos_avg_cost > 0 THEN ((p_price / v_pos_avg_cost) - 1) * 100
            ELSE 0
        END;

        v_new_pos_qty := v_pos_qty - v_exec_qty;
        IF v_new_pos_qty = 0 THEN
            DELETE FROM public.portfolio_positions WHERE id = v_pos_id;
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

REVOKE ALL ON FUNCTION public.execute_portfolio_trade(
    UUID, TEXT, TEXT, INTEGER, NUMERIC, UUID, TEXT, UUID, JSONB, TEXT, TEXT, TEXT
) FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION public.execute_portfolio_trade(
    UUID, TEXT, TEXT, INTEGER, NUMERIC, UUID, TEXT, UUID, JSONB, TEXT, TEXT, TEXT
) TO service_role;

COMMENT ON FUNCTION public.execute_portfolio_trade(
    UUID, TEXT, TEXT, INTEGER, NUMERIC, UUID, TEXT, UUID, JSONB, TEXT, TEXT, TEXT
) IS 'Atomically executes a BUY/SELL trade with row locking, SQL-derived Reg-T/equity metrics, idempotency deduplication, optional alpaca_status, reasoning_trace, and reasoning_source.';

-- ---------------------------------------------------------------------------
-- 2. open_daily_session_leg & close_daily_session_leg: move session-* to ledger_note
-- ---------------------------------------------------------------------------
DROP FUNCTION IF EXISTS public.open_daily_session_leg(
    UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, TIMESTAMPTZ, TEXT, DATE
);
DROP FUNCTION IF EXISTS public.open_daily_session_leg(
    UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, TIMESTAMPTZ, TEXT, DATE, TEXT, TEXT
);

CREATE OR REPLACE FUNCTION public.open_daily_session_leg(
    p_portfolio_id UUID,
    p_trade_id UUID,
    p_ticker TEXT,
    p_signal TEXT,
    p_quantity INTEGER,
    p_price NUMERIC,
    p_executed_at TIMESTAMPTZ,
    p_alpaca_status TEXT,
    p_perf_date DATE,
    p_reasoning TEXT DEFAULT NULL,
    p_reasoning_source TEXT DEFAULT NULL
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
        alpaca_status, executed_at, ledger_note, reasoning, reasoning_source
    ) VALUES (
        p_trade_id, p_portfolio_id, p_ticker, p_signal, p_quantity, p_price,
        p_quantity * p_price, p_alpaca_status, p_executed_at,
        'session-entry:cash:' || to_char(v_new_cash, 'FM999999999990.00'),
        p_reasoning, p_reasoning_source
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

REVOKE ALL ON FUNCTION public.open_daily_session_leg(UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, TIMESTAMPTZ, TEXT, DATE, TEXT, TEXT)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.open_daily_session_leg(UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, TIMESTAMPTZ, TEXT, DATE, TEXT, TEXT)
    TO service_role;

DROP FUNCTION IF EXISTS public.close_daily_session_leg(
    UUID, UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, DATE, BOOLEAN
);
DROP FUNCTION IF EXISTS public.close_daily_session_leg(
    UUID, UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, DATE, BOOLEAN, TEXT, TEXT
);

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

    v_pct := CASE
        WHEN p_quantity > 0 AND p_price > 0 THEN (p_realized / (p_quantity * p_price)) * 100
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

REVOKE ALL ON FUNCTION public.close_daily_session_leg(UUID, UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, DATE, BOOLEAN, TEXT, TEXT)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.close_daily_session_leg(UUID, UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, DATE, BOOLEAN, TEXT, TEXT)
    TO service_role;

-- ---------------------------------------------------------------------------
-- 3. execute_sector_rebalance: accept optional p_reasoning / p_reasoning_source
-- ---------------------------------------------------------------------------
DROP FUNCTION IF EXISTS public.execute_sector_rebalance(
    UUID, TEXT, TEXT, TEXT, TEXT[], TEXT[], TEXT[], JSONB, NUMERIC, UUID
);
DROP FUNCTION IF EXISTS public.execute_sector_rebalance(
    UUID, TEXT, TEXT, TEXT, TEXT[], TEXT[], TEXT[], JSONB, NUMERIC, UUID, TEXT, TEXT
);

CREATE OR REPLACE FUNCTION public.execute_sector_rebalance(
    p_portfolio_id UUID,
    p_mode TEXT = 'ls',
    p_week_start_date TEXT = '',
    p_week_end_date TEXT = '',
    p_long_sectors TEXT[] = '{}',
    p_short_sectors TEXT[] = '{}',
    p_sectors TEXT[] = '{}',
    p_price_map JSONB = '{}'::jsonb,
    p_slippage_bps NUMERIC = 1.0,
    p_decision_id UUID = NULL,
    p_reasoning TEXT = NULL,
    p_reasoning_source TEXT = NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_mode TEXT := LOWER(COALESCE(p_mode, 'ls'));
    v_start_ts TIMESTAMPTZ := (p_week_start_date::date + time '09:30') AT TIME ZONE 'America/New_York';
    v_end_ts TIMESTAMPTZ := (p_week_end_date::date + time '16:00') AT TIME ZONE 'America/New_York';
    v_legacy_start_ts TIMESTAMPTZ := (p_week_start_date || 'T13:30:00Z')::timestamptz;
    v_legacy_end_ts TIMESTAMPTZ := (p_week_end_date || 'T20:00:00Z')::timestamptz;
    v_cash NUMERIC;
    v_total_realized_pnl NUMERIC := 0;
    v_new_cash NUMERIC;
    v_trade_count INTEGER := 0;
    v_prev_pnl NUMERIC := 0;
    v_slip_factor NUMERIC;
    v_alloc NUMERIC;
    v_start_price NUMERIC;
    v_end_price NUMERIC;
    v_entry_price NUMERIC;
    v_exit_price NUMERIC;
    v_shares INTEGER;
    v_pnl NUMERIC;
    v_pnl_pct NUMERIC;
    v_sector TEXT;
    v_signal TEXT;
    v_exit_signal TEXT;
    v_trade_id UUID;
    v_long_count INTEGER;
    v_short_count INTEGER;
    v_long_budget NUMERIC;
    v_short_budget NUMERIC;
    v_entry_reason TEXT := COALESCE(NULLIF(BTRIM(p_reasoning), ''), 'Sector rebalance entry');
    v_exit_reason TEXT := COALESCE(NULLIF(BTRIM(p_reasoning), ''), 'Sector rebalance exit');
    v_source TEXT := COALESCE(
        NULLIF(BTRIM(p_reasoning_source), ''),
        CASE WHEN LOWER(COALESCE(p_mode, 'ls')) = 'mechanical' THEN 'mechanical' ELSE 'sector_prediction' END
    );
    v_executed_trades JSONB := '[]'::jsonb;
BEGIN
    SELECT cash_balance
    INTO v_cash
    FROM public.portfolios
    WHERE id = p_portfolio_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Portfolio % not found', p_portfolio_id;
    END IF;

    v_slip_factor := p_slippage_bps / 10000.0;

    SELECT COALESCE(SUM(realized_pnl), 0)
    INTO v_prev_pnl
    FROM public.trades
    WHERE portfolio_id = p_portfolio_id
      AND executed_at IN (v_start_ts, v_end_ts, v_legacy_start_ts, v_legacy_end_ts);

    v_cash := GREATEST(0, v_cash - v_prev_pnl);

    DELETE FROM public.trades
    WHERE portfolio_id = p_portfolio_id
      AND executed_at IN (v_start_ts, v_end_ts, v_legacy_start_ts, v_legacy_end_ts);

    v_long_count := COALESCE(array_length(p_long_sectors, 1), 0);
    v_short_count := COALESCE(array_length(p_short_sectors, 1), 0);

    IF v_mode = 'mechanical' THEN
        IF COALESCE(array_length(p_sectors, 1), 0) = 0 THEN
            RAISE EXCEPTION 'No sectors provided for mechanical rebalance';
        END IF;
        p_long_sectors := p_sectors;
        v_long_budget := v_cash;
        v_short_budget := 0;
        v_long_count := array_length(p_sectors, 1);
        v_short_count := 0;
    ELSIF v_mode = 'ls' THEN
        IF v_long_count > 0 AND v_short_count > 0 THEN
            v_long_budget := v_cash * 0.5;
            v_short_budget := v_cash * 0.5;
        ELSIF v_long_count > 0 THEN
            v_long_budget := v_cash;
            v_short_budget := 0;
        ELSIF v_short_count > 0 THEN
            v_long_budget := 0;
            v_short_budget := v_cash;
        ELSE
            RAISE EXCEPTION 'No sectors provided for sector rebalance';
        END IF;
    ELSE
        RAISE EXCEPTION 'Invalid mode %: must be "ls" or "mechanical"', v_mode;
    END IF;

    IF v_long_count > 0 AND v_long_budget > 0 THEN
        FOREACH v_sector IN ARRAY p_long_sectors LOOP
            v_start_price := (p_price_map -> UPPER(v_sector) ->> 'start_price')::numeric;
            v_end_price := (p_price_map -> UPPER(v_sector) ->> 'end_price')::numeric;
            IF v_start_price IS NULL OR v_end_price IS NULL OR v_start_price <= 0 OR v_end_price <= 0 THEN
                CONTINUE;
            END IF;

            v_alloc := v_long_budget / v_long_count;
            v_entry_price := v_start_price * (1 + v_slip_factor);
            v_exit_price := v_end_price * (1 - v_slip_factor);
            v_signal := 'BUY';
            v_exit_signal := 'SELL';
            v_pnl := (v_exit_price - v_entry_price);

            v_shares := floor(v_alloc / v_entry_price);
            IF v_shares <= 0 THEN
                CONTINUE;
            END IF;

            v_pnl := v_pnl * v_shares;
            v_pnl_pct := ((v_exit_price / v_entry_price) - 1) * 100;
            v_total_realized_pnl := v_total_realized_pnl + v_pnl;

            v_executed_trades := v_executed_trades || jsonb_build_array(
                jsonb_build_object('ticker', v_sector, 'side', 'LONG', 'pnl', v_pnl, 'pnl_pct', v_pnl_pct)
            );

            INSERT INTO public.trades (
                portfolio_id, ticker, signal, quantity, price, total_cost,
                executed_at, decision_id, reasoning, reasoning_source,
                realized_pnl, realized_pnl_pct, alpaca_status
            )
            VALUES (
                p_portfolio_id, v_sector, v_signal, v_shares, v_entry_price,
                v_shares * v_entry_price, v_start_ts, p_decision_id, v_entry_reason, v_source,
                0, 0, 'NO_MIRROR'
            )
            RETURNING id INTO v_trade_id;
            v_trade_count := v_trade_count + 1;

            INSERT INTO public.trades (
                portfolio_id, ticker, signal, quantity, price, total_cost,
                executed_at, decision_id, reasoning, reasoning_source,
                realized_pnl, realized_pnl_pct, alpaca_status
            )
            VALUES (
                p_portfolio_id, v_sector, v_exit_signal, v_shares, v_exit_price,
                v_shares * v_exit_price, v_end_ts, p_decision_id, v_exit_reason, v_source,
                v_pnl, v_pnl_pct, 'NO_MIRROR'
            )
            RETURNING id INTO v_trade_id;
            v_trade_count := v_trade_count + 1;
        END LOOP;
    END IF;

    IF v_mode = 'ls' AND v_short_count > 0 AND v_short_budget > 0 THEN
        FOREACH v_sector IN ARRAY p_short_sectors LOOP
            v_start_price := (p_price_map -> UPPER(v_sector) ->> 'start_price')::numeric;
            v_end_price := (p_price_map -> UPPER(v_sector) ->> 'end_price')::numeric;
            IF v_start_price IS NULL OR v_end_price IS NULL OR v_start_price <= 0 OR v_end_price <= 0 THEN
                CONTINUE;
            END IF;

            v_alloc := v_short_budget / v_short_count;
            v_entry_price := v_start_price * (1 - v_slip_factor);
            v_exit_price := v_end_price * (1 + v_slip_factor);
            v_signal := 'SHORT';
            v_exit_signal := 'COVER';
            v_pnl := (v_entry_price - v_exit_price);

            v_shares := floor(v_alloc / v_entry_price);
            IF v_shares <= 0 THEN
                CONTINUE;
            END IF;

            v_pnl := v_pnl * v_shares;
            v_pnl_pct := ((v_entry_price / v_exit_price) - 1) * 100;
            v_total_realized_pnl := v_total_realized_pnl + v_pnl;

            v_executed_trades := v_executed_trades || jsonb_build_array(
                jsonb_build_object('ticker', v_sector, 'side', 'SHORT', 'pnl', v_pnl, 'pnl_pct', v_pnl_pct)
            );

            INSERT INTO public.trades (
                portfolio_id, ticker, signal, quantity, price, total_cost,
                executed_at, decision_id, reasoning, reasoning_source,
                realized_pnl, realized_pnl_pct, alpaca_status
            )
            VALUES (
                p_portfolio_id, v_sector, v_signal, v_shares, v_entry_price,
                v_shares * v_entry_price, v_start_ts, p_decision_id, v_entry_reason, v_source,
                0, 0, 'NO_MIRROR'
            )
            RETURNING id INTO v_trade_id;
            v_trade_count := v_trade_count + 1;

            INSERT INTO public.trades (
                portfolio_id, ticker, signal, quantity, price, total_cost,
                executed_at, decision_id, reasoning, reasoning_source,
                realized_pnl, realized_pnl_pct, alpaca_status
            )
            VALUES (
                p_portfolio_id, v_sector, v_exit_signal, v_shares, v_exit_price,
                v_shares * v_exit_price, v_end_ts, p_decision_id, v_exit_reason, v_source,
                v_pnl, v_pnl_pct, 'NO_MIRROR'
            )
            RETURNING id INTO v_trade_id;
            v_trade_count := v_trade_count + 1;
        END LOOP;
    END IF;

    v_new_cash := GREATEST(0, v_cash + v_total_realized_pnl);

    UPDATE public.portfolios
    SET cash_balance = v_new_cash,
        total_equity = v_new_cash,
        realized = v_new_cash,
        buying_power = v_new_cash,
        excess_liquidity = v_new_cash,
        last_updated_at = now()
    WHERE id = p_portfolio_id;

    INSERT INTO public.portfolio_performance (
        portfolio_id, date, total_equity, cash_balance, buying_power, sma, realized
    )
    VALUES (
        p_portfolio_id, p_week_end_date::date, v_new_cash, v_new_cash, v_new_cash, 0, v_new_cash
    )
    ON CONFLICT (portfolio_id, date) DO UPDATE
    SET total_equity = EXCLUDED.total_equity,
        cash_balance = EXCLUDED.cash_balance,
        buying_power = EXCLUDED.buying_power,
        sma = EXCLUDED.sma,
        realized = EXCLUDED.realized;

    RETURN jsonb_build_object(
        'status', 'success',
        'portfolio_id', p_portfolio_id,
        'mode', v_mode,
        'total_realized_pnl', v_total_realized_pnl,
        'new_equity', v_new_cash,
        'trade_count', v_trade_count,
        'trades', v_executed_trades
    );
END;
$$;

REVOKE ALL ON FUNCTION public.execute_sector_rebalance(
    UUID, TEXT, TEXT, TEXT, TEXT[], TEXT[], TEXT[], JSONB, NUMERIC, UUID, TEXT, TEXT
) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.execute_sector_rebalance(
    UUID, TEXT, TEXT, TEXT, TEXT[], TEXT[], TEXT[], JSONB, NUMERIC, UUID, TEXT, TEXT
) TO service_role;
COMMENT ON FUNCTION public.execute_sector_rebalance(
    UUID, TEXT, TEXT, TEXT, TEXT[], TEXT[], TEXT[], JSONB, NUMERIC, UUID, TEXT, TEXT
) IS 'Atomically executes weekly sector rebalance with optional reasoning and reasoning_source snapshots.';

-- ---------------------------------------------------------------------------
-- 4. enqueue_trade_broadcasts: prefer NEW.reasoning when reasoning_source is set
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.enqueue_trade_broadcasts()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $fn$
DECLARE
    v_owner  text;
    v_reason text;
    v_pnl    numeric;
BEGIN
    BEGIN
        IF NEW.executed_at IS NULL
           OR NEW.executed_at <= now() - interval '2 minutes'
           OR NEW.executed_at >= now() + interval '1 hour' THEN
            RETURN NULL;
        END IF;

        SELECT p.owner_id INTO v_owner
          FROM public.portfolios p
         WHERE p.id = NEW.portfolio_id;

        IF v_owner IS NULL OR v_owner = 'test_model' THEN
            RETURN NULL;
        END IF;

        -- archived_owner_ids_begin — parity test: tests/test_trade_broadcast_scope.py
        IF v_owner IN (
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
            RETURN NULL;
        END IF;
        -- archived_owner_ids_end

        v_pnl := CASE WHEN NEW.signal IN ('SELL', 'COVER') THEN NEW.realized_pnl END;

        IF NEW.reasoning_source IS NOT NULL AND NEW.reasoning IS NOT NULL THEN
            v_reason := NEW.reasoning;
            IF NEW.reasoning_source = 'system_op' OR v_reason ~ '^(session-|settled by repair|Automatic dust|Sector rebalance)' THEN
                v_reason := NULL;
            END IF;
        ELSE
            IF NEW.decision_id IS NOT NULL THEN
                SELECT d.reasoning INTO v_reason
                  FROM public.decisions d
                 WHERE d.id = NEW.decision_id;
            END IF;

            IF v_reason IS NULL AND v_owner LIKE 'sys-picks-%' AND NEW.decision_id IS NOT NULL THEN
                SELECT s.reasoning INTO v_reason
                  FROM public.daily_stock_picks s
                 WHERE s.basket_id = NEW.decision_id
                   AND s.ticker = NEW.ticker
                 ORDER BY s.created_at DESC
                 LIMIT 1;
            END IF;

            IF v_reason IS NULL THEN
                v_reason := NEW.reasoning;
                IF v_reason ~ '^(session-|settled by repair|Automatic dust|Sector rebalance)' THEN
                    v_reason := NULL;
                END IF;
            END IF;
        END IF;

        INSERT INTO public.trade_broadcasts (
            trade_id, channel, portfolio_id, owner_id, ticker, signal,
            quantity, price, realized_pnl, reason, executed_at, deliver_by
        )
        SELECT NEW.id, c.channel, NEW.portfolio_id, v_owner, NEW.ticker, NEW.signal,
               NEW.quantity, NEW.price, v_pnl, v_reason, NEW.executed_at,
               NEW.executed_at + interval '2 minutes'
          FROM (VALUES ('telegram'), ('discord')) AS c(channel)
        ON CONFLICT DO NOTHING;
    EXCEPTION WHEN OTHERS THEN
        RAISE WARNING 'trade_broadcast enqueue failed for trade %: % (%)',
            NEW.id, SQLERRM, SQLSTATE;
    END;

    RETURN NULL;
END;
$fn$;

REVOKE ALL ON FUNCTION public.enqueue_trade_broadcasts() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.enqueue_trade_broadcasts() TO service_role;

-- ---------------------------------------------------------------------------
-- 5. Proof-safe backfill (unanchored rows only)
-- ---------------------------------------------------------------------------
UPDATE public.trades t
   SET ledger_note = t.reasoning,
       reasoning = NULL
  FROM public.portfolios p
 WHERE t.portfolio_id = p.id
   AND t.ledger_note IS NULL
   AND t.reasoning LIKE 'session-%'
   AND NOT EXISTS (
       SELECT 1 FROM public.ledger_anchor_items i WHERE i.trade_id = t.id
   )
   AND NOT EXISTS (
       SELECT 1 FROM public.ledger_anchor_outbox o WHERE o.trade_id = t.id
   )
   AND NOT (
       public.is_anchored_benchmark_owner(p.owner_id)
       AND EXISTS (
           SELECT 1
             FROM public.daily_ledger_seals s
            WHERE s.session_date >= to_char(t.executed_at AT TIME ZONE 'UTC', 'YYYY-MM-DD')
       )
   );

UPDATE public.trades t
   SET reasoning = d.reasoning,
       reasoning_source = 'decision'
  FROM public.decisions d, public.portfolios p
 WHERE t.portfolio_id = p.id
   AND t.decision_id = d.id
   AND t.reasoning IS NULL
   AND d.reasoning IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM public.ledger_anchor_items i WHERE i.trade_id = t.id
   )
   AND NOT EXISTS (
       SELECT 1 FROM public.ledger_anchor_outbox o WHERE o.trade_id = t.id
   )
   AND NOT (
       public.is_anchored_benchmark_owner(p.owner_id)
       AND EXISTS (
           SELECT 1
             FROM public.daily_ledger_seals s
            WHERE s.session_date >= to_char(t.executed_at AT TIME ZONE 'UTC', 'YYYY-MM-DD')
       )
   );

UPDATE public.trades t
   SET reasoning = s.reasoning,
       reasoning_source = 'stock_pick'
  FROM public.daily_stock_picks s, public.portfolios p
 WHERE t.portfolio_id = p.id
   AND p.owner_id LIKE 'sys-picks-%'
   AND t.decision_id = s.basket_id
   AND UPPER(t.ticker) = UPPER(s.ticker)
   AND t.reasoning IS NULL
   AND s.reasoning IS NOT NULL
   AND NOT EXISTS (
       SELECT 1 FROM public.ledger_anchor_items i WHERE i.trade_id = t.id
   )
   AND NOT EXISTS (
       SELECT 1 FROM public.ledger_anchor_outbox o WHERE o.trade_id = t.id
   )
   AND NOT (
       public.is_anchored_benchmark_owner(p.owner_id)
       AND EXISTS (
           SELECT 1
             FROM public.daily_ledger_seals s2
            WHERE s2.session_date >= to_char(t.executed_at AT TIME ZONE 'UTC', 'YYYY-MM-DD')
       )
   );

UPDATE public.trades t
   SET reasoning_source = CASE
       WHEN p.owner_id = 'live-spy-trader' THEN 'live_intraday'
       WHEN t.reasoning ~ '^(Automatic dust|settled by repair)' THEN 'system_op'
       WHEN t.reasoning ~ '^(Max Pain|Contrarian Panic|Sector rebalance|Rule:)' THEN 'mechanical'
       ELSE t.reasoning_source
   END
  FROM public.portfolios p
 WHERE t.portfolio_id = p.id
   AND t.reasoning IS NOT NULL
   AND t.reasoning_source IS NULL
   AND NOT EXISTS (
       SELECT 1 FROM public.ledger_anchor_items i WHERE i.trade_id = t.id
   )
   AND NOT EXISTS (
       SELECT 1 FROM public.ledger_anchor_outbox o WHERE o.trade_id = t.id
   )
   AND NOT (
       public.is_anchored_benchmark_owner(p.owner_id)
       AND EXISTS (
           SELECT 1
             FROM public.daily_ledger_seals s
            WHERE s.session_date >= to_char(t.executed_at AT TIME ZONE 'UTC', 'YYYY-MM-DD')
       )
   );

NOTIFY pgrst, 'reload schema';

COMMIT;
