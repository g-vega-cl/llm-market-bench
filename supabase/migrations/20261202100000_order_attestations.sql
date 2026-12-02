-- Receipt-book attestation: one venue order per live ledger trade, plus the
-- queue columns that make a live slot retryable exactly once.
--
-- The trades ledger keeps the real quantity. `order_attestations` records what the
-- venue actually has: a 1-share order per trade (`kind='trade'`) and one flattening
-- order per non-zero venue position per session (`kind='flatten'`, trade_id NULL).

CREATE TABLE IF NOT EXISTS public.order_attestations (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trade_id          UUID REFERENCES public.trades(id) ON DELETE SET NULL,
    client_order_id   TEXT NOT NULL UNIQUE,
    venue             TEXT NOT NULL DEFAULT 'alpaca',
    venue_account     TEXT,
    order_id          TEXT,
    activity_id       TEXT UNIQUE,
    symbol            TEXT NOT NULL,
    side              TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    ledger_signal     TEXT,
    attest_qty        INTEGER NOT NULL DEFAULT 1,
    filled_qty        NUMERIC,
    filled_price      NUMERIC,
    status            TEXT NOT NULL,
    kind              TEXT NOT NULL DEFAULT 'trade' CHECK (kind IN ('trade', 'flatten')),
    submitted_at      TIMESTAMPTZ,
    filled_at         TIMESTAMPTZ,
    refreshed_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    raw               JSONB
);

COMMENT ON TABLE public.order_attestations IS
    'Venue-side receipts: one row per Alpaca order the ledger claims to have sent. '
    'attest_qty is 1 by design; the traded size lives only in public.trades.';

CREATE INDEX IF NOT EXISTS idx_order_attestations_submitted
    ON public.order_attestations (submitted_at DESC);
CREATE INDEX IF NOT EXISTS idx_order_attestations_symbol
    ON public.order_attestations (symbol, submitted_at DESC);
CREATE INDEX IF NOT EXISTS idx_order_attestations_trade
    ON public.order_attestations (trade_id);

-- A receipt row without a venue order id is a submission that never landed; the
-- reconciler fills it in later, so order_id stays nullable on purpose.
ALTER TABLE public.order_attestations ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS order_attestations_public_read ON public.order_attestations;
CREATE POLICY order_attestations_public_read
    ON public.order_attestations FOR SELECT
    USING (true);

-- No INSERT/UPDATE/DELETE policy: only the service role (bypassrls) writes here.
GRANT SELECT ON public.order_attestations TO anon, authenticated;

-- ---------------------------------------------------------------------------
-- A live slot may be retried (attempt > 1) but must never run twice.
-- ---------------------------------------------------------------------------
ALTER TABLE public.recipe_execution_queue
    ADD COLUMN IF NOT EXISTS slot_key TEXT;
ALTER TABLE public.recipe_execution_queue
    ADD COLUMN IF NOT EXISTS attempt SMALLINT NOT NULL DEFAULT 1;

CREATE UNIQUE INDEX IF NOT EXISTS uq_recipe_live_slot
    ON public.recipe_execution_queue (recipe_id, slot_key)
    WHERE mode = 'live_turn' AND slot_key IS NOT NULL;

-- ---------------------------------------------------------------------------
-- Public read surface. PostgREST exposes these views, so an outside party hits
-- `GET /rest/v1/attestation_feed?day=gte.2026-12-01&day=lte.2026-12-02` and
-- `GET /rest/v1/attestation_coverage_daily?day=gte....` with no key of ours and no
-- server of theirs. `security_invoker` keeps the base tables' RLS in force.
-- ---------------------------------------------------------------------------

CREATE OR REPLACE VIEW public.attestation_feed
    WITH (security_invoker = true) AS
SELECT
    (submitted_at AT TIME ZONE 'UTC')::date AS day,
    trade_id,
    client_order_id,
    order_id,
    activity_id,
    symbol,
    side,
    status,
    kind,
    attest_qty,
    filled_qty,
    filled_price,
    submitted_at,
    filled_at,
    refreshed_at
FROM public.order_attestations;

COMMENT ON VIEW public.attestation_feed IS
    'Venue receipts, one row per order the ledger claims to have sent. attest_qty is 1 by design.';

GRANT SELECT ON public.attestation_feed TO anon, authenticated;

CREATE OR REPLACE VIEW public.attestation_coverage_daily
    WITH (security_invoker = true) AS
SELECT
    (executed_at AT TIME ZONE 'UTC')::date AS day,
    COUNT(*) AS trades,
    COUNT(*) FILTER (
        WHERE alpaca_status IN ('SUBMITTED', 'FILLED', 'REJECTED', 'CANCELED', 'EXPIRED')
    ) AS verified,
    COUNT(*) FILTER (WHERE alpaca_status = 'NO_MIRROR') AS not_sent,
    COUNT(*) FILTER (
        WHERE alpaca_status IS NULL
           OR alpaca_status NOT IN ('SUBMITTED', 'FILLED', 'REJECTED', 'CANCELED', 'EXPIRED', 'NO_MIRROR')
    ) AS unattested,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE alpaca_status IN ('SUBMITTED', 'FILLED', 'REJECTED', 'CANCELED', 'EXPIRED')
        ) / NULLIF(COUNT(*), 0),
        1
    ) AS verified_pct
FROM public.trades
GROUP BY 1
ORDER BY 1 DESC;

COMMENT ON VIEW public.attestation_coverage_daily IS
    'Per-session receipt coverage: how many ledger trades carry a venue order id.';

GRANT SELECT ON public.attestation_coverage_daily TO anon, authenticated;
