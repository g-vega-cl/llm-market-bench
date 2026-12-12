-- Add `'trust'` sort option to `public.get_leaderboard_page` so `/` can rank
-- portfolios by pre-materialized `portfolio_trust_audits` evidence server-side
-- before pagination.
--
-- Sort tier order (`p_sort_dir = 'desc'`, most trustworthy first):
--   1. Active rows before idle rows (existing invariant)
--   2. Verdict tier: PROMOTED (0) < COLLECTING DATA (1) < NO EDGE (2) < DECAYING (3) < unaudited (4)
--   3. Lower sequential p-value (`p_seq ASC`)
--   4. Higher cumulative excess return vs SPY (`excess_return_pct DESC`)
--   5. Higher Alpaca paper-order receipt coverage (`alpaca_match_pct DESC`)
--   6. Longer live track record (`live_days DESC`)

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
