-- ============================================================================
-- Migration: 20261215201000_portfolio_positions_nonnegative.sql
-- Route A invariant: `portfolio_positions` holds LONG legs only (quantity >= 0);
-- every SHORT leg is an open `signal = 'SHORT'` row in `trades` whose P&L is
-- added by the valuation paths (`mtm_loop`, `update_prices`, `pipeline/stages`,
-- system-shorts tasks). Negative position rows written by the uncommitted
-- short-tracking work are duplicates of those ledger legs; remove them and
-- enforce the invariant.
-- ============================================================================

BEGIN;

DELETE FROM public.portfolio_positions WHERE quantity < 0;

ALTER TABLE public.portfolio_positions DROP CONSTRAINT IF EXISTS quantity_not_negative;
ALTER TABLE public.portfolio_positions
    ADD CONSTRAINT quantity_not_negative CHECK (quantity >= 0);

COMMENT ON COLUMN public.portfolio_positions.quantity IS
    'Long position quantity; SHORT legs live in trades as signal = SHORT with realized_pnl IS NULL';

NOTIFY pgrst, 'reload schema';

COMMIT;
