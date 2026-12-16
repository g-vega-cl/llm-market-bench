-- ============================================================================
-- Migration: 20261215202000_trust_all_time_match.sql
-- The trust audit's `alpaca_match_pct` is measured since ATTESTATION_INCEPTION
-- (2026-12-14, the deploy that made every writer mirror inline). A portfolio's
-- displayed return is since inception, so the UI must also show the all-time
-- receipt coverage; store it on the audit row.
-- ============================================================================

BEGIN;

ALTER TABLE public.portfolio_trust_audits
    ADD COLUMN IF NOT EXISTS alpaca_all_time_match_pct NUMERIC NOT NULL DEFAULT 0;

COMMENT ON COLUMN public.portfolio_trust_audits.alpaca_all_time_match_pct IS
    'Share of all trades (since inception) linked to a FILLED order_attestations row; compare with the since-window alpaca_match_pct.';

NOTIFY pgrst, 'reload schema';

COMMIT;
