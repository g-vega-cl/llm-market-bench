-- Contract tests for the unified leaderboard page RPC.
--
-- Focus: the visible Rank column must be the position under the *active* sort,
-- the podium stays pinned to the composite (Top Score) top 3, and switching the
-- time window must return that window's own numbers with a fresh 1..N ranking.

\set ON_ERROR_STOP on
SET client_min_messages = notice;

-- 1. Fixtures ---------------------------------------------------------------
INSERT INTO public.portfolios (id, owner_id, total_equity) VALUES
    ('a0000000-0000-4000-8000-000000000001', 'gpt-6-luna', 11500.00),
    ('a0000000-0000-4000-8000-000000000002', 'claude-haiku-5-5', 10500.00),
    ('a0000000-0000-4000-8000-000000000003', 'gemini-3.5-flash-lite', 9800.00),
    ('a0000000-0000-4000-8000-000000000004', 'deepseek-flash', 10200.00),
    ('a0000000-0000-4000-8000-000000000005', 'MiniMax-M3.1-Flash', 10050.00),
    ('a0000000-0000-4000-8000-000000000006', 'sys-daily-spy-test', 12000.00),
    ('a0000000-0000-4000-8000-000000000007', 'sys-idle-test', 10000.00);

-- Three marks per portfolio: a window start, a 7d start, and today. Different
-- windows therefore produce different returns, which is what the switch test
-- asserts on.
INSERT INTO public.portfolio_performance (portfolio_id, date, total_equity)
VALUES
    ('a0000000-0000-4000-8000-000000000001', CURRENT_DATE - 40, 10000.00),
    ('a0000000-0000-4000-8000-000000000001', CURRENT_DATE - 10, 10800.00),
    ('a0000000-0000-4000-8000-000000000001', CURRENT_DATE, 11500.00),
    ('a0000000-0000-4000-8000-000000000002', CURRENT_DATE - 40, 10000.00),
    ('a0000000-0000-4000-8000-000000000002', CURRENT_DATE - 10, 10300.00),
    ('a0000000-0000-4000-8000-000000000002', CURRENT_DATE, 10500.00),
    ('a0000000-0000-4000-8000-000000000003', CURRENT_DATE - 40, 10000.00),
    ('a0000000-0000-4000-8000-000000000003', CURRENT_DATE - 10, 9900.00),
    ('a0000000-0000-4000-8000-000000000003', CURRENT_DATE, 9800.00),
    ('a0000000-0000-4000-8000-000000000004', CURRENT_DATE - 40, 10000.00),
    ('a0000000-0000-4000-8000-000000000004', CURRENT_DATE - 10, 10100.00),
    ('a0000000-0000-4000-8000-000000000004', CURRENT_DATE, 10200.00),
    ('a0000000-0000-4000-8000-000000000005', CURRENT_DATE - 40, 10000.00),
    ('a0000000-0000-4000-8000-000000000005', CURRENT_DATE - 10, 10020.00),
    ('a0000000-0000-4000-8000-000000000005', CURRENT_DATE, 10050.00),
    ('a0000000-0000-4000-8000-000000000006', CURRENT_DATE - 40, 10000.00),
    ('a0000000-0000-4000-8000-000000000006', CURRENT_DATE - 10, 11000.00),
    ('a0000000-0000-4000-8000-000000000006', CURRENT_DATE, 12000.00);

-- Closed exits chosen so the composite (Top Score) order deliberately disagrees
-- with the return order: the -2% portfolio wins every closed exit, the +5%
-- portfolio wins none. The rest keep a NULL win rate so NULLS LAST is
-- observable too.
INSERT INTO public.trades (portfolio_id, ticker, signal, price, realized_pnl, executed_at) VALUES
    ('a0000000-0000-4000-8000-000000000001', 'SPY', 'SELL', 100, 100.00, NOW() - INTERVAL '3 days'),
    ('a0000000-0000-4000-8000-000000000001', 'QQQ', 'SELL', 100, -50.00, NOW() - INTERVAL '2 days'),
    ('a0000000-0000-4000-8000-000000000002', 'SPY', 'SELL', 100, -100.00, NOW() - INTERVAL '2 days'),
    ('a0000000-0000-4000-8000-000000000003', 'TLT', 'SELL', 100, 10.00, NOW() - INTERVAL '3 days'),
    ('a0000000-0000-4000-8000-000000000003', 'GLD', 'SELL', 100, 10.00, NOW() - INTERVAL '2 days');

INSERT INTO public.decisions (model_name, confidence, status, created_at) VALUES
    ('gpt-6-luna', 70.00, 'OK', NOW() - INTERVAL '5 days'),
    ('claude-haiku-5-5', 60.00, 'OK', NOW() - INTERVAL '4 days');

-- Public, non-archived, single-stage user bots with pre-materialized stats.
INSERT INTO public.strategy_recipes (id, user_id, name, graph_json, paper_cash) VALUES
    ('b0000000-0000-4000-8000-000000000001', 'd0000000-0000-4000-8000-000000000001', 'Alpha Bot', '{"stages": [{}]}'::JSONB, 10000.00),
    ('b0000000-0000-4000-8000-000000000002', 'd0000000-0000-4000-8000-000000000002', 'Beta Bot', '{"stages": [{}]}'::JSONB, 10000.00),
    -- Idle bot: published and public, but never traded in any window.
    ('b0000000-0000-4000-8000-000000000003', 'd0000000-0000-4000-8000-000000000003', 'Idle Bot', '{"stages": [{}]}'::JSONB, 10000.00);

INSERT INTO public.user_bot_leaderboard_stats
    (recipe_id, time_window_days, total_equity, return_pct, realized_pnl, win_rate, total_trades, consistency_score, trading_activity_rate, up_days, active_days, has_activity)
VALUES
    ('b0000000-0000-4000-8000-000000000001', 7, 10100.00, 1.00, 100.00, 60.00, 5, 62.50, 80.00, 5, 8, TRUE),
    ('b0000000-0000-4000-8000-000000000001', 30, 10300.00, 3.00, 300.00, 55.00, 12, 60.00, 70.00, 6, 10, TRUE),
    ('b0000000-0000-4000-8000-000000000001', 90, 10400.00, 4.00, 400.00, 52.00, 20, 58.00, 60.00, 7, 12, TRUE),
    ('b0000000-0000-4000-8000-000000000001', 0, 10500.00, 5.00, 500.00, 50.00, 30, 55.00, 50.00, 8, 14, TRUE),
    ('b0000000-0000-4000-8000-000000000002', 7, 10050.00, 0.50, 50.00, NULL, 3, 52.00, 40.00, 3, 6, TRUE),
    ('b0000000-0000-4000-8000-000000000002', 30, 10200.00, 2.00, 200.00, NULL, 8, 54.00, 45.00, 4, 8, TRUE),
    ('b0000000-0000-4000-8000-000000000002', 90, 10250.00, 2.50, 250.00, NULL, 15, 53.00, 42.00, 5, 9, TRUE),
    ('b0000000-0000-4000-8000-000000000002', 0, 10300.00, 3.00, 300.00, NULL, 25, 51.00, 38.00, 6, 11, TRUE),
    ('b0000000-0000-4000-8000-000000000003', 7, 10000.00, 0.00, 0.00, NULL, 0, 50.00, 0.00, 0, 0, FALSE),
    ('b0000000-0000-4000-8000-000000000003', 30, 10000.00, 0.00, 0.00, NULL, 0, 50.00, 0.00, 0, 0, FALSE),
    ('b0000000-0000-4000-8000-000000000003', 90, 10000.00, 0.00, 0.00, NULL, 0, 50.00, 0.00, 0, 0, FALSE),
    ('b0000000-0000-4000-8000-000000000003', 0, 10000.00, 0.00, 0.00, NULL, 0, 50.00, 0.00, 0, 0, FALSE);

-- 2. Rank is the position under the active sort ------------------------------
DO $$
DECLARE
    r RECORD;
    prev_rank INT := 0;
    prev_ret NUMERIC := 1000000;
    n INT := 0;
BEGIN
    FOR r IN
        SELECT lb.rank, lb.return_pct
        FROM public.get_leaderboard_page(30, 'all', 'return_pct', 'desc', 50, 0) lb
        WHERE lb.is_page_row AND lb.is_active
        ORDER BY lb.rank
    LOOP
        IF r.rank <> prev_rank + 1 THEN
            RAISE EXCEPTION 'return sort: rank % follows % (expected sequential from 1)', r.rank, prev_rank;
        END IF;
        IF r.return_pct > prev_ret THEN
            RAISE EXCEPTION 'return sort: rank % has return %%% after %%%', r.rank, r.return_pct, prev_ret;
        END IF;
        prev_rank := r.rank;
        prev_ret := r.return_pct;
        n := n + 1;
    END LOOP;
    IF n < 6 THEN
        RAISE EXCEPTION 'return sort: expected at least 6 rows, got %', n;
    END IF;
END $$;

-- 3. Same contract for the ascending direction and for win rate ------------
DO $$
DECLARE
    r RECORD;
    prev_rank INT := 0;
    prev_win NUMERIC := 1000000;
    seen_null BOOLEAN := FALSE;
    n INT := 0;
BEGIN
    FOR r IN
        SELECT lb.rank, lb.win_rate
        FROM public.get_leaderboard_page(30, 'all', 'win_rate', 'desc', 50, 0) lb
        WHERE lb.is_page_row AND lb.is_active
        ORDER BY lb.rank
    LOOP
        IF r.rank <> prev_rank + 1 THEN
            RAISE EXCEPTION 'win_rate sort: rank % follows % (expected sequential from 1)', r.rank, prev_rank;
        END IF;
        IF r.win_rate IS NULL THEN
            seen_null := TRUE;
        ELSIF seen_null THEN
            RAISE EXCEPTION 'win_rate sort: NULL row at rank % precedes a non-NULL row', prev_rank;
        ELSIF r.win_rate > prev_win THEN
            RAISE EXCEPTION 'win_rate sort: rank % has win rate % after %', r.rank, r.win_rate, prev_win;
        END IF;
        prev_rank := r.rank;
        prev_win := r.win_rate;
        n := n + 1;
    END LOOP;
    IF n < 6 THEN
        RAISE EXCEPTION 'win_rate sort: expected at least 6 rows, got %', n;
    END IF;
END $$;

-- 4. Podium stays pinned to the composite Top Score under every sort --------
DO $$
DECLARE
    v_score TEXT;
    v_return TEXT;
    v_win TEXT;
    v_up TEXT;
BEGIN
    SELECT string_agg(lb.model_name, ',' ORDER BY lb.score_rank)
        INTO v_score FROM public.get_leaderboard_page(30, 'all', 'composite_score', 'desc', 50, 0) lb
        WHERE lb.is_podium;
    SELECT string_agg(lb.model_name, ',' ORDER BY lb.score_rank)
        INTO v_return FROM public.get_leaderboard_page(30, 'all', 'return_pct', 'desc', 50, 0) lb
        WHERE lb.is_podium;
    SELECT string_agg(lb.model_name, ',' ORDER BY lb.score_rank)
        INTO v_win FROM public.get_leaderboard_page(30, 'all', 'win_rate', 'asc', 50, 0) lb
        WHERE lb.is_podium;
    SELECT string_agg(lb.model_name, ',' ORDER BY lb.score_rank)
        INTO v_up FROM public.get_leaderboard_page(30, 'all', 'consistency_score', 'desc', 50, 0) lb
        WHERE lb.is_podium;

    IF v_score IS NULL OR v_score = '' THEN
        RAISE EXCEPTION 'podium is empty for the composite sort';
    END IF;
    IF v_score IS DISTINCT FROM v_return OR v_score IS DISTINCT FROM v_win OR v_score IS DISTINCT FROM v_up THEN
        RAISE EXCEPTION 'podium moved with the sort: score=% return=% win=% up=%', v_score, v_return, v_win, v_up;
    END IF;
END $$;

-- 5. Switching the window returns that window's numbers, re-ranked from 1 ----
DO $$
DECLARE
    r RECORD;
    prev_rank INT := 0;
    mismatches INT := 0;
    n30 INT := 0;
    n7 INT := 0;
    n90 INT := 0;
    nall INT := 0;
BEGIN
    SELECT count(*) INTO n30 FROM public.get_leaderboard_page(30, 'all', 'composite_score', 'desc', 50, 0) lb WHERE lb.is_page_row;
    SELECT count(*) INTO n7  FROM public.get_leaderboard_page(7,  'all', 'composite_score', 'desc', 50, 0) lb WHERE lb.is_page_row;
    SELECT count(*) INTO n90 FROM public.get_leaderboard_page(90, 'all', 'composite_score', 'desc', 50, 0) lb WHERE lb.is_page_row;
    SELECT count(*) INTO nall FROM public.get_leaderboard_page(NULL, 'all', 'composite_score', 'desc', 50, 0) lb WHERE lb.is_page_row;

    IF n30 = 0 OR n7 = 0 OR n90 = 0 OR nall = 0 THEN
        RAISE EXCEPTION 'window switch returned an empty page (30=% 7=% 90=% all=%)', n30, n7, n90, nall;
    END IF;

    SELECT count(*) INTO mismatches
    FROM public.get_leaderboard_page(30, 'all', 'composite_score', 'desc', 50, 0) a
    JOIN public.get_leaderboard_page(7, 'all', 'composite_score', 'desc', 50, 0) b
        ON b.model_name = a.model_name
    WHERE a.return_pct IS DISTINCT FROM b.return_pct;

    IF mismatches = 0 THEN
        RAISE EXCEPTION 'window switch did not change return_pct for any competitor';
    END IF;

    FOR r IN
        SELECT lb.rank
        FROM public.get_leaderboard_page(90, 'all', 'return_pct', 'asc', 50, 0) lb
        WHERE lb.is_page_row AND lb.is_active
        ORDER BY lb.rank
    LOOP
        IF r.rank <> prev_rank + 1 THEN
            RAISE EXCEPTION '90d asc: rank % follows % (expected sequential from 1)', r.rank, prev_rank;
        END IF;
        prev_rank := r.rank;
    END LOOP;
END $$;

-- 6. score_rank exposes the composite position next to the sort position ----
DO $$
DECLARE
    r RECORD;
    n INT := 0;
BEGIN
    FOR r IN
        SELECT lb.rank, lb.score_rank
        FROM public.get_leaderboard_page(30, 'all', 'return_pct', 'desc', 50, 0) lb
        WHERE lb.is_page_row AND lb.is_active
        ORDER BY lb.rank
    LOOP
        IF r.score_rank IS NULL THEN
            RAISE EXCEPTION 'score_rank is NULL at sort rank %', r.rank;
        END IF;
        n := n + 1;
    END LOOP;
    IF n = 0 THEN
        RAISE EXCEPTION 'score_rank: no rows returned';
    END IF;
END $$;

\echo 'leaderboard RPC contracts passed'
-- 7. Idle rows never take a rank, and never outrank an active row ------------
-- The unified page ranks by a measured number, so a bot with no fills in the
-- window (0.00% return) must not sit above a bot that actually lost money.
DO $$
DECLARE
    r RECORD;
    prev_rank INT := 0;
    seen_idle BOOLEAN := FALSE;
    idle_rows INT := 0;
    active_rows INT := 0;
BEGIN
    FOR r IN
        SELECT lb.rank, lb.is_active, lb.return_pct
        FROM public.get_leaderboard_page(30, 'all', 'return_pct', 'desc', 50, 0) lb
        ORDER BY lb.rank ASC NULLS LAST
    LOOP
        IF r.is_active IS NULL THEN
            RAISE EXCEPTION 'is_active must never be NULL (rank %)', r.rank;
        END IF;

        IF r.is_active THEN
            IF seen_idle THEN
                RAISE EXCEPTION 'active row ranked % appears after an idle row', r.rank;
            END IF;
            IF r.rank IS NULL THEN
                RAISE EXCEPTION 'active row is missing a rank';
            END IF;
            IF r.rank <> prev_rank + 1 THEN
                RAISE EXCEPTION 'rank % follows % among active rows (expected sequential from 1)', r.rank, prev_rank;
            END IF;
            prev_rank := r.rank;
            active_rows := active_rows + 1;
        ELSE
            seen_idle := TRUE;
            idle_rows := idle_rows + 1;
            IF r.rank IS NOT NULL THEN
                RAISE EXCEPTION 'idle row received rank % (must be NULL)', r.rank;
            END IF;
        END IF;
    END LOOP;

    IF active_rows = 0 THEN
        RAISE EXCEPTION 'no active rows returned';
    END IF;
    IF idle_rows = 0 THEN
        RAISE EXCEPTION 'fixture idle portfolio is missing from the page (is_active predicate not wired)';
    END IF;
END $$;

-- 8. user_bot rows are excluded from both metrics and page RPCs --------------
DO $$
DECLARE
    ub_metrics INT := 0;
    ub_page INT := 0;
    ub_count BIGINT := 0;
BEGIN
    SELECT count(*) INTO ub_metrics
    FROM public.get_llm_leaderboard_metrics(30) m
    WHERE m.entity_type = 'user_bot';

    SELECT count(*), COALESCE(MAX(lb.user_bot_count), 0)
    INTO ub_page, ub_count
    FROM public.get_leaderboard_page(30, 'all', 'return_pct', 'desc', 50, 0) lb
    WHERE lb.entity_type = 'user_bot';

    IF ub_metrics > 0 OR ub_page > 0 OR ub_count > 0 THEN
        RAISE EXCEPTION 'user_bot rows leaked into leaderboard RPCs (metrics=% page=% count=%)',
            ub_metrics, ub_page, ub_count;
    END IF;
END $$;

-- 9. p_sort_by = 'trust' ranks PROMOTED > COLLECTING DATA > NO EDGE > DECAYING > unaudited ----
INSERT INTO public.portfolio_trust_audits (
    portfolio_id, as_of_date, verdict, live_days, total_trades,
    excess_return_pct, p_seq, alpaca_match_pct
) VALUES
    -- Lower return (+2%) than #1 return portfolio (+20%), yet PROMOTED must rank 1st on trust.
    ('a0000000-0000-4000-8000-000000000004', CURRENT_DATE, 'PROMOTED', 120, 40, 6.5, 0.012, 100.0),
    -- Two COLLECTING DATA portfolios: lower p_seq beats higher return.
    ('a0000000-0000-4000-8000-000000000005', CURRENT_DATE, 'COLLECTING DATA', 30, 12, 3.0, 0.090, 99.0),
    ('a0000000-0000-4000-8000-000000000002', CURRENT_DATE, 'COLLECTING DATA', 45, 18, 4.0, 0.250, 100.0),
    -- Top return portfolio (+20% sys-daily-spy-test) has NO EDGE, must rank behind COLLECTING DATA.
    ('a0000000-0000-4000-8000-000000000006', CURRENT_DATE, 'NO EDGE', 90, 30, -2.0, 0.800, 100.0),
    -- DECAYING sits below NO EDGE.
    ('a0000000-0000-4000-8000-000000000001', CURRENT_DATE, 'DECAYING', 100, 25, 1.0, 0.400, 98.0);
    -- a0000000-0000-4000-8000-000000000003 has no audit row -> last among active rows.

DO $$
DECLARE
    v_order TEXT;
    v_idle_last BOOLEAN;
BEGIN
    SELECT string_agg(lb.model_name, ',' ORDER BY lb.rank ASC)
    INTO v_order
    FROM public.get_leaderboard_page(30, 'all', 'trust', 'desc', 50, 0) lb
    WHERE lb.is_page_row AND lb.is_active;

    IF v_order IS DISTINCT FROM 'deepseek-flash,MiniMax-M3.1-Flash,claude-haiku-5-5,sys-daily-spy-test,gpt-6-luna,gemini-3.5-flash-lite' THEN
        RAISE EXCEPTION 'trust sort order mismatch: got %', v_order;
    END IF;

    SELECT string_agg(lb.model_name, ',' ORDER BY lb.rank ASC)
    INTO v_order
    FROM public.get_leaderboard_page(30) lb
    WHERE lb.is_page_row AND lb.is_active;

    IF v_order IS DISTINCT FROM 'deepseek-flash,MiniMax-M3.1-Flash,claude-haiku-5-5,sys-daily-spy-test,gpt-6-luna,gemini-3.5-flash-lite' THEN
        RAISE EXCEPTION 'default sort order mismatch (expected trust): got %', v_order;
    END IF;

    SELECT string_agg(lb.model_name, ',' ORDER BY lb.rank ASC)
    INTO v_order
    FROM public.get_leaderboard_page(30, 'all', 'unknown_col', 'desc', 50, 0) lb
    WHERE lb.is_page_row AND lb.is_active;

    IF v_order IS DISTINCT FROM 'deepseek-flash,MiniMax-M3.1-Flash,claude-haiku-5-5,sys-daily-spy-test,gpt-6-luna,gemini-3.5-flash-lite' THEN
        RAISE EXCEPTION 'invalid sort fallback mismatch (expected trust): got %', v_order;
    END IF;

    SELECT EXISTS (
        SELECT 1
        FROM public.get_leaderboard_page(30, 'all', 'trust', 'desc', 50, 0) lb
        WHERE lb.model_name = 'sys-idle-test' AND lb.rank IS NULL AND NOT lb.is_active
    ) INTO v_idle_last;

    IF NOT v_idle_last THEN
        RAISE EXCEPTION 'idle row lost is_active=false or NULL rank under trust sort';
    END IF;
END $$;
