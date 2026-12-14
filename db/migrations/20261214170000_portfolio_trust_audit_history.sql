-- Materialized daily point-in-time SPY trust audit snapshots for the homepage
-- 90-day live Top-5 Trustworthy arena. Written exclusively by apps/engine;
-- public SELECT is granted for PostgREST/web presentation reads.

CREATE TABLE IF NOT EXISTS public.portfolio_trust_audit_history (
    session_date      DATE NOT NULL,
    portfolio_id      UUID NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
    trust_rank        INTEGER NOT NULL CHECK (trust_rank >= 1),
    verdict           TEXT NOT NULL CHECK (verdict IN ('PROMOTED', 'DECAYING', 'COLLECTING DATA', 'NO EDGE')),
    live_days         INTEGER NOT NULL DEFAULT 0,
    days_needed       INTEGER,
    total_trades      INTEGER NOT NULL DEFAULT 0,
    excess_return_pct NUMERIC NOT NULL DEFAULT 0,
    p_seq             NUMERIC NOT NULL DEFAULT 1,
    q_bh              NUMERIC NOT NULL DEFAULT 1,
    alpaca_match_pct  NUMERIC NOT NULL DEFAULT 0,
    computed_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (session_date, portfolio_id)
);

COMMENT ON TABLE public.portfolio_trust_audit_history IS
    'Point-in-time daily SPY significance and canonical trust rank per portfolio for the 90D live arena.';

CREATE INDEX IF NOT EXISTS idx_portfolio_trust_audit_history_session_rank
    ON public.portfolio_trust_audit_history (session_date DESC, trust_rank ASC);

CREATE INDEX IF NOT EXISTS idx_portfolio_trust_audit_history_portfolio_session
    ON public.portfolio_trust_audit_history (portfolio_id, session_date DESC);

ALTER TABLE public.portfolio_trust_audit_history ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Allow public read access on portfolio_trust_audit_history"
    ON public.portfolio_trust_audit_history;
CREATE POLICY "Allow public read access on portfolio_trust_audit_history"
    ON public.portfolio_trust_audit_history
    FOR SELECT
    TO anon, authenticated
    USING (true);

DROP POLICY IF EXISTS "Allow service role full access on portfolio_trust_audit_history"
    ON public.portfolio_trust_audit_history;
CREATE POLICY "Allow service role full access on portfolio_trust_audit_history"
    ON public.portfolio_trust_audit_history
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

GRANT SELECT ON public.portfolio_trust_audit_history TO anon, authenticated;
GRANT ALL ON public.portfolio_trust_audit_history TO service_role;
