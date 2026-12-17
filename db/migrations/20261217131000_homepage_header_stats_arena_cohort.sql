-- ============================================================================
-- Migration: 20261217131000_homepage_header_stats_arena_cohort.sql
--
-- Revises the `/` homepage header read model so its cohort is the same
-- Arena-eligible ranked cohort the 180D "Top 5 Trustworthy vs SPY" chart
-- plots (`isArenaEligible` in
-- `apps/web/src/features/leaderboard/lib/arena-timeline.ts`):
--
--   * the book is in `get_llm_leaderboard_metrics(30)` (ranked leaderboard),
--   * audit `live_days >= 60`, `total_trades >= 10`, `alpaca_match_pct >= 95`,
--   * `auditor_passed IS NOT FALSE`,
--   * verdict is neither COLLECTING DATA nor DECAYING (PROMOTED and NO EDGE
--     both qualify).
--
-- With no book past the Arena bar every window is empty (cohort_size 0,
-- NULL aggregates) — the header never falls back to a lighter trust gate.
--
-- Windows:
--   7D / 30D — the leaderboard's own per-book `return_pct` minus SPY's
--              close-to-close return over the same window, for cohort books
--              that carry a real `portfolio_performance` mark at or before
--              the window anchor. Books whose leaderboard return would come
--              from the `10000.00` starting-equity fallback are excluded
--              from that window.
--   1D      — the latest session that carries both a cohort `open_equity` mark
--              and a same-date SPY daily bar: per-book close vs `open_equity`,
--              minus SPY's open→close for that session. A newer session missing
--              either mark is skipped (never blanks an older valid session);
--              when no such session exists the whole 1D row is NULL, never a
--              previous-close substitute.
--
-- Always returns three rows (1, 7, 30); empty cohorts carry NULL aggregates
-- and cohort_size 0 so the page can render an em dash.
-- ============================================================================

CREATE OR REPLACE FUNCTION public.get_homepage_header_stats()
RETURNS TABLE (
    window_days INT,
    anchor_date DATE,
    as_of DATE,
    cohort_size INT,
    best_excess_pct NUMERIC,
    avg_excess_pct NUMERIC,
    med_excess_pct NUMERIC,
    spy_pct NUMERIC
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
WITH metrics_30 AS (
    SELECT * FROM public.get_llm_leaderboard_metrics(30)
),
cohort AS (
    SELECT m.portfolio_id
    FROM metrics_30 m
    JOIN public.portfolio_trust_audits a
      ON a.portfolio_id = m.portfolio_id
    WHERE a.live_days >= 60
      AND a.total_trades >= 10
      AND a.alpaca_match_pct >= 95
      AND a.auditor_passed IS NOT FALSE
      AND a.verdict NOT IN ('COLLECTING DATA', 'DECAYING')
),
windows(window_days) AS (
    VALUES (1), (7), (30)
),
trailing_windows AS (
    SELECT
        w.window_days,
        (NOW() - (w.window_days || ' days')::INTERVAL)::DATE AS anchor_date
    FROM windows w
    WHERE w.window_days > 1
),
latest_spy AS (
    SELECT ph.fetched_at::date AS as_of, ph.close
    FROM public.price_history ph
    WHERE ph.ticker = 'SPY'
      AND ph.close IS NOT NULL
      AND ph.fetched_at < (CURRENT_DATE + 1)
    ORDER BY ph.fetched_at DESC
    LIMIT 1
),
trailing_spy AS (
    SELECT
        t.window_days,
        t.anchor_date,
        ls.as_of,
        CASE
            WHEN base.close > 0 AND ls.close IS NOT NULL
                THEN ((ls.close - base.close) / base.close) * 100.0
        END AS spy_raw_pct
    FROM trailing_windows t
    LEFT JOIN latest_spy ls ON TRUE
    LEFT JOIN LATERAL (
        SELECT ph.close
        FROM public.price_history ph
        WHERE ph.ticker = 'SPY'
          AND ph.close IS NOT NULL
          AND ph.fetched_at::date <= t.anchor_date
        ORDER BY ph.fetched_at DESC
        LIMIT 1
    ) base ON TRUE
),
trailing_books AS (
    SELECT
        30 AS window_days,
        m.return_pct - ts.spy_raw_pct AS excess_pct
    FROM metrics_30 m
    JOIN cohort c ON c.portfolio_id = m.portfolio_id
    CROSS JOIN trailing_spy ts
    WHERE ts.window_days = 30
      AND ts.spy_raw_pct IS NOT NULL
      AND m.return_pct IS NOT NULL
      AND EXISTS (
          SELECT 1
          FROM public.portfolio_performance pp
          WHERE pp.portfolio_id = m.portfolio_id
            AND pp.date <= ts.anchor_date
      )
    UNION ALL
    SELECT
        7 AS window_days,
        m.return_pct - ts.spy_raw_pct AS excess_pct
    FROM public.get_llm_leaderboard_metrics(7) m
    JOIN cohort c ON c.portfolio_id = m.portfolio_id
    CROSS JOIN trailing_spy ts
    WHERE ts.window_days = 7
      AND ts.spy_raw_pct IS NOT NULL
      AND m.return_pct IS NOT NULL
      AND EXISTS (
          SELECT 1
          FROM public.portfolio_performance pp
          WHERE pp.portfolio_id = m.portfolio_id
            AND pp.date <= ts.anchor_date
      )
),
trailing_agg AS (
    SELECT
        tb.window_days,
        COUNT(*)::INT AS cohort_size,
        ROUND(MAX(tb.excess_pct), 2) AS best_excess_pct,
        ROUND(AVG(tb.excess_pct), 2) AS avg_excess_pct,
        ROUND(
            (PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY tb.excess_pct))::NUMERIC,
            2
        ) AS med_excess_pct
    FROM trailing_books tb
    GROUP BY tb.window_days
),
latest_session AS (
    SELECT MAX(s.session_date) AS session_date
    FROM (
        SELECT pp.date AS session_date
        FROM public.portfolio_performance pp
        JOIN cohort c ON c.portfolio_id = pp.portfolio_id
        WHERE pp.open_equity IS NOT NULL
          AND pp.open_equity > 0
          AND pp.total_equity IS NOT NULL
          AND EXISTS (
              SELECT 1
              FROM public.price_history ph
              WHERE ph.ticker = 'SPY'
                AND ph.fetched_at::date = pp.date
                AND ph.open IS NOT NULL
                AND ph.close IS NOT NULL
                AND ph.open > 0
          )
    ) s
),
one_day_spy AS (
    SELECT
        ls.session_date AS session_date,
        ((bar.close - bar.open) / bar.open) * 100.0 AS spy_raw_pct
    FROM latest_session ls
    JOIN LATERAL (
        SELECT ph.open, ph.close
        FROM public.price_history ph
        WHERE ph.ticker = 'SPY'
          AND ph.fetched_at::date = ls.session_date
          AND ph.open IS NOT NULL
          AND ph.close IS NOT NULL
          AND ph.open > 0
        ORDER BY ph.fetched_at DESC
        LIMIT 1
    ) bar ON TRUE
    WHERE ls.session_date IS NOT NULL
),
one_day_books AS (
    SELECT
        ((pp.total_equity - pp.open_equity) / pp.open_equity) * 100.0
            - ods.spy_raw_pct AS excess_pct
    FROM one_day_spy ods
    JOIN public.portfolio_performance pp ON pp.date = ods.session_date
    JOIN cohort c ON c.portfolio_id = pp.portfolio_id
    WHERE pp.open_equity IS NOT NULL
      AND pp.open_equity > 0
      AND pp.total_equity IS NOT NULL
),
one_day_agg AS (
    SELECT
        COUNT(*)::INT AS cohort_size,
        ROUND(MAX(ob.excess_pct), 2) AS best_excess_pct,
        ROUND(AVG(ob.excess_pct), 2) AS avg_excess_pct,
        ROUND(
            (PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY ob.excess_pct))::NUMERIC,
            2
        ) AS med_excess_pct
    FROM one_day_books ob
)
SELECT
    w.window_days,
    ag.anchor_date,
    ag.as_of,
    COALESCE(ag.cohort_size, 0)::INT,
    ag.best_excess_pct,
    ag.avg_excess_pct,
    ag.med_excess_pct,
    ag.spy_pct
FROM windows w
LEFT JOIN LATERAL (
    SELECT
        ods.session_date AS anchor_date,
        ods.session_date AS as_of,
        oda.cohort_size,
        oda.best_excess_pct,
        oda.avg_excess_pct,
        oda.med_excess_pct,
        ROUND(ods.spy_raw_pct::NUMERIC, 2) AS spy_pct
    FROM one_day_spy ods
    LEFT JOIN one_day_agg oda ON TRUE
    WHERE w.window_days = 1
    UNION ALL
    SELECT
        t.anchor_date,
        ts.as_of,
        ta.cohort_size,
        ta.best_excess_pct,
        ta.avg_excess_pct,
        ta.med_excess_pct,
        ROUND(ts.spy_raw_pct::NUMERIC, 2) AS spy_pct
    FROM trailing_windows t
    JOIN trailing_spy ts ON ts.window_days = t.window_days
    LEFT JOIN trailing_agg ta ON ta.window_days = t.window_days
    WHERE t.window_days = w.window_days
) ag ON TRUE
ORDER BY w.window_days;
$$;

COMMENT ON FUNCTION public.get_homepage_header_stats() IS
    'Homepage micro-bar: Best/Avg/Med excess-vs-SPY for the Arena-eligible ranked cohort (same gate as the 180D Trustworthy chart: 60+ live days, 10+ trades, 95%+ Alpaca match, auditor passed, not COLLECTING/DECAYING) over 1D/7D/30D plus SPY. 7D/30D exclude books with no portfolio_performance mark at/before the window anchor (never the 10000.00 starting-equity fallback); 1D = latest session with both a cohort open_equity mark and a SPY daily bar (book close vs open_equity, SPY open->close). Always three rows; NULL aggregates when unknown.';

GRANT EXECUTE ON FUNCTION public.get_homepage_header_stats() TO anon, authenticated, service_role;

NOTIFY pgrst, 'reload schema';
