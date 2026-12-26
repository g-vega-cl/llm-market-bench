-- Contract tests for the homepage header stats read model.
--
-- Fixture (relative to CURRENT_DATE = D). The cohort mirrors the cohort dot
-- plot: every active (non-archived) portfolio with at least one trade and
-- per-window portfolio_performance marks, including books that
-- get_llm_leaderboard_metrics excludes (live-spy-trader, lin-renko-agent-*).
--
--   A (claude-haiku, PROMOTED):           D-100 10000, 30D +5.00%, 7D +0.96%, 1D open 10200 -> close 10500
--   B (sys-header-b, NO EDGE):            D-100 10000, 30D -2.00%, 7D -1.01%, 1D open 9900  -> close 9800
--   C (sys-header-c, COLLECTING DATA):    D-100 10000, 30D +1.00%, 7D  0.00%, 1D open 10000 -> close 10100
--   U (sys-header-unaudited, no audit):   D-100 10000, 30D +20.00%, 7D +9.09%, 1D open 11000 -> close 12000
--   K (sys-header-young, D-10 first mark): excluded from 30D/90D; D-10 12900, 7D +0.78%, 1D open 12900 -> close 13000
--   L (live-spy-trader):                  D-100 10000, 30D +2.50%, 7D +2.50%, 1D open 10200 -> close 10250
--   R (lin-renko-agent-deepseek-flash):   D-100 10000, 30D +3.00%, 7D +1.98%, 1D open 10250 -> close 10300
--   X (deepseek-v4-flash, archived):      huge +200% return; trade + marks present, must stay excluded
--   Z (sys-header-notrade):               marks present but zero trades; must stay excluded
--   SPY closes: D-100 395, D-30 500, D-7 420, D-1 405, D 410 (open 400).

\set ON_ERROR_STOP on
SET client_min_messages = notice;

-- 1. Clean slate --------------------------------------------------------------
TRUNCATE TABLE
    public.portfolio_trust_audits,
    public.portfolio_performance,
    public.price_history,
    public.trades,
    public.position_pnl,
    public.market_data_cache,
    public.decisions,
    public.daily_predictions,
    public.strategy_recipes,
    public.user_bot_leaderboard_stats,
    public.portfolios
CASCADE;

-- 2. Fixtures -----------------------------------------------------------------
INSERT INTO public.portfolios (id, owner_id, total_equity) VALUES
    ('c0000000-0000-4000-8000-000000000001', 'claude-haiku', 10500.00),
    ('c0000000-0000-4000-8000-000000000002', 'sys-header-b', 9800.00),
    ('c0000000-0000-4000-8000-000000000003', 'sys-header-c', 10100.00),
    ('c0000000-0000-4000-8000-000000000004', 'sys-header-young', 13000.00),
    ('c0000000-0000-4000-8000-000000000005', 'sys-header-unaudited', 12000.00),
    ('c0000000-0000-4000-8000-000000000006', 'deepseek-v4-flash', 30000.00),
    ('c0000000-0000-4000-8000-000000000007', 'live-spy-trader', 10250.00),
    ('c0000000-0000-4000-8000-000000000008', 'lin-renko-agent-deepseek-flash', 10300.00),
    ('c0000000-0000-4000-8000-000000000009', 'sys-header-notrade', 15000.00);

INSERT INTO public.portfolio_performance (portfolio_id, date, total_equity, open_equity) VALUES
    ('c0000000-0000-4000-8000-000000000001', CURRENT_DATE - 100, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000001', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000001', CURRENT_DATE - 7, 10400.00, NULL),
    ('c0000000-0000-4000-8000-000000000002', CURRENT_DATE - 100, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000002', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000002', CURRENT_DATE - 7, 9900.00, NULL),
    ('c0000000-0000-4000-8000-000000000003', CURRENT_DATE - 100, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000003', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000003', CURRENT_DATE - 7, 10100.00, NULL),
    ('c0000000-0000-4000-8000-000000000005', CURRENT_DATE - 100, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000005', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000005', CURRENT_DATE - 7, 11000.00, NULL),
    -- Archived owner with huge return and valid anchor marks: must stay excluded.
    ('c0000000-0000-4000-8000-000000000006', CURRENT_DATE - 100, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000006', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000006', CURRENT_DATE - 7, 10000.00, NULL),
    -- Young book: first mark D-10 (has 7D/All anchors, no 30D/90D anchor).
    ('c0000000-0000-4000-8000-000000000004', CURRENT_DATE - 10, 12900.00, NULL),
    -- Non-leaderboard active books that the header cohort must keep.
    ('c0000000-0000-4000-8000-000000000007', CURRENT_DATE - 100, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000007', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000007', CURRENT_DATE - 7, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000008', CURRENT_DATE - 100, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000008', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000008', CURRENT_DATE - 7, 10100.00, NULL),
    -- Active marks but zero trades: must stay excluded from every window.
    ('c0000000-0000-4000-8000-000000000009', CURRENT_DATE - 100, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000009', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000009', CURRENT_DATE - 7, 11000.00, NULL),
    -- Latest session: close equals portfolios.total_equity; open_equity is session open.
    ('c0000000-0000-4000-8000-000000000001', CURRENT_DATE, 10500.00, 10200.00),
    ('c0000000-0000-4000-8000-000000000002', CURRENT_DATE, 9800.00, 9900.00),
    ('c0000000-0000-4000-8000-000000000003', CURRENT_DATE, 10100.00, 10000.00),
    ('c0000000-0000-4000-8000-000000000004', CURRENT_DATE, 13000.00, 12900.00),
    ('c0000000-0000-4000-8000-000000000005', CURRENT_DATE, 12000.00, 11000.00),
    ('c0000000-0000-4000-8000-000000000006', CURRENT_DATE, 30000.00, 10000.00),
    ('c0000000-0000-4000-8000-000000000007', CURRENT_DATE, 10250.00, 10200.00),
    ('c0000000-0000-4000-8000-000000000008', CURRENT_DATE, 10300.00, 10250.00),
    ('c0000000-0000-4000-8000-000000000009', CURRENT_DATE, 15000.00, 11000.00);

-- Every active book except Z has traded; archived X also has trades so its
-- exclusion is proven to come from the archived-owner list.
INSERT INTO public.trades (portfolio_id, ticker, signal, executed_at) VALUES
    ('c0000000-0000-4000-8000-000000000001', 'SPY', 'BUY', CURRENT_DATE - 1),
    ('c0000000-0000-4000-8000-000000000002', 'SPY', 'BUY', CURRENT_DATE - 1),
    ('c0000000-0000-4000-8000-000000000003', 'SPY', 'BUY', CURRENT_DATE - 1),
    ('c0000000-0000-4000-8000-000000000004', 'SPY', 'BUY', CURRENT_DATE - 1),
    ('c0000000-0000-4000-8000-000000000005', 'SPY', 'BUY', CURRENT_DATE - 1),
    ('c0000000-0000-4000-8000-000000000006', 'SPY', 'BUY', CURRENT_DATE - 1),
    ('c0000000-0000-4000-8000-000000000007', 'SPY', 'BUY', CURRENT_DATE - 1),
    ('c0000000-0000-4000-8000-000000000008', 'SPY', 'BUY', CURRENT_DATE - 1);

INSERT INTO public.portfolio_trust_audits
    (portfolio_id, verdict, live_days, total_trades, alpaca_match_pct, auditor_passed) VALUES
    ('c0000000-0000-4000-8000-000000000001', 'PROMOTED',        65, 20, 100, TRUE),
    ('c0000000-0000-4000-8000-000000000002', 'NO EDGE',         70, 12,  96, TRUE),
    ('c0000000-0000-4000-8000-000000000003', 'COLLECTING DATA', 17,  4,  80, FALSE);

INSERT INTO public.price_history (ticker, fetched_at, open, close) VALUES
    ('SPY', (CURRENT_DATE - 100)::timestamptz, 390, 395),
    ('SPY', (CURRENT_DATE - 30)::timestamptz, 495, 500),
    ('SPY', (CURRENT_DATE - 7)::timestamptz, 418, 420),
    ('SPY', (CURRENT_DATE - 1)::timestamptz, 400, 405);

-- 3. Without today's SPY bar the 1D row is unknown (no stale fallback) --------
DO $$
DECLARE
    r RECORD;
    n INT;
BEGIN
    SELECT COUNT(*) INTO n FROM public.get_homepage_header_stats();
    IF n <> 5 THEN
        RAISE EXCEPTION 'expected 5 window rows, got %', n;
    END IF;

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 1;
    IF r.anchor_date IS NOT NULL OR r.as_of IS NOT NULL
       OR r.cohort_size <> 0
       OR r.best_excess_pct IS NOT NULL OR r.avg_excess_pct IS NOT NULL
       OR r.med_excess_pct IS NOT NULL OR r.spy_pct IS NOT NULL THEN
        RAISE EXCEPTION '1D must be unknown without a same-session SPY bar: %', row_to_json(r);
    END IF;

    -- 7D: A/B/C/U/K/L/R (archived X and zero-trade Z excluded) against SPY -3.5714.
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 7;
    IF r.anchor_date <> CURRENT_DATE - 7 OR r.as_of <> CURRENT_DATE - 1
       OR r.cohort_size <> 7
       OR r.best_excess_pct <> 12.66 OR r.avg_excess_pct <> 5.61
       OR r.med_excess_pct <> 4.53 OR r.spy_pct <> -3.57 THEN
        RAISE EXCEPTION '7D mismatch before D bar: %', row_to_json(r);
    END IF;

    -- 30D: K has no mark <= D-30, X/Z excluded; 6 books against SPY -19.00.
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 30;
    IF r.anchor_date <> CURRENT_DATE - 30 OR r.as_of <> CURRENT_DATE - 1
       OR r.cohort_size <> 6
       OR r.best_excess_pct <> 39.00 OR r.avg_excess_pct <> 23.92
       OR r.med_excess_pct <> 21.75 OR r.spy_pct <> -19.00 THEN
        RAISE EXCEPTION '30D mismatch before D bar: %', row_to_json(r);
    END IF;

    -- 90D: 6 books have D-100 marks; SPY D-100 395 -> D-1 405 (+2.53%).
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 90;
    IF r.anchor_date <> CURRENT_DATE - 90 OR r.as_of <> CURRENT_DATE - 1
       OR r.cohort_size <> 6
       OR r.best_excess_pct <> 17.47 OR r.avg_excess_pct <> 2.39
       OR r.med_excess_pct <> 0.22 OR r.spy_pct <> 2.53 THEN
        RAISE EXCEPTION '90D mismatch before D bar: %', row_to_json(r);
    END IF;

    -- All: per-book inception. 10000 books from D-100; K from D-10 12900 with SPY base D-30 500.
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 0;
    IF r.anchor_date IS NOT NULL OR r.as_of <> CURRENT_DATE - 1
       OR r.cohort_size <> 7
       OR r.best_excess_pct <> 19.78 OR r.avg_excess_pct <> 4.87
       OR r.med_excess_pct <> 0.47 OR r.spy_pct IS NOT NULL THEN
        RAISE EXCEPTION 'All mismatch before D bar: %', row_to_json(r);
    END IF;
END $$;

-- 4. Today's SPY bar (open 400 -> close 410) unlocks the session 1D ----------
INSERT INTO public.price_history (ticker, fetched_at, open, close) VALUES
    ('SPY', CURRENT_DATE::timestamptz, 400, 410);

DO $$
DECLARE
    r RECORD;
BEGIN
    IF (SELECT array_agg(window_days) FROM public.get_homepage_header_stats())
        <> ARRAY[1, 7, 30, 90, 0] THEN
        RAISE EXCEPTION 'window rows must be ordered 1, 7, 30, 90, 0';
    END IF;

    -- 1D: 7 cohort books participate (A/B/C/U/K/L/R); X/Z excluded.
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 1;
    IF r.anchor_date <> CURRENT_DATE OR r.as_of <> CURRENT_DATE
       OR r.cohort_size <> 7
       OR r.best_excess_pct <> 6.59 OR r.avg_excess_pct <> -0.53
       OR r.med_excess_pct <> -1.72 OR r.spy_pct <> 2.50 THEN
        RAISE EXCEPTION '1D mismatch: %', row_to_json(r);
    END IF;

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 7;
    IF r.anchor_date <> CURRENT_DATE - 7 OR r.as_of <> CURRENT_DATE
       OR r.cohort_size <> 7
       OR r.best_excess_pct <> 11.47 OR r.avg_excess_pct <> 4.42
       OR r.med_excess_pct <> 3.34 OR r.spy_pct <> -2.38 THEN
        RAISE EXCEPTION '7D mismatch: %', row_to_json(r);
    END IF;

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 30;
    IF r.anchor_date <> CURRENT_DATE - 30 OR r.as_of <> CURRENT_DATE
       OR r.cohort_size <> 6
       OR r.best_excess_pct <> 38.00 OR r.avg_excess_pct <> 22.92
       OR r.med_excess_pct <> 20.75 OR r.spy_pct <> -18.00 THEN
        RAISE EXCEPTION '30D mismatch: %', row_to_json(r);
    END IF;

    -- 90D: SPY D-100 395 -> D 410 (+3.80%).
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 90;
    IF r.anchor_date <> CURRENT_DATE - 90 OR r.as_of <> CURRENT_DATE
       OR r.cohort_size <> 6
       OR r.best_excess_pct <> 16.20 OR r.avg_excess_pct <> 1.12
       OR r.med_excess_pct <> -1.05 OR r.spy_pct <> 3.80 THEN
        RAISE EXCEPTION '90D mismatch: %', row_to_json(r);
    END IF;

    -- All: SPY latest close 410; each book keeps its own inception anchor.
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 0;
    IF r.anchor_date IS NOT NULL OR r.as_of <> CURRENT_DATE
       OR r.cohort_size <> 7
       OR r.best_excess_pct <> 18.78 OR r.avg_excess_pct <> 3.64
       OR r.med_excess_pct <> -0.80 OR r.spy_pct IS NOT NULL THEN
        RAISE EXCEPTION 'All mismatch: %', row_to_json(r);
    END IF;
END $$;

-- 5. Dropping trust audit rows does NOT shrink the active cohort -------------
DELETE FROM public.portfolio_trust_audits;

DO $$
DECLARE
    r RECORD;
BEGIN
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 30;
    IF r.cohort_size <> 6
       OR r.best_excess_pct <> 38.00 OR r.avg_excess_pct <> 22.92
       OR r.med_excess_pct <> 20.75 THEN
        RAISE EXCEPTION 'cohort must not depend on trust audits: %', row_to_json(r);
    END IF;
END $$;

-- 6. A newer session missing a mark must not blank or move an older valid 1D --
INSERT INTO public.portfolio_performance (portfolio_id, date, total_equity, open_equity) VALUES
    ('c0000000-0000-4000-8000-000000000001', CURRENT_DATE + 1, 10600.00, NULL);

DO $$
DECLARE
    r RECORD;
BEGIN
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 1;
    IF r.anchor_date <> CURRENT_DATE OR r.as_of <> CURRENT_DATE
       OR r.cohort_size <> 7
       OR r.best_excess_pct <> 6.59 OR r.avg_excess_pct <> -0.53
       OR r.med_excess_pct <> -1.72 OR r.spy_pct <> 2.50 THEN
        RAISE EXCEPTION 'newer row without open_equity moved 1D: %', row_to_json(r);
    END IF;

    UPDATE public.portfolio_performance
    SET open_equity = 10500.00
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000001'
      AND date = CURRENT_DATE + 1;

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 1;
    IF r.anchor_date <> CURRENT_DATE OR r.cohort_size <> 7
       OR r.best_excess_pct <> 6.59 THEN
        RAISE EXCEPTION 'newer row without SPY bar moved 1D: %', row_to_json(r);
    END IF;
END $$;

-- Complete newer session advances 1D (SPY 410 -> 415, +1.2195%).
INSERT INTO public.price_history (ticker, fetched_at, open, close) VALUES
    ('SPY', (CURRENT_DATE + 1)::timestamptz, 410, 415);

DO $$
DECLARE
    r RECORD;
BEGIN
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 1;
    IF r.anchor_date <> CURRENT_DATE + 1 OR r.as_of <> CURRENT_DATE + 1
       OR r.cohort_size <> 1
       OR r.best_excess_pct <> -0.27 OR r.avg_excess_pct <> -0.27
       OR r.med_excess_pct <> -0.27 OR r.spy_pct <> 1.22 THEN
        RAISE EXCEPTION 'newer complete session should anchor 1D: %', row_to_json(r);
    END IF;
END $$;

-- 7. Empty portfolios table still returns five rows, zero count, NULL stats -
TRUNCATE TABLE public.portfolio_performance, public.portfolios CASCADE;

DO $$
DECLARE
    r RECORD;
    n INT;
BEGIN
    SELECT COUNT(*) INTO n FROM public.get_homepage_header_stats();
    IF n <> 5 THEN
        RAISE EXCEPTION 'empty cohort: expected 5 rows, got %', n;
    END IF;

    FOR r IN SELECT * FROM public.get_homepage_header_stats() LOOP
        IF r.cohort_size <> 0
           OR r.best_excess_pct IS NOT NULL OR r.avg_excess_pct IS NOT NULL
           OR r.med_excess_pct IS NOT NULL THEN
            RAISE EXCEPTION 'empty cohort window % carried aggregates: %', r.window_days, row_to_json(r);
        END IF;
    END LOOP;

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 30;
    IF r.spy_pct <> -18.00 THEN
        RAISE EXCEPTION 'empty cohort benchmark should still read the SPY window: %', row_to_json(r);
    END IF;

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 1;
    IF r.anchor_date IS NOT NULL OR r.as_of IS NOT NULL OR r.spy_pct IS NOT NULL THEN
        RAISE EXCEPTION 'empty cohort 1D row must be entirely NULL: %', row_to_json(r);
    END IF;
END $$;
