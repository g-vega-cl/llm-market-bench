-- Migration: Atomic execute_sector_rebalance RPC
-- Purpose: Execute weekly sector long/short rebalance (BUY entry + SELL/COVER exit)
-- as a single atomic transaction across trades, portfolios, and portfolio_performance.
-- Replaces the non-atomic select -> delete -> insert -> insert -> update -> upsert
-- in execution.system_portfolios (execute_system_sector_rebalance and
-- execute_mechanical_sector_rebalance), which can leave the ledger/cash desynced
-- if the process crashes between legs.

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
    p_decision_id UUID = NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_mode TEXT := LOWER(COALESCE(p_mode, 'ls'));
    v_start_ts TEXT := p_week_start_date || 'T13:30:00Z';
    v_end_ts TEXT := p_week_end_date || 'T20:00:00Z';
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
    v_executed_trades JSONB := '[]'::jsonb;
BEGIN
    -- Lock the portfolio row for the duration of this transaction (prevents concurrent rebalances).
    SELECT cash_balance
    INTO v_cash
    FROM public.portfolios
    WHERE id = p_portfolio_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Portfolio % not found', p_portfolio_id;
    END IF;

    v_slip_factor := p_slippage_bps / 10000.0;

    ------------------------------------------------------------------
    -- Revert PnL credited by the previous run for this window (idempotent re-run).
    ------------------------------------------------------------------
    SELECT COALESCE(SUM(realized_pnl), 0)
    INTO v_prev_pnl
    FROM public.trades
    WHERE portfolio_id = p_portfolio_id
      AND executed_at IN (v_start_ts::timestamptz, v_end_ts::timestamptz);

    v_cash := GREATEST(0, v_cash - v_prev_pnl);

    ------------------------------------------------------------------
    -- Idempotency cleanup: remove existing trades for this portfolio
    -- + window so a re-run produces identical end state (no double PnL).
    ------------------------------------------------------------------
    DELETE FROM public.trades
    WHERE portfolio_id = p_portfolio_id
      AND executed_at IN (v_start_ts::timestamptz, v_end_ts::timestamptz);

    ------------------------------------------------------------------
    -- Resolve per-sector allocation by mode.
    ------------------------------------------------------------------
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

    ------------------------------------------------------------------
    -- Long entry (BUY) + exit (SELL) trades.
    ------------------------------------------------------------------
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

            -- Entry BUY
            INSERT INTO public.trades (
                portfolio_id, ticker, signal, quantity, price, total_cost,
                executed_at, decision_id, reasoning, realized_pnl, realized_pnl_pct,
                alpaca_status
            )
            VALUES (
                p_portfolio_id, v_sector, v_signal, v_shares, v_entry_price,
                v_shares * v_entry_price, v_start_ts::timestamptz, p_decision_id,
                'Sector rebalance entry', 0, 0, 'NO_MIRROR'
            )
            RETURNING id INTO v_trade_id;
            v_trade_count := v_trade_count + 1;

            -- Exit SELL
            INSERT INTO public.trades (
                portfolio_id, ticker, signal, quantity, price, total_cost,
                executed_at, decision_id, reasoning, realized_pnl, realized_pnl_pct,
                alpaca_status
            )
            VALUES (
                p_portfolio_id, v_sector, v_exit_signal, v_shares, v_exit_price,
                v_shares * v_exit_price, v_end_ts::timestamptz, p_decision_id,
                'Sector rebalance exit', v_pnl, v_pnl_pct, 'NO_MIRROR'
            )
            RETURNING id INTO v_trade_id;
            v_trade_count := v_trade_count + 1;
        END LOOP;
    END IF;

    ------------------------------------------------------------------
    -- Short entry (SHORT) + exit (COVER) trades (ls mode only).
    ------------------------------------------------------------------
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

            -- Entry SHORT
            INSERT INTO public.trades (
                portfolio_id, ticker, signal, quantity, price, total_cost,
                executed_at, decision_id, reasoning, realized_pnl, realized_pnl_pct,
                alpaca_status
            )
            VALUES (
                p_portfolio_id, v_sector, v_signal, v_shares, v_entry_price,
                v_shares * v_entry_price, v_start_ts::timestamptz, p_decision_id,
                'Sector rebalance entry', 0, 0, 'NO_MIRROR'
            )
            RETURNING id INTO v_trade_id;
            v_trade_count := v_trade_count + 1;

            -- Exit COVER
            INSERT INTO public.trades (
                portfolio_id, ticker, signal, quantity, price, total_cost,
                executed_at, decision_id, reasoning, realized_pnl, realized_pnl_pct,
                alpaca_status
            )
            VALUES (
                p_portfolio_id, v_sector, v_exit_signal, v_shares, v_exit_price,
                v_shares * v_exit_price, v_end_ts::timestamptz, p_decision_id,
                'Sector rebalance exit', v_pnl, v_pnl_pct, 'NO_MIRROR'
            )
            RETURNING id INTO v_trade_id;
            v_trade_count := v_trade_count + 1;
        END LOOP;
    END IF;

    ------------------------------------------------------------------
    -- Commit portfolio balance + performance in the same transaction.
    ------------------------------------------------------------------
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
    UUID, TEXT, TEXT, TEXT, TEXT[], TEXT[], TEXT[], JSONB, NUMERIC, UUID
) FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION public.execute_sector_rebalance(
    UUID, TEXT, TEXT, TEXT, TEXT[], TEXT[], TEXT[], JSONB, NUMERIC, UUID
) TO service_role;

COMMENT ON FUNCTION public.execute_sector_rebalance(
    UUID, TEXT, TEXT, TEXT, TEXT[], TEXT[], TEXT[], JSONB, NUMERIC, UUID
) IS 'Atomically executes a weekly sector long/short or mechanical rebalance (entry + exit trades, portfolio balance, performance upsert) in a single transaction with idempotent delete-first replay.';

NOTIFY pgrst, 'reload schema';