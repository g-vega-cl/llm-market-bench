-- ============================================================================
-- Migration: 20261215130000_rename_model_portfolios.sql
-- Continuous model portfolio identity, step 1 of 3.
--
-- Rename the active model portfolios to version-free family slot owner ids
-- (`PORTFOLIO_MODELS` keys in packages/config/models.json). Portfolio rows keep
-- their UUIDs, cash, equity, positions, trades and trust history; every FK and
-- per-portfolio table keys on portfolio_id, so only the owner slug changes.
-- Model ids stay in `decisions.model_name` (the version that took the decision).
--
-- Also moves `is_anchored_benchmark_owner`'s live-LLM whitelist to the slots so
-- the public benchmarking cohort follows the family, not one model version.
-- ============================================================================

UPDATE public.portfolios AS p
   SET owner_id = v.new_owner_id
  FROM (
        VALUES
            ('claude-haiku-5-5', 'claude-haiku'),
            ('gpt-6-luna', 'gpt-luna'),
            ('gemini-3.5-flash-lite', 'gemini-flash-lite'),
            ('MiniMax-M3.1-Flash', 'minimax-flash'),
            ('sys-daily-spy-MiniMax-M3.1-Flash', 'sys-daily-spy-minimax-flash'),
            ('sys-daily-spy-close-MiniMax-M3.1-Flash', 'sys-daily-spy-close-minimax-flash'),
            ('sys-picks-MiniMax-M3.1-Flash', 'sys-picks-minimax-flash'),
            ('sys-picks-gpt-6-luna', 'sys-picks-gpt-luna'),
            ('sys-daily-tlt-close-gpt-6-luna', 'sys-daily-tlt-close-gpt-luna')
       ) AS v(old_owner_id, new_owner_id)
 WHERE p.owner_id = v.old_owner_id;

CREATE OR REPLACE FUNCTION public.is_anchored_benchmark_owner(p_owner TEXT)
RETURNS BOOLEAN
LANGUAGE plpgsql
IMMUTABLE
AS $fn$
BEGIN
    IF p_owner IS NULL OR p_owner = 'test_model' THEN
        RETURN FALSE;
    END IF;

    -- anchor_archived_owner_ids_begin
    IF p_owner IN (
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
        RETURN FALSE;
    END IF;
    -- anchor_archived_owner_ids_end

    RETURN (
        p_owner IN (
            'gpt-luna',
            'claude-haiku',
            'gemini-flash-lite',
            'deepseek-flash',
            'minimax-flash',
            'live-spy-trader'
        )
        OR LOWER(p_owner) LIKE 'sys-%'
        OR LOWER(p_owner) LIKE 'sys\_%' ESCAPE '\'
    );
END;
$fn$;

REVOKE ALL ON FUNCTION public.is_anchored_benchmark_owner(TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.is_anchored_benchmark_owner(TEXT) TO service_role;

NOTIFY pgrst, 'reload schema';
