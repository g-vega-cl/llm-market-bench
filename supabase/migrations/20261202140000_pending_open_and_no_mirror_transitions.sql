-- Every lane now attests, so `NO_MIRROR` stops being terminal and a receipt that is
-- parked until the bell needs a state of its own. Both facts live in the state machine:
-- 2026-12-02 a NO_MIRROR trade could not be moved to SUBMITTED (the trigger raised) and
-- a parked receipt could not be recorded as SUBMITTED (the column check demands an order
-- id). `PENDING_OPEN` is the honest name for "receipt written, order not sent yet".

-- 1. Allow PENDING_OPEN on trades.
ALTER TABLE public.trades
    DROP CONSTRAINT IF EXISTS trades_alpaca_status_check;

ALTER TABLE public.trades
    ADD CONSTRAINT trades_alpaca_status_check
    CHECK (
        alpaca_status IS NULL
        OR alpaca_status IN (
            'PENDING_OPEN',
            'SUBMITTED',
            'FILLED',
            'CANCELED',
            'EXPIRED',
            'REJECTED',
            'ERROR',
            'BACKFILLED',
            'SKIPPED_NO_POSITION',
            'DISABLED',
            'NO_MIRROR'
        )
    ) NOT VALID;

ALTER TABLE public.trades
    VALIDATE CONSTRAINT trades_alpaca_status_check;

-- 2. Cross-column invariants: PENDING_OPEN by definition has no order yet.
ALTER TABLE public.trades
    DROP CONSTRAINT IF EXISTS trades_alpaca_columns_check;

ALTER TABLE public.trades
    ADD CONSTRAINT trades_alpaca_columns_check
    CHECK (
        (
            alpaca_status = 'PENDING_OPEN'
            AND alpaca_order_id IS NULL
        )
        OR (
            alpaca_status IN ('SUBMITTED', 'CANCELED', 'EXPIRED')
            AND alpaca_order_id IS NOT NULL
            AND alpaca_submitted_at IS NOT NULL
        )
        OR (
            alpaca_status = 'FILLED'
            AND alpaca_order_id IS NOT NULL
            AND alpaca_submitted_at IS NOT NULL
            AND alpaca_filled_at IS NOT NULL
        )
        OR (
            alpaca_status = 'REJECTED'
        )
        OR (
            (
                alpaca_status IS NULL
                OR alpaca_status IN ('ERROR', 'SKIPPED_NO_POSITION', 'DISABLED', 'BACKFILLED', 'NO_MIRROR')
            )
            AND alpaca_order_id IS NULL
        )
    ) NOT VALID;

ALTER TABLE public.trades
    VALIDATE CONSTRAINT trades_alpaca_columns_check;

-- 3. Transitions: NO_MIRROR is no longer a dead end, PENDING_OPEN is a real state.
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

    -- Every lane attests now: a leg written as NO_MIRROR is picked up by the
    -- worker's in-session sweep and gets a receipt of its own.
    IF OLD.alpaca_status = 'NO_MIRROR'
       AND NEW.alpaca_status IN ('PENDING_OPEN', 'SUBMITTED', 'REJECTED') THEN
        RETURN NEW;
    END IF;

    IF OLD.alpaca_status = 'PENDING_OPEN'
       AND NEW.alpaca_status IN ('SUBMITTED', 'REJECTED', 'EXPIRED', 'ERROR') THEN
        RETURN NEW;
    END IF;

    IF OLD.alpaca_status = 'ERROR' AND NEW.alpaca_status IN ('SUBMITTED', 'FILLED', 'CANCELED', 'EXPIRED', 'REJECTED') THEN
        RETURN NEW;
    END IF;

    IF OLD.alpaca_status = 'SUBMITTED' AND NEW.alpaca_status IN ('FILLED', 'CANCELED', 'EXPIRED', 'REJECTED') THEN
        RETURN NEW;
    END IF;

    RAISE EXCEPTION 'Invalid alpaca_status transition from % to % for trade %',
        COALESCE(OLD.alpaca_status, '<NULL>'),
        COALESCE(NEW.alpaca_status, '<NULL>'),
        OLD.id
        USING ERRCODE = 'check_violation';
END;
$$;

-- 4. Coverage: a parked receipt is neither verified nor missing; name it.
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
           OR alpaca_status NOT IN (
               'PENDING_OPEN', 'SUBMITTED', 'FILLED', 'REJECTED', 'CANCELED', 'EXPIRED', 'NO_MIRROR'
           )
    ) AS unattested,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE alpaca_status IN ('SUBMITTED', 'FILLED', 'REJECTED', 'CANCELED', 'EXPIRED')
        ) / NULLIF(COUNT(*), 0),
        2
    ) AS verified_pct,
    COUNT(*) FILTER (WHERE alpaca_status = 'PENDING_OPEN') AS pending_venue
FROM public.trades
GROUP BY 1;

NOTIFY pgrst, 'reload schema';
