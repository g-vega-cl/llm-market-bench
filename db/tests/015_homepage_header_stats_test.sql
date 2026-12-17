-- Contract tests for the homepage header stats read model.
--
-- Fixture (relative to CURRENT_DATE = D):
--   cohort A (claude-haiku, PROMOTED):   30D +5.00%, 7D +0.96%, 1D open 10200 -> close 10500
--   cohort B (sys-header-b, COLLECTING): 30D -2.00%, 7D -1.01%, 1D open 9900  -> close 9800
--   cohort C (sys-header-c, COLLECTING): 30D +1.00%, 7D  0.00%, 1D open 10000 -> close 10100
--   excluded D (NO EDGE), E (unaudited), F (DECAYING) carry huge returns so any
--   leak shows up immediately in Best.
--   SPY closes: D-30 500, D-7 420, D-1 405, D 410 (open 400).

\set ON_ERROR_STOP on
SET client_min_messages = notice;

-- 1. Clean slate (the 011 contract runs earlier in the same throwaway DB) -----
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

-- 2. Fixtures ----------------------------------------------------------------
INSERT INTO public.portfolios (id, owner_id, total_equity) VALUES
    ('c0000000-0000-4000-8000-000000000001', 'claude-haiku', 10500.00),
    ('c0000000-0000-4000-8000-000000000002', 'sys-header-b', 9800.00),
    ('c0000000-0000-4000-8000-000000000003', 'sys-header-c', 10100.00),
    ('c0000000-0000-4000-8000-000000000004', 'sys-header-noedge', 20000.00),
    ('c0000000-0000-4000-8000-000000000005', 'sys-header-unaudited', 15000.00),
    ('c0000000-0000-4000-8000-000000000006', 'sys-header-decaying', 19000.00);

INSERT INTO public.portfolio_performance (portfolio_id, date, total_equity, open_equity) VALUES
    -- 30D anchor (D-40) and 7D anchor (D-7) marks; no opens on these rows.
    ('c0000000-0000-4000-8000-000000000001', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000001', CURRENT_DATE - 7, 10400.00, NULL),
    ('c0000000-0000-4000-8000-000000000002', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000002', CURRENT_DATE - 7, 9900.00, NULL),
    ('c0000000-0000-4000-8000-000000000003', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000003', CURRENT_DATE - 7, 10100.00, NULL),
    -- Latest session: rolling close equals portfolios.total_equity; open_equity is the session open.
    ('c0000000-0000-4000-8000-000000000001', CURRENT_DATE, 10500.00, 10200.00),
    ('c0000000-0000-4000-8000-000000000002', CURRENT_DATE, 9800.00, 9900.00),
    ('c0000000-0000-4000-8000-000000000003', CURRENT_DATE, 10100.00, 10000.00),
    ('c0000000-0000-4000-8000-000000000004', CURRENT_DATE, 20000.00, 10000.00),
    ('c0000000-0000-4000-8000-000000000005', CURRENT_DATE, 15000.00, 10000.00),
    ('c0000000-0000-4000-8000-000000000006', CURRENT_DATE, 19000.00, 10000.00);

INSERT INTO public.portfolio_trust_audits (portfolio_id, verdict) VALUES
    ('c0000000-0000-4000-8000-000000000001', 'PROMOTED'),
    ('c0000000-0000-4000-8000-000000000002', 'COLLECTING DATA'),
    ('c0000000-0000-4000-8000-000000000003', 'COLLECTING DATA'),
    ('c0000000-0000-4000-8000-000000000004', 'NO EDGE'),
    ('c0000000-0000-4000-8000-000000000006', 'DECAYING');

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
    IF n <> 3 THEN
        RAISE EXCEPTION 'expected 3 window rows, got %', n;
    END IF;

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 1;
    IF r.anchor_date IS NOT NULL OR r.as_of IS NOT NULL
       OR r.cohort_size <> 0
       OR r.best_excess_pct IS NOT NULL OR r.avg_excess_pct IS NOT NULL
       OR r.med_excess_pct IS NOT NULL OR r.spy_pct IS NOT NULL THEN
        RAISE EXCEPTION '1D must be unknown without a same-session SPY bar: %', row_to_json(r);
    END IF;

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 7;
    IF r.anchor_date <> CURRENT_DATE - 7 OR r.as_of <> CURRENT_DATE - 1
       OR r.cohort_size <> 3
       OR r.best_excess_pct <> 4.53 OR r.avg_excess_pct <> 3.55
       OR r.med_excess_pct <> 3.57 OR r.spy_pct <> -3.57 THEN
        RAISE EXCEPTION '7D mismatch before D bar: %', row_to_json(r);
    END IF;

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 30;
    IF r.anchor_date <> CURRENT_DATE - 30 OR r.as_of <> CURRENT_DATE - 1
       OR r.cohort_size <> 3
       OR r.best_excess_pct <> 24.00 OR r.avg_excess_pct <> 20.33
       OR r.med_excess_pct <> 20.00 OR r.spy_pct <> -19.00 THEN
        RAISE EXCEPTION '30D mismatch before D bar: %', row_to_json(r);
    END IF;
END $$;

-- 4. Today's SPY bar (open 400 -> close 410) unlocks the session 1D ----------
INSERT INTO public.price_history (ticker, fetched_at, open, close) VALUES
    ('SPY', CURRENT_DATE::timestamptz, 400, 410);

DO $$
DECLARE
    r RECORD;
BEGIN
    -- Ordering is 1, 7, 30.
    IF (SELECT array_agg(window_days) FROM public.get_homepage_header_stats())
        <> ARRAY[1, 7, 30] THEN
        RAISE EXCEPTION 'window rows must be ordered 1, 7, 30';
    END IF;

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 1;
    -- A: 10200 -> 10500 = +2.9412; B: 9900 -> 9800 = -1.0101; C: 10000 -> 10100 = +1.0
    -- SPY: 400 -> 410 = +2.5. Excess: 0.4412, -3.5101, -1.5 -> best 0.44, avg -1.52, med -1.50.
    IF r.anchor_date <> CURRENT_DATE OR r.as_of <> CURRENT_DATE
       OR r.cohort_size <> 3
       OR r.best_excess_pct <> 0.44 OR r.avg_excess_pct <> -1.52
       OR r.med_excess_pct <> -1.50 OR r.spy_pct <> 2.50 THEN
        RAISE EXCEPTION '1D mismatch: %', row_to_json(r);
    END IF;

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 7;
    IF r.anchor_date <> CURRENT_DATE - 7 OR r.as_of <> CURRENT_DATE
       OR r.cohort_size <> 3
       OR r.best_excess_pct <> 3.34 OR r.avg_excess_pct <> 2.36
       OR r.med_excess_pct <> 2.38 OR r.spy_pct <> -2.38 THEN
        RAISE EXCEPTION '7D mismatch: %', row_to_json(r);
    END IF;

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 30;
    IF r.anchor_date <> CURRENT_DATE - 30 OR r.as_of <> CURRENT_DATE
       OR r.cohort_size <> 3
       OR r.best_excess_pct <> 23.00 OR r.avg_excess_pct <> 19.33
       OR r.med_excess_pct <> 19.00 OR r.spy_pct <> -18.00 THEN
        RAISE EXCEPTION '30D mismatch: %', row_to_json(r);
    END IF;
END $$;

-- 5. The cohort gate drops NO EDGE / DECAYING / unaudited books --------------
--    (D +100%, E +50%, F +90% on 30D; none may appear above.)
DO $$
DECLARE
    r RECORD;
BEGIN
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 30;
    IF r.cohort_size <> 3 OR r.best_excess_pct <> 23.00 THEN
        RAISE EXCEPTION 'cohort leaked excluded books: %', row_to_json(r);
    END IF;

    -- A nudge to NO EDGE removes that book; the verdict is the gate, not the fund.
    UPDATE public.portfolio_trust_audits SET verdict = 'NO EDGE'
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000002';
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 30;
    IF r.cohort_size <> 2 THEN
        RAISE EXCEPTION 'NO EDGE book stayed in cohort: %', row_to_json(r);
    END IF;
    UPDATE public.portfolio_trust_audits SET verdict = 'COLLECTING DATA'
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000002';
END $$;

-- 6. A newer session missing a mark must not blank or move an older valid 1D --
INSERT INTO public.portfolio_performance (portfolio_id, date, total_equity, open_equity) VALUES
    ('c0000000-0000-4000-8000-000000000001', CURRENT_DATE + 1, 10600.00, NULL);

DO $$
DECLARE
    r RECORD;
BEGIN
    -- A newer row with no open_equity (no SPY bar either) is ignored.
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 1;
    IF r.anchor_date <> CURRENT_DATE OR r.as_of <> CURRENT_DATE
       OR r.cohort_size <> 3
       OR r.best_excess_pct <> 0.44 OR r.avg_excess_pct <> -1.52
       OR r.med_excess_pct <> -1.50 OR r.spy_pct <> 2.50 THEN
        RAISE EXCEPTION 'newer row without open_equity moved 1D: %', row_to_json(r);
    END IF;

    -- Give the newer row an open_equity but still no SPY bar: still ignored.
    UPDATE public.portfolio_performance
    SET open_equity = 10500.00
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000001'
      AND date = CURRENT_DATE + 1;

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 1;
    IF r.anchor_date <> CURRENT_DATE OR r.cohort_size <> 3
       OR r.best_excess_pct <> 0.44 THEN
        RAISE EXCEPTION 'newer row without SPY bar moved 1D: %', row_to_json(r);
    END IF;
END $$;

-- Now the newer session has both a cohort open and a SPY bar (410 -> 415, +1.2195%):
-- 1D moves to it and only the book with an open there participates.
-- Book excess: (10600 - 10500) / 10500 * 100 - 1.2195122 = -0.26713 -> -0.27.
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

-- 7. Empty cohort still returns three rows, zero count, NULL aggregates ------
DELETE FROM public.portfolio_trust_audits;

DO $$
DECLARE
    r RECORD;
    n INT;
BEGIN
    SELECT COUNT(*) INTO n FROM public.get_homepage_header_stats();
    IF n <> 3 THEN
        RAISE EXCEPTION 'empty cohort: expected 3 rows, got %', n;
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
END $$;
