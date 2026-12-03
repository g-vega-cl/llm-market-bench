-- Max Pain audit trail: what the sys-max-pain strategy computed on every tick and
-- which open-interest chain produced it.
--
-- `max_pain_chains` holds one immutable row per (ticker, expiration) — the compact
-- OI-by-strike map the strike was derived from, so the strike can be re-derived and
-- checked after the fact. `max_pain_snapshots` is the append-only decision log: one
-- per ticker per tick, with the spot, the discount, the guard that fired and the
-- Jev verdict. Rows are ET-dated; `tick_key` is the ET second so an immediate retry of
-- the same tick is idempotent.

CREATE TABLE IF NOT EXISTS public.max_pain_chains (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticker              TEXT NOT NULL,
    expiration          DATE NOT NULL,
    strike              NUMERIC(12, 4) NOT NULL,
    open_interest_date  DATE,
    n_strikes           SMALLINT NOT NULL,
    n_contracts         SMALLINT NOT NULL,
    source              TEXT NOT NULL DEFAULT 'alpaca_open_interest',
    oi_by_strike        JSONB NOT NULL,
    captured_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (ticker, expiration)
);

COMMENT ON TABLE public.max_pain_chains IS
    'Immutable per-expiry Max Pain input: the OI-by-strike map and the strike it produced. '
    'oi_by_strike is {"<strike>": {"c": <call_oi>, "p": <put_oi>}} over strikes with OI > 0.';
COMMENT ON COLUMN public.max_pain_chains.oi_by_strike IS
    'Feed back through calculate_max_pain to reproduce `strike` exactly.';

CREATE TABLE IF NOT EXISTS public.max_pain_snapshots (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    portfolio_id      UUID NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
    session_date      DATE NOT NULL,
    tick_key          TEXT NOT NULL,
    captured_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    ticker            TEXT NOT NULL,
    phase             TEXT NOT NULL CHECK (phase IN ('screen', 'hold')),
    outcome           TEXT NOT NULL CHECK (
        outcome IN (
            'entered', 'entry_failed', 'skip_no_order', 'skip_discount', 'skip_not_0dte',
            'skip_no_chain', 'skip_no_strike', 'skip_no_spot', 'skip_already_entered',
            'skip_jev', 'holding_keep', 'holding_exit'
        )
    ),
    skip_reason       TEXT,
    expiration        DATE,
    strike            NUMERIC(12, 4),
    spot              NUMERIC(12, 4),
    discount_pct      NUMERIC(7, 4),
    oi_date           DATE,
    oi_age_days       SMALLINT,
    n_strikes         SMALLINT,
    n_contracts       SMALLINT,
    put_call_oi_ratio NUMERIC(10, 4),
    source            TEXT,
    jev_choice        TEXT,
    jev_confidence    NUMERIC(5, 2),
    should_exit       BOOLEAN,
    exit_reason       TEXT,
    entry_price       NUMERIC(12, 4),
    trade_id          UUID REFERENCES public.trades(id) ON DELETE SET NULL,
    UNIQUE (portfolio_id, ticker, phase, tick_key)
);

COMMENT ON TABLE public.max_pain_snapshots IS
    'Append-only Max Pain decision log: one row per ticker per tick. `outcome` names the '
    'guard that fired or the action taken; `tick_key` is the ET second, so an immediate '
    'retry of the same tick cannot duplicate.';

CREATE INDEX IF NOT EXISTS idx_max_pain_snapshots_portfolio_day
    ON public.max_pain_snapshots (portfolio_id, session_date, captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_max_pain_snapshots_ticker_day
    ON public.max_pain_snapshots (ticker, session_date);

ALTER TABLE public.max_pain_chains ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.max_pain_snapshots ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS max_pain_chains_public_read ON public.max_pain_chains;
CREATE POLICY max_pain_chains_public_read
    ON public.max_pain_chains FOR SELECT
    USING (true);

DROP POLICY IF EXISTS max_pain_snapshots_public_read ON public.max_pain_snapshots;
CREATE POLICY max_pain_snapshots_public_read
    ON public.max_pain_snapshots FOR SELECT
    USING (true);

-- No INSERT/UPDATE/DELETE policy: only the service role (bypassrls) writes here.
GRANT SELECT ON public.max_pain_chains TO anon, authenticated;
GRANT SELECT ON public.max_pain_snapshots TO anon, authenticated;

-- The engine connects through PostgREST as `service_role`, not as the table owner, and a
-- freshly created table grants that role nothing: without this, every upsert fails 42501
-- and the best-effort writer swallows it, leaving the audit trail silently empty. This is
-- the same omission that made `order_attestations` read-only until 20261202120000.
-- The writer upserts with return=representation, so SELECT is required for writes too.
GRANT SELECT, INSERT, UPDATE ON public.max_pain_chains TO service_role;
GRANT SELECT, INSERT, UPDATE ON public.max_pain_snapshots TO service_role;

NOTIFY pgrst, 'reload schema';
