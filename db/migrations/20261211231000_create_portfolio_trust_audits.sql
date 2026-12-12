-- Pre-materialized live SPY significance, CUSUM decay, and promotion verdicts.
--
-- Computed daily post-close by apps/engine/audit/strategy_trust.py from live
-- portfolio_performance, trades, order_attestations, and SPY price_history.
-- Read-only on the public `/` Audited Strategies board.

CREATE TABLE IF NOT EXISTS public.portfolio_trust_audits (
    portfolio_id           UUID PRIMARY KEY REFERENCES public.portfolios(id) ON DELETE CASCADE,
    as_of_date             DATE NOT NULL,
    computed_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    verdict                TEXT NOT NULL CHECK (verdict IN ('PROMOTED', 'DECAYING', 'COLLECTING DATA', 'NO EDGE')),
    verdict_reason         TEXT NOT NULL DEFAULT '',
    live_days              INTEGER NOT NULL DEFAULT 0,
    days_needed            INTEGER,
    total_trades           INTEGER NOT NULL DEFAULT 0,
    last_trade_at          TIMESTAMPTZ,
    portfolio_return_pct   NUMERIC NOT NULL DEFAULT 0,
    spy_return_pct         NUMERIC NOT NULL DEFAULT 0,
    excess_return_pct      NUMERIC NOT NULL DEFAULT 0,
    max_drawdown_pct       NUMERIC NOT NULL DEFAULT 0,
    info_ratio             NUMERIC NOT NULL DEFAULT 0,
    capm_alpha_annualized  NUMERIC NOT NULL DEFAULT 0,
    capm_beta              NUMERIC NOT NULL DEFAULT 1,
    p_hac                  NUMERIC NOT NULL DEFAULT 1,
    p_boot                 NUMERIC NOT NULL DEFAULT 1,
    p_seq                  NUMERIC NOT NULL DEFAULT 1,
    q_bh                   NUMERIC NOT NULL DEFAULT 1,
    p_holm                 NUMERIC NOT NULL DEFAULT 1,
    cohort_size            INTEGER NOT NULL DEFAULT 0,
    is_decaying            BOOLEAN NOT NULL DEFAULT FALSE,
    cusum_z                NUMERIC NOT NULL DEFAULT 0,
    rolling_60d_excess_pct NUMERIC NOT NULL DEFAULT 0,
    up_day_excess_bps      NUMERIC NOT NULL DEFAULT 0,
    down_day_excess_bps    NUMERIC NOT NULL DEFAULT 0,
    alpaca_match_pct       NUMERIC NOT NULL DEFAULT 0,
    auditor_passed         BOOLEAN NOT NULL DEFAULT TRUE,
    auditor_checked_at     TIMESTAMPTZ
);

COMMENT ON TABLE public.portfolio_trust_audits IS
    'Daily live SPY significance, CUSUM decay, and Alpaca receipt coverage per portfolio; written only by the engine.';

CREATE INDEX IF NOT EXISTS idx_portfolio_trust_audits_verdict
    ON public.portfolio_trust_audits (verdict, as_of_date DESC);

ALTER TABLE public.portfolio_trust_audits ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS portfolio_trust_audits_public_read ON public.portfolio_trust_audits;
CREATE POLICY portfolio_trust_audits_public_read
    ON public.portfolio_trust_audits FOR SELECT
    TO anon, authenticated
    USING (true);

DROP POLICY IF EXISTS portfolio_trust_audits_service_write ON public.portfolio_trust_audits;
CREATE POLICY portfolio_trust_audits_service_write
    ON public.portfolio_trust_audits FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

GRANT SELECT ON public.portfolio_trust_audits TO anon, authenticated;
GRANT ALL ON public.portfolio_trust_audits TO service_role;

NOTIFY pgrst, 'reload schema';
