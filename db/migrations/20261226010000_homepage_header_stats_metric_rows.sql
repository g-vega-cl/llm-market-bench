-- ============================================================================
-- Migration: 20261226010000_homepage_header_stats_metric_rows.sql
--
-- Extends the `/` homepage header read model for the metric-rows table
-- (`Excess vs SPY` with Best / Avg / Median rows across 1D, 7D, 30D, 90D, All).
-- The cohort stays ALL active ranked portfolios in
-- `get_llm_leaderboard_metrics(30)`.
--
-- Windows:
--   7D / 30D / 90D — the leaderboard's own per-book `return_pct` minus SPY's
--                    close-to-close return over the same window, for active
--                    books that carry a real `portfolio_performance` mark at
--                    or before the window anchor (never the `10000.00`
--                    starting-equity fallback).
--   All (0)        — per-book since-inception excess: latest equity vs the
--                    book's first positive `portfolio_performance` mark,
--                    minus SPY's close-to-close return from the last SPY
--                    close on/before that first mark to the latest SPY close.
--                    There is no single anchor for this row (`anchor_date`
--                    and `spy_pct` are NULL).
--   1D             — the latest session that carries both an active-book
--                    `open_equity` mark and a same-date SPY daily bar: per-book
--                    close vs `open_equity`, minus SPY's open->close for that
--                    session.
--
-- Always returns five rows (1, 7, 30, 90, 0) in that order; empty cohorts
-- carry NULL aggregates and cohort_size 0 so the page can render an em dash.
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
),
windows(window_days, sort_order) AS (
    VALUES (1, 1), (7, 2), (30, 3), (90, 4), (0, 5)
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
    UNION ALL
    SELECT
        90 AS window_days,
        m.return_pct - ts.spy_raw_pct AS excess_pct
    FROM public.get_llm_leaderboard_metrics(90) m
    JOIN cohort c ON c.portfolio_id = m.portfolio_id
    CROSS JOIN trailing_spy ts
    WHERE ts.window_days = 90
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
first_marks AS (
    SELECT DISTINCT ON (pp.portfolio_id)
        pp.portfolio_id,
        pp.date AS first_date,
        pp.total_equity AS first_equity
    FROM public.portfolio_performance pp
    JOIN cohort c ON c.portfolio_id = pp.portfolio_id
    WHERE pp.total_equity IS NOT NULL
      AND pp.total_equity > 0
    ORDER BY pp.portfolio_id, pp.date ASC
),
all_time_books AS (
    SELECT
        ((m.total_equity / fm.first_equity) - 1.0) * 100.0
            - ((ls.close - sp.close) / sp.close) * 100.0 AS excess_pct
    FROM metrics_30 m
    JOIN cohort c ON c.portfolio_id = m.portfolio_id
    JOIN first_marks fm ON fm.portfolio_id = m.portfolio_id
    CROSS JOIN latest_spy ls
    JOIN LATERAL (
        SELECT ph.close
        FROM public.price_history ph
        WHERE ph.ticker = 'SPY'
          AND ph.close IS NOT NULL
          AND ph.close > 0
          AND ph.fetched_at::date <= fm.first_date
        ORDER BY ph.fetched_at DESC
        LIMIT 1
    ) sp ON TRUE
    WHERE m.total_equity IS NOT NULL
      AND m.total_equity > 0
      AND ls.close IS NOT NULL
      AND ls.close > 0
),
all_time_agg AS (
    SELECT
        COUNT(*)::INT AS cohort_size,
        ROUND(MAX(ab.excess_pct), 2) AS best_excess_pct,
        ROUND(AVG(ab.excess_pct), 2) AS avg_excess_pct,
        ROUND(
            (PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY ab.excess_pct))::NUMERIC,
            2
        ) AS med_excess_pct
    FROM all_time_books ab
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
    UNION ALL
    SELECT
        NULL::DATE AS anchor_date,
        ls.as_of,
        ata.cohort_size,
        ata.best_excess_pct,
        ata.avg_excess_pct,
        ata.med_excess_pct,
        NULL::NUMERIC AS spy_pct
    FROM latest_spy ls
    LEFT JOIN all_time_agg ata ON TRUE
    WHERE w.window_days = 0
) ag ON TRUE
ORDER BY w.sort_order;
$$;

COMMENT ON FUNCTION public.get_homepage_header_stats() IS
    'Homepage metric-rows table: Best/Avg/Med excess-vs-SPY for all active ranked portfolios in get_llm_leaderboard_metrics(30) over 1D/7D/30D/90D/All plus SPY. 7D/30D/90D use per-book return_pct minus SPY close-to-close and exclude books with no portfolio_performance mark at/before the window anchor (never the 10000.00 starting-equity fallback); 1D = latest session with both an active-book open_equity mark and a SPY daily bar (book close vs open_equity, SPY open->close); All = per-book since-inception (first positive portfolio_performance mark vs current equity) minus SPY close-to-close from the last close on/before that first mark (no single anchor, NULL spy_pct). Always five rows ordered 1,7,30,90,0; NULL aggregates and cohort_size 0 when unknown.';

GRANT EXECUTE ON FUNCTION public.get_homepage_header_stats() TO anon, authenticated, service_role;

NOTIFY pgrst, 'reload schema';
