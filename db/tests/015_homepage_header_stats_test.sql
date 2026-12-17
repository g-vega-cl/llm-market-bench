-- Contract tests for the homepage header stats read model.
--
-- Fixture (relative to CURRENT_DATE = D). The cohort gate mirrors the 180D
-- Trustworthy chart's `isArenaEligible`: ranked (in
-- `get_llm_leaderboard_metrics(30)`), live_days >= 60, total_trades >= 10,
-- alpaca_match_pct >= 95, auditor_passed, verdict not COLLECTING DATA /
-- DECAYING.
--
--   A (claude-haiku, PROMOTED, 65d/20/100):       30D +5.00%, 7D +0.96%, 1D open 10200 -> close 10500
--   B (sys-header-b, NO EDGE, 70d/12/96):         30D -2.00%, 7D -1.01%, 1D open 9900  -> close 9800
--   C (sys-header-c, NO EDGE, 60d/10/95):         30D +1.00%, 7D  0.00%, 1D open 10000 -> close 10100
--   K (sys-header-young, NO EDGE, 60d/15/100):    no mark <= D-30 (30D excluded); D-10 12900,
--                                                 7D +0.78%, 1D open 12900 -> close 13000
--   excluded, each with a huge 30D return so any leak shows in Best:
--     D  sys-header-days       live_days 59
--     E  sys-header-trades     total_trades 9
--     F  sys-header-match      alpaca_match_pct 94.9
--     G  sys-header-auditor    auditor_passed = false
--     H  sys-header-collecting verdict COLLECTING DATA
--     I  sys-header-decaying   verdict DECAYING
--     J  sys-header-unaudited  no audit row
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
    ('c0000000-0000-4000-8000-000000000004', 'sys-header-young', 13000.00),
    ('c0000000-0000-4000-8000-000000000005', 'sys-header-days', 20000.00),
    ('c0000000-0000-4000-8000-000000000006', 'sys-header-trades', 21000.00),
    ('c0000000-0000-4000-8000-000000000007', 'sys-header-match', 22000.00),
    ('c0000000-0000-4000-8000-000000000008', 'sys-header-auditor', 23000.00),
    ('c0000000-0000-4000-8000-000000000009', 'sys-header-collecting', 24000.00),
    ('c0000000-0000-4000-8000-00000000000a', 'sys-header-decaying', 25000.00),
    ('c0000000-0000-4000-8000-00000000000b', 'sys-header-unaudited', 26000.00);

INSERT INTO public.portfolio_performance (portfolio_id, date, total_equity, open_equity) VALUES
    -- Cohort anchors: 30D anchor (D-40) and 7D anchor (D-7) marks; no opens on these rows.
    ('c0000000-0000-4000-8000-000000000001', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000001', CURRENT_DATE - 7, 10400.00, NULL),
    ('c0000000-0000-4000-8000-000000000002', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000002', CURRENT_DATE - 7, 9900.00, NULL),
    ('c0000000-0000-4000-8000-000000000003', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000003', CURRENT_DATE - 7, 10100.00, NULL),
    -- Young cleared book: first mark D-10 (so it has a 7D anchor, no 30D anchor).
    ('c0000000-0000-4000-8000-000000000004', CURRENT_DATE - 10, 12900.00, NULL),
    -- Excluded books: a mark at the 30D anchor so their (huge) returns are real.
    ('c0000000-0000-4000-8000-000000000005', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000006', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000007', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000008', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-000000000009', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-00000000000a', CURRENT_DATE - 40, 10000.00, NULL),
    ('c0000000-0000-4000-8000-00000000000b', CURRENT_DATE - 40, 10000.00, NULL),
    -- Latest session: close equals portfolios.total_equity; open_equity is the session open.
    ('c0000000-0000-4000-8000-000000000001', CURRENT_DATE, 10500.00, 10200.00),
    ('c0000000-0000-4000-8000-000000000002', CURRENT_DATE, 9800.00, 9900.00),
    ('c0000000-0000-4000-8000-000000000003', CURRENT_DATE, 10100.00, 10000.00),
    ('c0000000-0000-4000-8000-000000000004', CURRENT_DATE, 13000.00, 12900.00),
    ('c0000000-0000-4000-8000-000000000005', CURRENT_DATE, 20000.00, 10000.00),
    ('c0000000-0000-4000-8000-000000000006', CURRENT_DATE, 21000.00, 10000.00),
    ('c0000000-0000-4000-8000-000000000007', CURRENT_DATE, 22000.00, 10000.00),
    ('c0000000-0000-4000-8000-000000000008', CURRENT_DATE, 23000.00, 10000.00),
    ('c0000000-0000-4000-8000-000000000009', CURRENT_DATE, 24000.00, 10000.00),
    ('c0000000-0000-4000-8000-00000000000a', CURRENT_DATE, 25000.00, 10000.00),
    ('c0000000-0000-4000-8000-00000000000b', CURRENT_DATE, 26000.00, 10000.00);

INSERT INTO public.portfolio_trust_audits
    (portfolio_id, verdict, live_days, total_trades, alpaca_match_pct, auditor_passed) VALUES
    ('c0000000-0000-4000-8000-000000000001', 'PROMOTED',        65, 20, 100,  TRUE),
    ('c0000000-0000-4000-8000-000000000002', 'NO EDGE',         70, 12, 96,   TRUE),
    ('c0000000-0000-4000-8000-000000000003', 'NO EDGE',         60, 10, 95,   TRUE),
    ('c0000000-0000-4000-8000-000000000004', 'NO EDGE',         60, 15, 100,  TRUE),
    ('c0000000-0000-4000-8000-000000000005', 'NO EDGE',         59, 20, 100,  TRUE),
    ('c0000000-0000-4000-8000-000000000006', 'NO EDGE',         65,  9, 100,  TRUE),
    ('c0000000-0000-4000-8000-000000000007', 'NO EDGE',         65, 20, 94.9, TRUE),
    ('c0000000-0000-4000-8000-000000000008', 'PROMOTED',        65, 20, 100,  FALSE),
    ('c0000000-0000-4000-8000-000000000009', 'COLLECTING DATA', 17, 30, 100,  TRUE),
    ('c0000000-0000-4000-8000-00000000000a', 'DECAYING',        70, 20, 100,  TRUE);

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

    -- 7D: A 0.96, B -1.01, C 0.00, K 0.78 against SPY -3.5714 (latest close 405).
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 7;
    IF r.anchor_date <> CURRENT_DATE - 7 OR r.as_of <> CURRENT_DATE - 1
       OR r.cohort_size <> 4
       OR r.best_excess_pct <> 4.53 OR r.avg_excess_pct <> 3.75
       OR r.med_excess_pct <> 3.96 OR r.spy_pct <> -3.57 THEN
        RAISE EXCEPTION '7D mismatch before D bar: %', row_to_json(r);
    END IF;

    -- 30D: K has no mark <= D-30, so only A/B/C count against SPY -19.00.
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
    -- A: 10200 -> 10500 = +2.9412; B: 9900 -> 9800 = -1.0101; C: 10000 -> 10100 = +1.0;
    -- K: 12900 -> 13000 = +0.7752. SPY: 400 -> 410 = +2.5.
    -- Excess: 0.4412, -3.5101, -1.5, -1.7248 -> best 0.44, avg -1.57, med -1.61.
    IF r.anchor_date <> CURRENT_DATE OR r.as_of <> CURRENT_DATE
       OR r.cohort_size <> 4
       OR r.best_excess_pct <> 0.44 OR r.avg_excess_pct <> -1.57
       OR r.med_excess_pct <> -1.61 OR r.spy_pct <> 2.50 THEN
        RAISE EXCEPTION '1D mismatch: %', row_to_json(r);
    END IF;

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 7;
    IF r.anchor_date <> CURRENT_DATE - 7 OR r.as_of <> CURRENT_DATE
       OR r.cohort_size <> 4
       OR r.best_excess_pct <> 3.34 OR r.avg_excess_pct <> 2.56
       OR r.med_excess_pct <> 2.77 OR r.spy_pct <> -2.38 THEN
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

-- 5. Each Arena gate field is load-bearing -----------------------------------
--    Excluded books D-J carry +100%..+160% 30D returns; the block above already
--    proves they never appear. Now mutate the cleared book A across each gate
--    and confirm it drops out (and returns at the boundary values).
DO $$
DECLARE
    r RECORD;
BEGIN
    UPDATE public.portfolio_trust_audits SET live_days = 59
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000001';
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 30;
    IF r.cohort_size <> 2 THEN
        RAISE EXCEPTION 'live_days 59 book stayed in cohort: %', row_to_json(r);
    END IF;
    UPDATE public.portfolio_trust_audits SET live_days = 60
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000001';

    UPDATE public.portfolio_trust_audits SET total_trades = 9
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000001';
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 30;
    IF r.cohort_size <> 2 THEN
        RAISE EXCEPTION 'total_trades 9 book stayed in cohort: %', row_to_json(r);
    END IF;
    UPDATE public.portfolio_trust_audits SET total_trades = 10
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000001';

    UPDATE public.portfolio_trust_audits SET alpaca_match_pct = 94.99
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000001';
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 30;
    IF r.cohort_size <> 2 THEN
        RAISE EXCEPTION 'alpaca_match_pct 94.99 book stayed in cohort: %', row_to_json(r);
    END IF;
    UPDATE public.portfolio_trust_audits SET alpaca_match_pct = 95
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000001';

    UPDATE public.portfolio_trust_audits SET auditor_passed = FALSE
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000001';
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 30;
    IF r.cohort_size <> 2 THEN
        RAISE EXCEPTION 'auditor_passed false book stayed in cohort: %', row_to_json(r);
    END IF;
    UPDATE public.portfolio_trust_audits SET auditor_passed = TRUE
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000001';

    UPDATE public.portfolio_trust_audits SET verdict = 'COLLECTING DATA'
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000001';
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 30;
    IF r.cohort_size <> 2 THEN
        RAISE EXCEPTION 'COLLECTING DATA verdict stayed in cohort: %', row_to_json(r);
    END IF;
    UPDATE public.portfolio_trust_audits SET verdict = 'DECAYING'
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000001';
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 30;
    IF r.cohort_size <> 2 THEN
        RAISE EXCEPTION 'DECAYING verdict stayed in cohort: %', row_to_json(r);
    END IF;
    UPDATE public.portfolio_trust_audits SET verdict = 'PROMOTED'
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000001';

    -- Restored: the gate admits A/B/C and still holds K only for 7D/1D (no 30D anchor).
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 30;
    IF r.cohort_size <> 3 OR r.best_excess_pct <> 23.00 THEN
        RAISE EXCEPTION 'restored cohort mismatch: %', row_to_json(r);
    END IF;
    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 7;
    IF r.cohort_size <> 4 THEN
        RAISE EXCEPTION '7D should carry the young cleared book: %', row_to_json(r);
    END IF;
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
       OR r.cohort_size <> 4
       OR r.best_excess_pct <> 0.44 OR r.avg_excess_pct <> -1.57
       OR r.med_excess_pct <> -1.61 OR r.spy_pct <> 2.50 THEN
        RAISE EXCEPTION 'newer row without open_equity moved 1D: %', row_to_json(r);
    END IF;

    -- Give the newer row an open_equity but still no SPY bar: still ignored.
    UPDATE public.portfolio_performance
    SET open_equity = 10500.00
    WHERE portfolio_id = 'c0000000-0000-4000-8000-000000000001'
      AND date = CURRENT_DATE + 1;

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 1;
    IF r.anchor_date <> CURRENT_DATE OR r.cohort_size <> 4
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

    SELECT * INTO r FROM public.get_homepage_header_stats() s WHERE s.window_days = 1;
    IF r.anchor_date IS NOT NULL OR r.as_of IS NOT NULL OR r.spy_pct IS NOT NULL THEN
        RAISE EXCEPTION 'empty cohort 1D row must be entirely NULL: %', row_to_json(r);
    END IF;
END $$;
