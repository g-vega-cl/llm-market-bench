-- Stamping a trade from its receipt can move it between states the old graph forbade:
-- a retry that fills turns EXPIRED into FILLED, and a leg written as NO_MIRROR before
-- the in-session sweep attests it jumps straight to FILLED when the receipt already
-- exists. 2026-12-02 the worker logged
--   "Invalid alpaca_status transition from NO_MIRROR to FILLED"
-- for 2 trades, and the same block hit every EXPIRED row whose retry had filled.
--
-- The graph is now "receipt-driven": any non-terminal state may advance to any state a
-- receipt can report, and FILLED / BACKFILLED / DISABLED stay terminal.

CREATE OR REPLACE FUNCTION public.enforce_trades_alpaca_status_transition()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.alpaca_status IS NOT DISTINCT FROM NEW.alpaca_status THEN
        RETURN NEW;
    END IF;

    IF current_setting('app.allow_alpaca_status_override', true) = 'true' THEN
        RETURN NEW;
    END IF;

    IF OLD.alpaca_status IS NULL THEN
        RETURN NEW;
    END IF;

    -- Terminal: once filled, the trade's evidence is settled; BACKFILLED and DISABLED
    -- are provenance markers that must never be overwritten.
    IF OLD.alpaca_status IN ('FILLED', 'BACKFILLED', 'DISABLED') THEN
        RAISE EXCEPTION 'Invalid alpaca_status transition from % to % for trade %',
            OLD.alpaca_status, COALESCE(NEW.alpaca_status, '<NULL>'), OLD.id
            USING ERRCODE = 'check_violation';
    END IF;

    -- Receipt-driven advance: PENDING_OPEN -> SUBMITTED -> FILLED|REJECTED|CANCELED|EXPIRED,
    -- and NO_MIRROR -> anything a receipt reports, because every lane attests now.
    IF NEW.alpaca_status IN (
        'PENDING_OPEN', 'SUBMITTED', 'FILLED', 'CANCELED', 'EXPIRED', 'REJECTED', 'ERROR', 'NO_MIRROR'
    ) THEN
        RETURN NEW;
    END IF;

    RAISE EXCEPTION 'Invalid alpaca_status transition from % to % for trade %',
        COALESCE(OLD.alpaca_status, '<NULL>'),
        COALESCE(NEW.alpaca_status, '<NULL>'),
        OLD.id
        USING ERRCODE = 'check_violation';
END;
$$;

NOTIFY pgrst, 'reload schema';
