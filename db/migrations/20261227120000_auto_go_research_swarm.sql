-- ============================================================================
-- Migration: 20261227120000_auto_go_research_swarm.sql
--
-- Phase 1 foundation for the Auto-Go Research Swarm:
--   1. Explicit `portfolios.cohort` ('benchmark' | 'swarm') isolation column.
--   2. Dedicated swarm tables (`swarm_slots`, `swarm_turns`, `swarm_trust_audits`)
--      with RLS and explicit PostgREST GRANTs so `/swarm` is publicly readable
--      without touching main `decisions`, `memories`, `market_feeling`, or
--      `*_predictions`.
--   3. Guard `get_homepage_header_stats`, `get_llm_leaderboard_metrics`, and
--      `enqueue_trade_broadcasts` with `cohort = 'benchmark'` so zero swarm
--      rows ever leak into the 32-portfolio homepage cohort, main leaderboard,
--      or Telegram/Discord broadcasts.
-- ============================================================================

-- 1. Portfolio cohort column -------------------------------------------------
ALTER TABLE public.portfolios
    ADD COLUMN IF NOT EXISTS cohort TEXT NOT NULL DEFAULT 'benchmark';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'portfolios_cohort_check'
          AND conrelid = 'public.portfolios'::regclass
    ) THEN
        ALTER TABLE public.portfolios
            ADD CONSTRAINT portfolios_cohort_check
            CHECK (cohort IN ('benchmark', 'swarm'));
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS idx_portfolios_cohort
    ON public.portfolios (cohort);

-- 1b. Allow 'swarm' provenance in trades.reasoning_source check constraint ----
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'trades'
          AND column_name = 'reasoning_source'
    ) THEN
        ALTER TABLE public.trades
            DROP CONSTRAINT IF EXISTS trades_reasoning_source_check;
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
                    'system_op',
                    'swarm'
                )
            );
    END IF;
END
$$;

-- 2. Swarm slot registry -----------------------------------------------------
CREATE TABLE IF NOT EXISTS public.swarm_slots (
    owner_id TEXT PRIMARY KEY,
    portfolio_id UUID REFERENCES public.portfolios(id) ON DELETE SET NULL,
    lane TEXT NOT NULL DEFAULT 'daily_portfolio'
        CHECK (lane IN ('daily_portfolio', 'daily_spy', 'daily_tlt', 'daily_picks', 'weekly_sector', 'live_spy', 'live_btc')),
    role TEXT NOT NULL CHECK (role IN ('mirror', 'exploratory')),
    display_name TEXT NOT NULL,
    mirrored_target TEXT,
    mirrored_track_id TEXT,
    archetype TEXT NOT NULL,
    charter TEXT NOT NULL,
    stagger_batch SMALLINT NOT NULL DEFAULT 0 CHECK (stagger_batch BETWEEN 0 AND 3),
    lifecycle_state TEXT NOT NULL DEFAULT 'active'
        CHECK (lifecycle_state IN ('active', 'frozen_survivor', 'culled', 'graduate_candidate')),
    epoch_number INTEGER NOT NULL DEFAULT 1 CHECK (epoch_number >= 1),
    epoch_started_at DATE NOT NULL DEFAULT CURRENT_DATE,
    cycle_started_at DATE NOT NULL DEFAULT CURRENT_DATE,
    consecutive_neg_cycles INTEGER NOT NULL DEFAULT 0,
    last_safety_check_at TIMESTAMPTZ,
    last_monthly_review_at TIMESTAMPTZ,
    active_variant_tag TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_swarm_slots_lane_batch
    ON public.swarm_slots (lane, stagger_batch);

ALTER TABLE public.swarm_slots ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Public read access for swarm_slots" ON public.swarm_slots;
CREATE POLICY "Public read access for swarm_slots"
    ON public.swarm_slots FOR SELECT
    USING (true);

DROP POLICY IF EXISTS "Service role write access for swarm_slots" ON public.swarm_slots;
CREATE POLICY "Service role write access for swarm_slots"
    ON public.swarm_slots FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

GRANT SELECT ON public.swarm_slots TO anon, authenticated;
GRANT ALL ON public.swarm_slots TO service_role;

-- 3. Isolated swarm turn log (never writes to main decisions/market_feeling) -
CREATE TABLE IF NOT EXISTS public.swarm_turns (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id TEXT NOT NULL REFERENCES public.swarm_slots(owner_id) ON DELETE CASCADE,
    portfolio_id UUID REFERENCES public.portfolios(id) ON DELETE SET NULL,
    epoch_number INTEGER NOT NULL DEFAULT 1,
    lane TEXT NOT NULL DEFAULT 'daily_portfolio',
    session_date DATE NOT NULL DEFAULT CURRENT_DATE,
    prompt_variant_tag TEXT,
    status TEXT NOT NULL DEFAULT 'ok' CHECK (status IN ('ok', 'flat', 'error', 'tool_error')),
    decisions_count INTEGER NOT NULL DEFAULT 0,
    trades_executed INTEGER NOT NULL DEFAULT 0,
    tool_calls_count INTEGER NOT NULL DEFAULT 0,
    tool_failures_count INTEGER NOT NULL DEFAULT 0,
    decisions_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    summary TEXT,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_swarm_turns_owner_created
    ON public.swarm_turns (owner_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_swarm_turns_session_date
    ON public.swarm_turns (session_date DESC);

ALTER TABLE public.swarm_turns ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Public read access for swarm_turns" ON public.swarm_turns;
CREATE POLICY "Public read access for swarm_turns"
    ON public.swarm_turns FOR SELECT
    USING (true);

DROP POLICY IF EXISTS "Service role write access for swarm_turns" ON public.swarm_turns;
CREATE POLICY "Service role write access for swarm_turns"
    ON public.swarm_turns FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

GRANT SELECT ON public.swarm_turns TO anon, authenticated;
GRANT ALL ON public.swarm_turns TO service_role;

-- 4. Isolated shadow-trust audits for swarm cohort ---------------------------
CREATE TABLE IF NOT EXISTS public.swarm_trust_audits (
    portfolio_id UUID PRIMARY KEY REFERENCES public.portfolios(id) ON DELETE CASCADE,
    owner_id TEXT NOT NULL,
    as_of_date DATE NOT NULL DEFAULT CURRENT_DATE,
    computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    verdict TEXT NOT NULL CHECK (verdict IN ('GRADUATE CANDIDATE', 'COLLECTING DATA', 'NO EDGE', 'DECAYING')),
    verdict_reason TEXT NOT NULL DEFAULT '',
    live_days INTEGER NOT NULL DEFAULT 0,
    days_needed INTEGER,
    total_trades INTEGER NOT NULL DEFAULT 0,
    last_trade_at TIMESTAMPTZ,
    portfolio_return_pct NUMERIC NOT NULL DEFAULT 0,
    spy_return_pct NUMERIC NOT NULL DEFAULT 0,
    excess_return_pct NUMERIC NOT NULL DEFAULT 0,
    max_drawdown_pct NUMERIC NOT NULL DEFAULT 0,
    info_ratio NUMERIC NOT NULL DEFAULT 0,
    capm_alpha_annualized NUMERIC NOT NULL DEFAULT 0,
    capm_beta NUMERIC NOT NULL DEFAULT 1,
    p_hac NUMERIC NOT NULL DEFAULT 1,
    p_boot NUMERIC NOT NULL DEFAULT 1,
    p_seq NUMERIC NOT NULL DEFAULT 1,
    q_bh NUMERIC NOT NULL DEFAULT 1,
    p_holm NUMERIC NOT NULL DEFAULT 1,
    is_decaying BOOLEAN NOT NULL DEFAULT FALSE,
    cusum_z NUMERIC NOT NULL DEFAULT 0,
    rolling_60d_excess_pct NUMERIC,
    cohort_size INTEGER NOT NULL DEFAULT 0,
    trust_rank INTEGER
);

CREATE INDEX IF NOT EXISTS idx_swarm_trust_audits_owner
    ON public.swarm_trust_audits (owner_id);

ALTER TABLE public.swarm_trust_audits ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Public read access for swarm_trust_audits" ON public.swarm_trust_audits;
CREATE POLICY "Public read access for swarm_trust_audits"
    ON public.swarm_trust_audits FOR SELECT
    USING (true);

DROP POLICY IF EXISTS "Service role write access for swarm_trust_audits" ON public.swarm_trust_audits;
CREATE POLICY "Service role write access for swarm_trust_audits"
    ON public.swarm_trust_audits FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

GRANT SELECT ON public.swarm_trust_audits TO anon, authenticated;
GRANT ALL ON public.swarm_trust_audits TO service_role;

-- 5. Guard homepage 32-portfolio header stats to benchmark cohort only -------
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
WITH archived_owners(owner_id) AS (
    VALUES
        ('sys-daily-spy-MiniMax-M3'),
        ('sys-daily-spy-close-MiniMax-M3'),
        ('sys-daily-spy-deepseek-v4-flash'),
        ('sys-daily-spy-close-deepseek-v4-flash'),
        ('sys-daily-tlt-close-deepseek-v4-flash'),
        ('sys-daily-tlt-close-gpt-5.6-luna'),
        ('sys-daily-spy-close-jev-local-autoresearched'),
        ('sys-daily-spy-close-jev-four-regime-champion'),
        ('gpt-5.6-luna'),
        ('MiniMax-M3'),
        ('deepseek-v4-flash'),
        ('claude-haiku-4-5')
),
cohort AS (
    SELECT p.id AS portfolio_id
    FROM public.portfolios p
    WHERE p.cohort = 'benchmark'
      AND p.owner_id NOT IN (SELECT owner_id FROM archived_owners)
      AND EXISTS (
          SELECT 1
          FROM public.trades t
          WHERE t.portfolio_id = p.id
      )
),
book_equity AS (
    SELECT p.id AS portfolio_id, p.total_equity
    FROM public.portfolios p
    JOIN cohort c ON c.portfolio_id = p.id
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
trailing_returns AS (
    SELECT
        t.window_days,
        be.portfolio_id,
        ROUND(
            COALESCE(
                ((be.total_equity - se.start_eq) / NULLIF(se.start_eq, 0)) * 100.0,
                0.0
            ),
            2
        ) AS return_pct
    FROM trailing_windows t
    CROSS JOIN book_equity be
    JOIN LATERAL (
        SELECT COALESCE(
            (
                SELECT pp.total_equity
                FROM public.portfolio_performance pp
                WHERE pp.portfolio_id = be.portfolio_id
                  AND pp.date <= t.anchor_date
                ORDER BY pp.date DESC
                LIMIT 1
            ),
            10000.00
        ) AS start_eq
    ) se ON TRUE
    WHERE EXISTS (
        SELECT 1
        FROM public.portfolio_performance pp
        WHERE pp.portfolio_id = be.portfolio_id
          AND pp.date <= t.anchor_date
    )
),
trailing_books AS (
    SELECT
        tr.window_days,
        tr.return_pct - ts.spy_raw_pct AS excess_pct
    FROM trailing_returns tr
    JOIN trailing_spy ts ON ts.window_days = tr.window_days
    WHERE ts.spy_raw_pct IS NOT NULL
      AND tr.return_pct IS NOT NULL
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
        ((be.total_equity / fm.first_equity) - 1.0) * 100.0
            - ((ls.close - sp.close) / sp.close) * 100.0 AS excess_pct
    FROM book_equity be
    JOIN first_marks fm ON fm.portfolio_id = be.portfolio_id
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
    WHERE be.total_equity IS NOT NULL
      AND be.total_equity > 0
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

GRANT EXECUTE ON FUNCTION public.get_homepage_header_stats() TO anon, authenticated, service_role;

-- 6. Guard main leaderboard RPC to benchmark cohort only ---------------------
CREATE OR REPLACE FUNCTION public.get_llm_leaderboard_metrics(time_window_days INT)
RETURNS TABLE (
    model_name TEXT,
    display_name TEXT,
    entity_type TEXT,
    portfolio_id UUID,
    recipe_id UUID,
    is_live BOOLEAN,
    total_equity NUMERIC,
    return_pct NUMERIC,
    realized_pnl NUMERIC,
    win_rate NUMERIC,
    total_trades BIGINT,
    average_confidence NUMERIC,
    conviction_score NUMERIC,
    api_success_rate NUMERIC,
    trading_activity_rate NUMERIC,
    trading_performance_score NUMERIC,
    reasoning_quality_score NUMERIC,
    consistency_score NUMERIC,
    up_days BIGINT,
    active_days BIGINT,
    composite_score NUMERIC
) LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public AS $$
DECLARE
    start_date DATE;
    end_date DATE := CURRENT_DATE;
    total_weekdays INT;
BEGIN
    IF time_window_days IS NOT NULL AND time_window_days > 0 THEN
        start_date := (NOW() - (time_window_days || ' days')::INTERVAL)::DATE;
    ELSE
        SELECT LEAST(
            COALESCE((SELECT MIN(created_at)::DATE FROM public.decisions), CURRENT_DATE),
            COALESCE((SELECT MIN(date) FROM public.portfolio_performance), CURRENT_DATE)
        )
        INTO start_date;
    END IF;

    SELECT COUNT(*)::INT INTO total_weekdays
    FROM generate_series(start_date, end_date, '1 day'::interval) d
    WHERE EXTRACT(isodow FROM d) < 6;

    IF total_weekdays <= 0 THEN
        total_weekdays := 1;
    END IF;

    RETURN QUERY
    WITH portfolio_models(slot, model_id) AS (
        VALUES
            ('claude-haiku', 'claude-haiku-5-5'),
            ('gpt-luna', 'gpt-6-luna'),
            ('gemini-flash-lite', 'gemini-3.5-flash-lite'),
            ('deepseek-flash', 'deepseek-flash'),
            ('minimax-flash', 'MiniMax-M3.1-Flash')
    ),
    active_llm_owners(owner_id) AS (
        SELECT slot FROM portfolio_models
    ),
    archived_owners(owner_id) AS (
        VALUES
            ('sys-daily-spy-MiniMax-M3'),
            ('sys-daily-spy-close-MiniMax-M3'),
            ('sys-daily-spy-deepseek-v4-flash'),
            ('sys-daily-spy-close-deepseek-v4-flash'),
            ('sys-daily-tlt-close-deepseek-v4-flash'),
            ('sys-daily-tlt-close-gpt-5.6-luna'),
            ('sys-daily-spy-close-jev-local-autoresearched'),
            ('sys-daily-spy-close-jev-four-regime-champion'),
            ('gpt-5.6-luna'),
            ('MiniMax-M3'),
            ('deepseek-v4-flash'),
            ('claude-haiku-4-5')
    ),
    active_portfolios AS (
        SELECT
            p.id,
            p.owner_id,
            p.total_equity,
            CASE
                WHEN LOWER(p.owner_id) LIKE 'sys-%' OR LOWER(p.owner_id) LIKE 'sys\_%' ESCAPE '\' THEN 'system'
                ELSE 'llm'
            END AS p_entity_type
        FROM public.portfolios p
        WHERE p.cohort = 'benchmark'
          AND (
              p.owner_id IN (SELECT owner_id FROM active_llm_owners)
              OR LOWER(p.owner_id) LIKE 'sys-%'
              OR LOWER(p.owner_id) LIKE 'sys\_%' ESCAPE '\'
          )
          AND p.owner_id NOT IN (SELECT owner_id FROM archived_owners)
    ),
    model_decisions AS (
        SELECT
            d.model_name AS m_name,
            COALESCE(AVG(d.confidence), 0.0) AS avg_conf,
            COALESCE(
                (COUNT(CASE WHEN d.status != 'ERROR_PROVIDER' THEN 1 END)::NUMERIC * 100.0) /
                NULLIF(COUNT(d.id), 0),
                0.0
            ) AS api_succ_rate,
            COUNT(DISTINCT (d.created_at::DATE))::INT AS active_days
        FROM public.decisions d
        WHERE d.created_at >= start_date
          AND d.model_name IN (SELECT model_id FROM portfolio_models)
        GROUP BY d.model_name
    ),
    model_conviction AS (
        SELECT
            mc.m_name,
            mc.n_predictions,
            ROUND((50.0 + 50.0 * TANH(mc.mean_cp / 50.0))::NUMERIC, 2) AS conviction_norm
        FROM (
            SELECT
                dp.model_name AS m_name,
                COUNT(*)::INT AS n_predictions,
                COALESCE(
                    AVG(
                        CASE
                            WHEN dp.predicted_direction = 'HOLD' THEN 0.0
                            WHEN dp.is_correct IS TRUE
                                THEN 100.0 * LN(2.0 * (0.50 + 0.35 * (GREATEST(LEAST(dp.confidence, 100.0), 50.0) - 50.0) / 50.0))
                            WHEN dp.is_correct IS FALSE
                                THEN 100.0 * LN(2.0 - 2.0 * (0.50 + 0.35 * (GREATEST(LEAST(dp.confidence, 100.0), 50.0) - 50.0) / 50.0))
                            ELSE 0.0
                        END
                    ),
                    0.0
                ) AS mean_cp
            FROM public.daily_predictions dp
            WHERE dp.status = 'evaluated'
              AND dp.target_date >= start_date
              AND dp.model_name IN (SELECT model_id FROM portfolio_models)
            GROUP BY dp.model_name
        ) mc
    ),
    portfolio_trades AS (
        SELECT
            ap.id AS portfolio_id,
            COALESCE(
                SUM(
                    CASE
                        WHEN t.signal IN ('SELL', 'COVER') AND t.realized_pnl IS NOT NULL
                            THEN t.realized_pnl
                        ELSE 0.0
                    END
                ),
                0.0
            ) AS sum_realized_pnl,
            COUNT(
                CASE
                    WHEN t.signal IN ('SELL', 'COVER')
                     AND t.realized_pnl IS NOT NULL
                     AND t.realized_pnl > 0
                        THEN 1
                END
            )::BIGINT AS closed_wins,
            COUNT(
                CASE
                    WHEN t.signal IN ('SELL', 'COVER')
                     AND t.realized_pnl IS NOT NULL
                        THEN 1
                END
            )::BIGINT AS closed_total
        FROM active_portfolios ap
        LEFT JOIN public.trades t
            ON t.portfolio_id = ap.id
           AND t.executed_at >= start_date
        GROUP BY ap.id
    ),
    open_short_lots AS (
        SELECT
            t.portfolio_id,
            UPPER(t.ticker) AS ticker,
            t.price AS entry_price,
            COALESCE(mc.price, t.price) AS current_price
        FROM public.trades t
        JOIN active_portfolios ap ON ap.id = t.portfolio_id
        LEFT JOIN public.market_data_cache mc ON UPPER(mc.ticker) = UPPER(t.ticker)
        WHERE UPPER(t.signal) = 'SHORT'
          AND t.realized_pnl IS NULL
          AND NOT EXISTS (
              SELECT 1
              FROM public.trades c
              WHERE c.portfolio_id = t.portfolio_id
                AND UPPER(c.ticker) = UPPER(t.ticker)
                AND UPPER(c.signal) = 'COVER'
                AND c.executed_at >= t.executed_at
          )
    ),
    portfolio_open_positions AS (
        SELECT
            combined_pos.portfolio_id,
            COUNT(CASE WHEN combined_pos.is_win THEN 1 END)::BIGINT AS open_wins,
            COUNT(*)::BIGINT AS open_total
        FROM (
            SELECT
                pp.portfolio_id,
                (pp.unrealized_pnl_usd > 0) AS is_win
            FROM public.position_pnl pp
            UNION ALL
            SELECT
                osl.portfolio_id,
                ((osl.entry_price - osl.current_price) > 0) AS is_win
            FROM open_short_lots osl
        ) combined_pos
        GROUP BY combined_pos.portfolio_id
    ),
    starting_equities AS (
        SELECT
            ap.id AS portfolio_id,
            COALESCE(
                (SELECT pe.total_equity
                 FROM public.portfolio_performance pe
                 WHERE pe.portfolio_id = ap.id AND pe.date <= start_date
                 ORDER BY pe.date DESC
                 LIMIT 1),
                10000.00
            ) AS start_eq
        FROM active_portfolios ap
    ),
    portfolio_perf_ordered AS (
        SELECT
            pe.portfolio_id,
            pe.date,
            pe.total_equity,
            LAG(pe.total_equity) OVER (PARTITION BY pe.portfolio_id ORDER BY pe.date ASC) AS prev_equity
        FROM public.portfolio_performance pe
        JOIN active_portfolios ap ON ap.id = pe.portfolio_id
        WHERE pe.date >= (start_date - INTERVAL '14 days')::DATE
    ),
    portfolio_consistency AS (
        SELECT
            ppo.portfolio_id,
            COUNT(CASE WHEN ppo.total_equity > ppo.prev_equity THEN 1 END)::BIGINT AS pos_days,
            COUNT(*)::BIGINT AS active_return_days
        FROM portfolio_perf_ordered ppo
        WHERE ppo.date >= start_date
          AND ppo.prev_equity IS NOT NULL
          AND ppo.prev_equity > 0
          AND ppo.total_equity <> ppo.prev_equity
        GROUP BY ppo.portfolio_id
    ),
    portfolio_metrics AS (
        SELECT
            ap.owner_id AS model_name,
            ap.owner_id AS display_name,
            ap.p_entity_type AS entity_type,
            ap.id AS portfolio_id,
            NULL::UUID AS recipe_id,
            TRUE AS is_live,
            ap.total_equity,
            ROUND(COALESCE(((ap.total_equity - seq.start_eq) / NULLIF(seq.start_eq, 0)) * 100.0, 0.0), 2) AS return_pct,
            ROUND(COALESCE(pt.sum_realized_pnl, 0.0), 2) AS realized_pnl,
            CASE
                WHEN (COALESCE(pt.closed_total, 0) + COALESCE(pop.open_total, 0)) > 0 THEN
                    ROUND(
                        ((COALESCE(pt.closed_wins, 0) + COALESCE(pop.open_wins, 0))::NUMERIC * 100.0) /
                        (COALESCE(pt.closed_total, 0) + COALESCE(pop.open_total, 0)),
                        2
                    )
                ELSE NULL::NUMERIC
            END AS win_rate,
            COALESCE(pt.closed_total, 0::BIGINT) AS total_trades,
            CASE
                WHEN ap.p_entity_type = 'llm' THEN ROUND(COALESCE(mdec.avg_conf, 0.0), 2)
                ELSE NULL::NUMERIC
            END AS average_confidence,
            CASE
                WHEN ap.p_entity_type = 'llm' THEN ROUND(COALESCE(mconv.conviction_norm, 50.0)::NUMERIC, 2)
                ELSE NULL::NUMERIC
            END AS conviction_score,
            ROUND(COALESCE(mdec.api_succ_rate, 100.0), 2) AS api_success_rate,
            ROUND(
                LEAST(
                    COALESCE((COALESCE(pc.active_return_days, mdec.active_days, 0)::NUMERIC / total_weekdays) * 100.0, 0.0),
                    100.0
                ),
                2
            ) AS trading_activity_rate,
            CASE
                WHEN (COALESCE(pt.closed_total, 0) + COALESCE(pop.open_total, 0)) > 0 THEN
                    ((COALESCE(pt.closed_wins, 0) + COALESCE(pop.open_wins, 0))::NUMERIC * 100.0) /
                    (COALESCE(pt.closed_total, 0) + COALESCE(pop.open_total, 0))
                ELSE 50.0
            END AS effective_win_rate,
            ROUND(
                ((COALESCE(pc.pos_days, 0)::NUMERIC + 2.0) * 100.0) /
                (COALESCE(pc.active_return_days, 0)::NUMERIC + 4.0),
                2
            ) AS calc_consistency_score,
            COALESCE(pc.pos_days, 0)::BIGINT AS up_days,
            COALESCE(pc.active_return_days, 0)::BIGINT AS active_days,
            (
                COALESCE(pt.closed_total, 0) > 0
                OR COALESCE(pop.open_total, 0) > 0
                OR COALESCE(pc.active_return_days, 0) > 0
                OR ABS(ap.total_equity - seq.start_eq) > 0.01
            ) AS has_activity
        FROM active_portfolios ap
        LEFT JOIN portfolio_models pm ON pm.slot = ap.owner_id
        LEFT JOIN model_decisions mdec ON mdec.m_name = pm.model_id
        LEFT JOIN model_conviction mconv ON mconv.m_name = pm.model_id
        LEFT JOIN portfolio_trades pt ON pt.portfolio_id = ap.id
        LEFT JOIN portfolio_open_positions pop ON pop.portfolio_id = ap.id
        LEFT JOIN starting_equities seq ON seq.portfolio_id = ap.id
        LEFT JOIN portfolio_consistency pc ON pc.portfolio_id = ap.id
    ),
    scored AS (
        SELECT
            c.model_name,
            c.display_name,
            c.entity_type,
            c.portfolio_id,
            c.recipe_id,
            c.is_live,
            c.total_equity,
            c.return_pct,
            c.realized_pnl,
            c.win_rate,
            c.total_trades,
            c.average_confidence,
            c.conviction_score,
            c.api_success_rate,
            c.trading_activity_rate,
            CASE
                WHEN NOT c.has_activity THEN 0.00::NUMERIC
                ELSE ROUND(
                    (0.7 * LEAST(GREATEST(((c.return_pct + 15.0) / 30.0) * 100.0, 0.0), 100.0)) +
                    (0.3 * c.effective_win_rate),
                    2
                )
            END AS trading_performance_score,
            c.conviction_score AS reasoning_quality_score,
            c.calc_consistency_score AS consistency_score,
            c.up_days,
            c.active_days,
            c.has_activity
        FROM portfolio_metrics c
    )
    SELECT
        s.model_name,
        s.display_name,
        s.entity_type,
        s.portfolio_id,
        s.recipe_id,
        s.is_live,
        s.total_equity,
        s.return_pct,
        s.realized_pnl,
        s.win_rate,
        s.total_trades,
        s.average_confidence,
        s.conviction_score,
        s.api_success_rate,
        s.trading_activity_rate,
        s.trading_performance_score,
        s.reasoning_quality_score,
        s.consistency_score,
        s.up_days,
        s.active_days,
        CASE
            WHEN NOT s.has_activity THEN 0.00::NUMERIC
            WHEN s.entity_type = 'llm' THEN ROUND(
                (0.5 * s.trading_performance_score) +
                (0.3 * COALESCE(s.conviction_score, 50.0)) +
                (0.2 * s.consistency_score),
                2
            )
            ELSE ROUND(
                (0.7 * s.trading_performance_score) +
                (0.3 * s.consistency_score),
                2
            )
        END AS composite_score
    FROM scored s
    ORDER BY
        composite_score DESC,
        s.return_pct DESC,
        s.model_name ASC;
END;
$$;

GRANT EXECUTE ON FUNCTION public.get_llm_leaderboard_metrics(time_window_days INT) TO anon, authenticated, service_role;

DROP FUNCTION IF EXISTS public.get_leaderboard_page(INT, TEXT, TEXT, TEXT, INT, INT);

CREATE OR REPLACE FUNCTION public.get_leaderboard_page(
    p_time_window_days INT DEFAULT 30,
    p_category TEXT DEFAULT 'all',
    p_sort_by TEXT DEFAULT 'trust',
    p_sort_dir TEXT DEFAULT 'desc',
    p_limit INT DEFAULT 10,
    p_offset INT DEFAULT 0
)
RETURNS TABLE (
    model_name TEXT,
    display_name TEXT,
    entity_type TEXT,
    portfolio_id UUID,
    recipe_id UUID,
    is_live BOOLEAN,
    total_equity NUMERIC,
    return_pct NUMERIC,
    realized_pnl NUMERIC,
    win_rate NUMERIC,
    total_trades BIGINT,
    average_confidence NUMERIC,
    conviction_score NUMERIC,
    api_success_rate NUMERIC,
    trading_activity_rate NUMERIC,
    trading_performance_score NUMERIC,
    reasoning_quality_score NUMERIC,
    consistency_score NUMERIC,
    up_days BIGINT,
    active_days BIGINT,
    composite_score NUMERIC,
    rank BIGINT,
    score_rank BIGINT,
    total_count BIGINT,
    all_count BIGINT,
    llm_count BIGINT,
    system_count BIGINT,
    user_bot_count BIGINT,
    is_podium BOOLEAN,
    is_page_row BOOLEAN,
    is_active BOOLEAN
) LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_category TEXT := COALESCE(NULLIF(TRIM(p_category), ''), 'all');
    v_sort_by TEXT := COALESCE(NULLIF(TRIM(p_sort_by), ''), 'trust');
    v_sort_dir TEXT := LOWER(COALESCE(NULLIF(TRIM(p_sort_dir), ''), 'desc'));
    v_limit INT := LEAST(GREATEST(COALESCE(p_limit, 10), 1), 50);
    v_offset INT := GREATEST(COALESCE(p_offset, 0), 0);
BEGIN
    IF v_category NOT IN ('all', 'llm', 'system') THEN
        v_category := 'all';
    END IF;
    IF v_sort_by NOT IN (
        'return_pct', 'win_rate', 'realized_pnl', 'consistency_score', 'composite_score', 'trust'
    ) THEN
        v_sort_by := 'trust';
    END IF;
    IF v_sort_dir NOT IN ('asc', 'desc') THEN
        v_sort_dir := 'desc';
    END IF;

    RETURN QUERY
    WITH base AS (
        SELECT *
        FROM public.get_llm_leaderboard_metrics(p_time_window_days) m
        WHERE m.entity_type IN ('llm', 'system')
    ),
    counts AS (
        SELECT
            COUNT(*)::BIGINT AS c_all,
            COUNT(*) FILTER (WHERE b.entity_type = 'llm')::BIGINT AS c_llm,
            COUNT(*) FILTER (WHERE b.entity_type = 'system')::BIGINT AS c_system,
            0::BIGINT AS c_user_bot
        FROM base b
    ),
    filtered AS (
        SELECT
            b.*,
            (COALESCE(b.total_trades, 0) > 0 OR COALESCE(b.active_days, 0) > 0) AS is_active,
            CASE pta.verdict
                WHEN 'PROMOTED' THEN 0
                WHEN 'COLLECTING DATA' THEN 1
                WHEN 'NO EDGE' THEN 2
                WHEN 'DECAYING' THEN 3
                ELSE 4
            END AS trust_tier,
            COALESCE(pta.p_seq, 1.0) AS trust_p_seq,
            COALESCE(pta.excess_return_pct, -999999.0) AS trust_excess_pct,
            COALESCE(pta.alpaca_match_pct, 0.0) AS trust_alpaca_pct,
            COALESCE(pta.live_days, 0) AS trust_live_days,
            ROW_NUMBER() OVER (ORDER BY b.composite_score DESC, b.return_pct DESC, b.model_name ASC) AS cat_rank,
            COUNT(*) OVER ()::BIGINT AS cat_total
        FROM base b
        LEFT JOIN public.portfolio_trust_audits pta
            ON pta.portfolio_id = b.portfolio_id
        WHERE v_category = 'all' OR b.entity_type = v_category
    ),
    ordered AS (
        SELECT
            f.*,
            ROW_NUMBER() OVER (
                ORDER BY
                    CASE WHEN f.is_active THEN 0 ELSE 1 END ASC,
                    CASE WHEN v_sort_by = 'trust' AND v_sort_dir = 'desc' THEN f.trust_tier END ASC,
                    CASE WHEN v_sort_by = 'trust' AND v_sort_dir = 'desc' THEN f.trust_p_seq END ASC,
                    CASE WHEN v_sort_by = 'trust' AND v_sort_dir = 'desc' THEN f.trust_excess_pct END DESC,
                    CASE WHEN v_sort_by = 'trust' AND v_sort_dir = 'desc' THEN f.trust_alpaca_pct END DESC,
                    CASE WHEN v_sort_by = 'trust' AND v_sort_dir = 'desc' THEN f.trust_live_days END DESC,
                    CASE WHEN v_sort_by = 'trust' AND v_sort_dir = 'asc' THEN f.trust_tier END DESC,
                    CASE WHEN v_sort_by = 'trust' AND v_sort_dir = 'asc' THEN f.trust_p_seq END DESC,
                    CASE WHEN v_sort_by = 'trust' AND v_sort_dir = 'asc' THEN f.trust_excess_pct END ASC,
                    CASE WHEN v_sort_by = 'trust' AND v_sort_dir = 'asc' THEN f.trust_alpaca_pct END ASC,
                    CASE WHEN v_sort_by = 'trust' AND v_sort_dir = 'asc' THEN f.trust_live_days END ASC,
                    CASE WHEN v_sort_by = 'return_pct' AND v_sort_dir = 'asc' THEN f.return_pct END ASC NULLS LAST,
                    CASE WHEN v_sort_by = 'return_pct' AND v_sort_dir = 'desc' THEN f.return_pct END DESC NULLS LAST,
                    CASE WHEN v_sort_by = 'realized_pnl' AND v_sort_dir = 'asc' THEN f.realized_pnl END ASC NULLS LAST,
                    CASE WHEN v_sort_by = 'realized_pnl' AND v_sort_dir = 'desc' THEN f.realized_pnl END DESC NULLS LAST,
                    CASE WHEN v_sort_by = 'win_rate' AND v_sort_dir = 'asc' THEN f.win_rate END ASC NULLS LAST,
                    CASE WHEN v_sort_by = 'win_rate' AND v_sort_dir = 'desc' THEN f.win_rate END DESC NULLS LAST,
                    CASE WHEN v_sort_by = 'consistency_score' AND v_sort_dir = 'asc' THEN f.consistency_score END ASC NULLS LAST,
                    CASE WHEN v_sort_by = 'consistency_score' AND v_sort_dir = 'desc' THEN f.consistency_score END DESC NULLS LAST,
                    CASE WHEN v_sort_by = 'composite_score' AND v_sort_dir = 'asc' THEN f.composite_score END ASC NULLS LAST,
                    CASE WHEN v_sort_by = 'composite_score' AND v_sort_dir = 'desc' THEN f.composite_score END DESC NULLS LAST,
                    f.cat_rank ASC
            ) AS sort_pos
        FROM filtered f
    )
    SELECT
        o.model_name,
        o.display_name,
        o.entity_type,
        o.portfolio_id,
        o.recipe_id,
        o.is_live,
        o.total_equity,
        o.return_pct,
        o.realized_pnl,
        o.win_rate,
        o.total_trades,
        o.average_confidence,
        o.conviction_score,
        o.api_success_rate,
        o.trading_activity_rate,
        o.trading_performance_score,
        o.reasoning_quality_score,
        o.consistency_score,
        o.up_days,
        o.active_days,
        o.composite_score,
        CASE WHEN o.is_active THEN o.sort_pos END AS rank,
        o.cat_rank AS score_rank,
        o.cat_total AS total_count,
        cnt.c_all AS all_count,
        cnt.c_llm AS llm_count,
        cnt.c_system AS system_count,
        cnt.c_user_bot AS user_bot_count,
        (o.cat_rank <= 3) AS is_podium,
        (o.sort_pos > v_offset AND o.sort_pos <= v_offset + v_limit) AS is_page_row,
        o.is_active
    FROM ordered o
    CROSS JOIN counts cnt
    WHERE o.cat_rank <= 3
       OR (o.sort_pos > v_offset AND o.sort_pos <= v_offset + v_limit)
    ORDER BY
        o.sort_pos ASC,
        o.cat_rank ASC;
END;
$$;

GRANT EXECUTE ON FUNCTION public.get_leaderboard_page(INT, TEXT, TEXT, TEXT, INT, INT) TO anon, authenticated, service_role;

-- 7. Guard trade broadcast trigger to benchmark cohort only ------------------
CREATE OR REPLACE FUNCTION public.enqueue_trade_broadcasts()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $fn$
DECLARE
    v_owner  text;
    v_cohort text;
    v_reason text;
    v_pnl    numeric;
BEGIN
    BEGIN
        IF NEW.executed_at IS NULL
           OR NEW.executed_at <= now() - interval '2 minutes'
           OR NEW.executed_at >= now() + interval '1 hour' THEN
            RETURN NULL;
        END IF;

        SELECT p.owner_id, p.cohort INTO v_owner, v_cohort
          FROM public.portfolios p
         WHERE p.id = NEW.portfolio_id;

        IF v_owner IS NULL
           OR v_owner = 'test_model'
           OR COALESCE(v_cohort, 'benchmark') <> 'benchmark' THEN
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

NOTIFY pgrst, 'reload schema';
