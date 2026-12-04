-- Contract tests for 20261204190000_atomic_daily_session_legs.sql.
-- Run through scripts/test_daily_session_legs.sh after 000_daily_session_stub.sql
-- and the migration itself.

DO $$
DECLARE
    v_pf UUID := '11111111-1111-1111-1111-111111111101'::uuid;
    v_pf2 UUID := '11111111-1111-1111-1111-111111111102'::uuid;
    v_buy UUID := '22222222-2222-2222-2222-222222222201'::uuid;
    v_sell UUID := '22222222-2222-2222-2222-222222222202'::uuid;
    v_short UUID := '22222222-2222-2222-2222-222222222203'::uuid;
    v_cover UUID := '22222222-2222-2222-2222-222222222204'::uuid;
    v_extra UUID := '22222222-2222-2222-2222-222222222205'::uuid;
    v_cash NUMERIC;
    v_realized NUMERIC;
    v_result JSONB;
BEGIN
    INSERT INTO public.portfolios (id, owner_id, cash_balance) VALUES (v_pf, 'sys-daily-spy-test', 10000.00);
    INSERT INTO public.portfolios (id, owner_id, cash_balance) VALUES (v_pf2, 'sys-daily-tlt-test', 1000.00);

    -- 1. Entry debits the cash, writes the position and the row in one call.
    v_result := public.open_daily_session_leg(v_pf, v_buy, 'SPY', 'BUY', 10, 734.00, '2026-12-04T14:31:00Z', NULL, '2026-12-04');
    IF (v_result->>'cash_balance')::numeric <> 2660.00 THEN
        RAISE EXCEPTION 'entry cash: expected 2660.00, got %', v_result->>'cash_balance';
    END IF;
    IF (SELECT quantity FROM public.portfolio_positions WHERE portfolio_id = v_pf AND ticker = 'SPY') <> 10 THEN
        RAISE EXCEPTION 'entry did not create the position';
    END IF;

    -- 2. A replay of the same leg writes nothing and returns the same numbers.
    v_result := public.open_daily_session_leg(v_pf, v_buy, 'SPY', 'BUY', 10, 734.00, '2026-12-04T14:31:00Z', NULL, '2026-12-04');
    IF (v_result->>'already')::boolean IS NOT TRUE THEN
        RAISE EXCEPTION 'entry replay was not recognised as a replay';
    END IF;
    IF (SELECT COUNT(*) FROM public.trades WHERE id = v_buy) <> 1 THEN
        RAISE EXCEPTION 'entry replay duplicated the row';
    END IF;

    -- 3. The close credits the proceeds, stamps the entry and clears the position.
    v_result := public.close_daily_session_leg(v_pf, v_sell, v_buy, 'SPY', 'SELL', 10, 740.00, 60.00, 7400.00,
                                               '2026-12-04T20:57:00Z', NULL, '2026-12-04', TRUE);
    IF (v_result->>'cash_balance')::numeric <> 10060.00 THEN
        RAISE EXCEPTION 'close cash: expected 10060.00, got %', v_result->>'cash_balance';
    END IF;
    IF (SELECT realized_pnl FROM public.trades WHERE id = v_buy) <> 60.00 THEN
        RAISE EXCEPTION 'close did not stamp the entry leg';
    END IF;
    IF EXISTS (SELECT 1 FROM public.portfolio_positions WHERE portfolio_id = v_pf AND ticker = 'SPY') THEN
        RAISE EXCEPTION 'close did not clear the position';
    END IF;

    -- 4. The same close again is the same leg: no second credit.
    v_result := public.close_daily_session_leg(v_pf, v_sell, v_buy, 'SPY', 'SELL', 10, 740.00, 60.00, 7400.00,
                                               '2026-12-04T20:57:00Z', NULL, '2026-12-04', TRUE);
    IF (v_result->>'already')::boolean IS NOT TRUE THEN
        RAISE EXCEPTION 'close replay was not recognised';
    END IF;
    SELECT cash_balance INTO v_cash FROM public.portfolios WHERE id = v_pf;
    IF v_cash <> 10060.00 THEN
        RAISE EXCEPTION 'close replay credited twice: %', v_cash;
    END IF;

    -- 5. A second close on the same portfolio applies a delta, not an absolute balance.
    v_result := public.close_daily_session_leg(v_pf, v_extra, NULL, 'SPY', 'SELL', 1, 100.00, 10.00, 100.00,
                                               '2026-12-04T20:58:00Z', NULL, '2026-12-04', FALSE);
    SELECT cash_balance INTO v_cash FROM public.portfolios WHERE id = v_pf;
    IF v_cash <> 10160.00 THEN
        RAISE EXCEPTION 'delta close expected 10160.00, got %', v_cash;
    END IF;

    -- 6. A losing cover larger than residual cash is represented, not clamped.
    v_result := public.open_daily_session_leg(v_pf2, v_short, 'TLT', 'SHORT', 13, 710.00, '2026-12-04T14:31:00Z', 'NO_MIRROR', '2026-12-04');
    v_result := public.close_daily_session_leg(v_pf2, v_cover, v_short, 'TLT', 'COVER', 13, 720.00, -130.00, -130.00,
                                               '2026-12-04T20:50:00Z', 'NO_MIRROR', '2026-12-04', FALSE);
    SELECT cash_balance INTO v_cash FROM public.portfolios WHERE id = v_pf2;
    IF v_cash <> 870.00 THEN
        RAISE EXCEPTION 'losing cover expected 870.00, got %', v_cash;
    END IF;

    v_result := public.close_daily_session_leg(v_pf2, '22222222-2222-2222-2222-222222222206'::uuid, v_short, 'TLT', 'COVER', 13, 790.00, -1040.00, -1040.00,
                                               '2026-12-04T20:51:00Z', 'NO_MIRROR', '2026-12-04', FALSE);
    SELECT cash_balance INTO v_cash FROM public.portfolios WHERE id = v_pf2;
    IF v_cash <> -170.00 THEN
        RAISE EXCEPTION 'negative balance expected -170.00, got %', v_cash;
    END IF;

    RAISE NOTICE 'daily session leg contracts: all assertions passed';
END;
$$;
