-- ============================================================================
-- Migration: 20261215150000_leaderboard_metrics_portfolio_slots.sql
-- Continuous model portfolio identity, step 3 of 3.
--
-- `get_llm_leaderboard_metrics` now ranks the five version-free LLM family
-- slots (`PORTFOLIO_MODELS` keys). Decisions and daily predictions still key
-- on the model version id, so the mapping is inlined in the RPC: portfolios
-- join by slot, model_decisions/model_conviction join by the slot's model id.
-- `get_leaderboard_page` is included verbatim (same body as 20261212003000) so the
-- newest metrics definition also carries the page RPC that wraps it.
-- ============================================================================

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
        WHERE (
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

NOTIFY pgrst, 'reload schema';
