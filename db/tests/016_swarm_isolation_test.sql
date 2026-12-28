-- Contract tests proving swarm portfolios never leak into homepage header stats
-- or the main leaderboard RPC, even when they have huge returns, trades, and marks.

\set ON_ERROR_STOP on
SET client_min_messages = notice;

DO $$
DECLARE
    v_before_header_30 INT;
    v_after_header_30 INT;
    v_before_lb INT;
    v_after_lb INT;
    v_swarm_id UUID := 'd0000000-0000-4000-8000-000000000099';
    v_swarm_sys_id UUID := 'd0000000-0000-4000-8000-000000000098';
BEGIN
    SELECT cohort_size INTO v_before_header_30
    FROM public.get_homepage_header_stats()
    WHERE window_days = 30;

    SELECT COUNT(*) INTO v_before_lb
    FROM public.get_llm_leaderboard_metrics(30);

    -- Insert two swarm portfolios (including one with a sys- prefix to test
    -- cohort filtering rather than relying on owner_id prefix alone).
    INSERT INTO public.portfolios (id, owner_id, total_equity, cohort) VALUES
        (v_swarm_id, 'swarm-exp-momentum', 50000.00, 'swarm'),
        (v_swarm_sys_id, 'sys-swarm-probe', 50000.00, 'swarm');

    INSERT INTO public.portfolio_performance (portfolio_id, date, total_equity, open_equity) VALUES
        (v_swarm_id, CURRENT_DATE - 100, 10000.00, NULL),
        (v_swarm_id, CURRENT_DATE - 40, 10000.00, NULL),
        (v_swarm_id, CURRENT_DATE - 7, 25000.00, NULL),
        (v_swarm_id, CURRENT_DATE, 50000.00, 40000.00),
        (v_swarm_sys_id, CURRENT_DATE - 100, 10000.00, NULL),
        (v_swarm_sys_id, CURRENT_DATE - 40, 10000.00, NULL),
        (v_swarm_sys_id, CURRENT_DATE - 7, 25000.00, NULL),
        (v_swarm_sys_id, CURRENT_DATE, 50000.00, 40000.00);

    INSERT INTO public.trades (portfolio_id, ticker, signal, executed_at) VALUES
        (v_swarm_id, 'SPY', 'BUY', CURRENT_DATE - 1),
        (v_swarm_sys_id, 'SPY', 'BUY', CURRENT_DATE - 1);

    SELECT cohort_size INTO v_after_header_30
    FROM public.get_homepage_header_stats()
    WHERE window_days = 30;

    SELECT COUNT(*) INTO v_after_lb
    FROM public.get_llm_leaderboard_metrics(30);

    IF v_after_header_30 <> v_before_header_30 THEN
        RAISE EXCEPTION 'Swarm portfolio leaked into get_homepage_header_stats(30): before=%, after=%',
            v_before_header_30, v_after_header_30;
    END IF;

    IF v_after_lb <> v_before_lb THEN
        RAISE EXCEPTION 'Swarm portfolio leaked into get_llm_leaderboard_metrics(30): before=%, after=%',
            v_before_lb, v_after_lb;
    END IF;

    -- Verify swarm tables accept rows and respect constraints.
    INSERT INTO public.swarm_slots (
        owner_id, portfolio_id, lane, role, display_name, archetype, charter, stagger_batch
    ) VALUES (
        'swarm-exp-momentum', v_swarm_id, 'daily_portfolio', 'exploratory',
        'Momentum Trend', 'momentum_trend', 'Ride confirmed multi-week relative strength leaders.', 0
    );

    INSERT INTO public.swarm_turns (
        owner_id, portfolio_id, epoch_number, lane, status, decisions_count, trades_executed
    ) VALUES (
        'swarm-exp-momentum', v_swarm_id, 1, 'daily_portfolio', 'ok', 2, 1
    );

    INSERT INTO public.swarm_trust_audits (
        portfolio_id, owner_id, verdict, verdict_reason, live_days, total_trades
    ) VALUES (
        v_swarm_id, 'swarm-exp-momentum', 'COLLECTING DATA', 'Need 60 live days.', 5, 1
    );

    -- Verify trades_reasoning_source_check permits 'swarm' provenance and rejects invalid sources.
    INSERT INTO public.trades (portfolio_id, ticker, signal, executed_at, reasoning_source)
    VALUES (v_swarm_id, 'NVDA', 'BUY', CURRENT_DATE, 'swarm');

    BEGIN
        INSERT INTO public.trades (portfolio_id, ticker, signal, executed_at, reasoning_source)
        VALUES (v_swarm_id, 'NVDA', 'BUY', CURRENT_DATE, 'invalid_source_probe');
        RAISE EXCEPTION 'trades_reasoning_source_check failed to reject invalid_source_probe';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;

    -- Verify Phase 2 predictor & live slots and swarm_predictions constraints.
    INSERT INTO public.swarm_slots (
        owner_id, portfolio_id, lane, role, display_name, archetype, charter, stagger_batch
    ) VALUES (
        'swarm-pred-spy-macro', v_swarm_sys_id, 'daily_spy', 'exploratory',
        'SPY Macro Predictor', 'spy_macro', 'Forecast daily SPY from yield curve and macro prints.', 0
    );

    INSERT INTO public.swarm_predictions (
        owner_id, portfolio_id, lane, epoch_number, target_date, ticker, direction,
        confidence, payload_json, prompt_variant_tag, status
    ) VALUES (
        'swarm-pred-spy-macro', v_swarm_sys_id, 'daily_spy', 1, CURRENT_DATE, 'SPY', 'UP',
        68.50, '{"expected_return_pct": 0.45}'::jsonb, 'swarm-pred-spy-macro-v1', 'pending'
    );

    -- Duplicate (owner_id, target_date) must be rejected.
    BEGIN
        INSERT INTO public.swarm_predictions (
            owner_id, portfolio_id, lane, epoch_number, target_date, ticker, direction
        ) VALUES (
            'swarm-pred-spy-macro', v_swarm_sys_id, 'daily_spy', 1, CURRENT_DATE, 'SPY', 'DOWN'
        );
        RAISE EXCEPTION 'swarm_predictions unique(owner_id, target_date) failed to reject duplicate';
    EXCEPTION WHEN unique_violation THEN
        NULL;
    END;

    -- Invalid lane must be rejected by CHECK constraint.
    BEGIN
        INSERT INTO public.swarm_predictions (
            owner_id, portfolio_id, lane, epoch_number, target_date, ticker, direction
        ) VALUES (
            'swarm-pred-spy-macro', v_swarm_sys_id, 'daily_portfolio', 1, CURRENT_DATE + 1, 'SPY', 'UP'
        );
        RAISE EXCEPTION 'swarm_predictions lane CHECK failed to reject daily_portfolio';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;

    RAISE NOTICE 'PASS swarm isolation & schema contracts';
END
$$;
