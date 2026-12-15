-- ============================================================================
-- Migration: 20261215140000_model_epochs_and_trade_version.sql
-- Continuous model portfolio identity, step 2 of 3.
--
-- * `portfolio_model_epochs`: one row per model version a portfolio ran under;
--   at most one open epoch per portfolio. Written by `main.py model-epoch --slot`.
-- * `trades.model_version`: the model version that took the trade. A BEFORE
--   INSERT trigger stamps it from `decisions.model_name` when the trade carries
--   a decision, otherwise from the portfolio's open epoch at `executed_at`.
-- * Seeds one epoch per model-driven portfolio (mapping inlined, same values as
--   packages/config/models.json PORTFOLIO_MODELS) and backfills existing trades.
--
-- Model-driven = the five LLM family slots, their sys-daily-spy / sys-daily-spy-close /
-- sys-daily-tlt-close / sys-picks books (NOT sys-picks-consensus / other sys books),
-- lin-renko-agent-deepseek-flash, and the archived model books (closed epochs).
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.portfolio_model_epochs (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    portfolio_id UUID NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
    model_id     TEXT NOT NULL CHECK (btrim(model_id) <> ''),
    started_at   TIMESTAMPTZ NOT NULL,
    ended_at     TIMESTAMPTZ,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (ended_at IS NULL OR ended_at > started_at)
);

COMMENT ON TABLE public.portfolio_model_epochs IS
    'Model version epochs per portfolio; a version bump closes the open epoch and opens the next one.';

CREATE UNIQUE INDEX IF NOT EXISTS uq_portfolio_model_epochs_one_open
    ON public.portfolio_model_epochs (portfolio_id)
    WHERE ended_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_portfolio_model_epochs_portfolio_started
    ON public.portfolio_model_epochs (portfolio_id, started_at DESC);

ALTER TABLE public.portfolio_model_epochs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Allow public read access on portfolio_model_epochs"
    ON public.portfolio_model_epochs;
CREATE POLICY "Allow public read access on portfolio_model_epochs"
    ON public.portfolio_model_epochs
    FOR SELECT
    TO anon, authenticated
    USING (true);

DROP POLICY IF EXISTS "Allow service role full access on portfolio_model_epochs"
    ON public.portfolio_model_epochs;
CREATE POLICY "Allow service role full access on portfolio_model_epochs"
    ON public.portfolio_model_epochs
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

GRANT SELECT ON public.portfolio_model_epochs TO anon, authenticated;
GRANT ALL ON public.portfolio_model_epochs TO service_role;

ALTER TABLE public.trades ADD COLUMN IF NOT EXISTS model_version TEXT;

COMMENT ON COLUMN public.trades.model_version IS
    'Model version that took the trade: decisions.model_name when the trade has a decision, else the portfolio model epoch covering executed_at.';

-- Seed one epoch per model-driven portfolio. Legacy archived books open on their
-- last version and close at their last recorded activity.
INSERT INTO public.portfolio_model_epochs (portfolio_id, model_id, started_at, ended_at)
SELECT
    p.id,
    v.model_id,
    s.started_at,
    CASE
        WHEN v.legacy THEN GREATEST(s.finished_at, s.started_at) + INTERVAL '1 second'
        ELSE NULL
    END
FROM public.portfolios p
JOIN (
        VALUES
            ('claude-haiku', 'claude-haiku-5-5', FALSE),
            ('gpt-luna', 'gpt-6-luna', FALSE),
            ('gemini-flash-lite', 'gemini-3.5-flash-lite', FALSE),
            ('deepseek-flash', 'deepseek-flash', FALSE),
            ('minimax-flash', 'MiniMax-M3.1-Flash', FALSE),
            ('sys-daily-spy-minimax-flash', 'MiniMax-M3.1-Flash', FALSE),
            ('sys-daily-spy-close-minimax-flash', 'MiniMax-M3.1-Flash', FALSE),
            ('sys-picks-minimax-flash', 'MiniMax-M3.1-Flash', FALSE),
            ('sys-picks-gpt-luna', 'gpt-6-luna', FALSE),
            ('sys-daily-tlt-close-gpt-luna', 'gpt-6-luna', FALSE),
            ('sys-daily-spy-deepseek-flash', 'deepseek-flash', FALSE),
            ('sys-daily-spy-close-deepseek-flash', 'deepseek-flash', FALSE),
            ('sys-daily-tlt-close-deepseek-flash', 'deepseek-flash', FALSE),
            ('sys-picks-deepseek-flash', 'deepseek-flash', FALSE),
            ('lin-renko-agent-deepseek-flash', 'deepseek-flash', FALSE),
            ('sys-daily-spy-close-~typesafe/jev-latest', '~typesafe/jev-latest', FALSE),
            ('sys-daily-tlt-close-~typesafe/jev-latest', '~typesafe/jev-latest', FALSE),
            ('gpt-5.6-luna', 'gpt-5.6-luna', TRUE),
            ('MiniMax-M3', 'MiniMax-M3', TRUE),
            ('deepseek-v4-flash', 'deepseek-v4-flash', TRUE),
            ('sys-daily-spy-MiniMax-M3', 'MiniMax-M3', TRUE),
            ('sys-daily-spy-close-MiniMax-M3', 'MiniMax-M3', TRUE),
            ('sys-daily-spy-deepseek-v4-flash', 'deepseek-v4-flash', TRUE),
            ('sys-daily-spy-close-deepseek-v4-flash', 'deepseek-v4-flash', TRUE),
            ('sys-daily-tlt-close-deepseek-v4-flash', 'deepseek-v4-flash', TRUE),
            ('sys-daily-tlt-close-gpt-5.6-luna', 'gpt-5.6-luna', TRUE),
            ('sys-daily-spy-close-jev-local-autoresearched', '~typesafe/jev-latest', TRUE),
            ('sys-daily-spy-close-jev-four-regime-champion', '~typesafe/jev-latest', TRUE)
       ) AS v(owner_id, model_id, legacy)
    ON v.owner_id = p.owner_id
CROSS JOIN LATERAL (
    SELECT
        LEAST(
            COALESCE(
                (SELECT MIN(pe.date::TIMESTAMP AT TIME ZONE 'UTC')
                   FROM public.portfolio_performance pe
                  WHERE pe.portfolio_id = p.id),
                NOW()
            ),
            COALESCE(
                (SELECT MIN(t.executed_at) FROM public.trades t WHERE t.portfolio_id = p.id),
                NOW()
            )
        ) AS started_at,
        GREATEST(
            COALESCE(
                (SELECT MAX(pe.date::TIMESTAMP AT TIME ZONE 'UTC')
                   FROM public.portfolio_performance pe
                  WHERE pe.portfolio_id = p.id),
                'epoch'::TIMESTAMPTZ
            ),
            COALESCE(
                (SELECT MAX(t.executed_at) FROM public.trades t WHERE t.portfolio_id = p.id),
                'epoch'::TIMESTAMPTZ
            )
        ) AS finished_at
) AS s
WHERE NOT EXISTS (
    SELECT 1 FROM public.portfolio_model_epochs e WHERE e.portfolio_id = p.id
);

-- Backfill: decisions first (the exact model version that decided), then epochs.
UPDATE public.trades t
   SET model_version = NULLIF(btrim(d.model_name), '')
  FROM public.decisions d
 WHERE t.decision_id = d.id
   AND t.model_version IS NULL
   AND NULLIF(btrim(d.model_name), '') IS NOT NULL;

UPDATE public.trades t
   SET model_version = e.model_id
  FROM public.portfolio_model_epochs e
 WHERE e.portfolio_id = t.portfolio_id
   AND t.model_version IS NULL
   AND t.executed_at >= e.started_at
   AND (e.ended_at IS NULL OR t.executed_at < e.ended_at);

CREATE OR REPLACE FUNCTION public.fill_trade_model_version()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $fn$
DECLARE
    v_model TEXT;
BEGIN
    IF NEW.model_version IS NOT NULL AND btrim(NEW.model_version) <> '' THEN
        RETURN NEW;
    END IF;

    IF NEW.decision_id IS NOT NULL THEN
        SELECT NULLIF(btrim(d.model_name), '')
          INTO v_model
          FROM public.decisions d
         WHERE d.id = NEW.decision_id;
    END IF;

    IF v_model IS NULL THEN
        SELECT e.model_id
          INTO v_model
          FROM public.portfolio_model_epochs e
         WHERE e.portfolio_id = NEW.portfolio_id
           AND e.started_at <= NEW.executed_at
           AND (e.ended_at IS NULL OR NEW.executed_at < e.ended_at)
         ORDER BY e.started_at DESC
         LIMIT 1;
    END IF;

    NEW.model_version := v_model;
    RETURN NEW;
END;
$fn$;

DROP TRIGGER IF EXISTS trg_fill_trade_model_version ON public.trades;
CREATE TRIGGER trg_fill_trade_model_version
    BEFORE INSERT ON public.trades
    FOR EACH ROW
    EXECUTE FUNCTION public.fill_trade_model_version();

REVOKE ALL ON FUNCTION public.fill_trade_model_version() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.fill_trade_model_version() TO service_role;

NOTIFY pgrst, 'reload schema';
