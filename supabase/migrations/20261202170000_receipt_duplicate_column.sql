-- `status` cannot carry "this row is a second fill for the same trade": the venue
-- reconciler upserts the real status (FILLED) on every 300 s pass, from two workers, so
-- the mark survived seconds. 2026-12-02: 11 rows were marked DUPLICATE and the table
-- held 0 five minutes later.
--
-- Duplicates get their own column, which the reconciler never writes. The receipt stays
-- exactly what Alpaca said; `duplicate_of` names the canonical receipt for the trade.

ALTER TABLE public.order_attestations
    ADD COLUMN IF NOT EXISTS duplicate_of TEXT;

COMMENT ON COLUMN public.order_attestations.duplicate_of IS
    'client_order_id of the canonical receipt for this trade when this row is a second '
    'fill (a retry that fired twice). NULL for the row that speaks for the trade.';

CREATE INDEX IF NOT EXISTS order_attestations_duplicate_idx
    ON public.order_attestations (trade_id)
    WHERE duplicate_of IS NOT NULL;

-- Append (never reorder) so CREATE OR REPLACE VIEW stays legal.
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
    refreshed_at,
    duplicate_of
FROM public.order_attestations;

NOTIFY pgrst, 'reload schema';
