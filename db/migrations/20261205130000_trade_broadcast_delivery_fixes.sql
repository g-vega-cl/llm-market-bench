-- 20261205130000_trade_broadcast_delivery_fixes.sql
--
-- Fixes found by post-deploy verification of 20261205120000_create_trade_broadcast_outbox.sql.
-- Applied 2026-12-05. Idempotent: CREATE OR REPLACE + explicit grants.
--
-- 1. mark_trade_broadcast_sent / _attempt must not resurrect a row the cancel trigger
--    already set to 'canceled'. Verified defect: a deleted trade could still be posted.
-- 2. A 429/5xx retry with p_delay_ms = 0 set next_attempt_at = now(), so the row was
--    immediately re-claimable in the same pass and the sibling rows of the message were
--    left 'sending'. Give the delay a floor of 1 ms.
-- 3. A permanent 4xx and an ambiguous timeout need a terminal write, not another retry:
--    send_attempts alone cannot end the row (429 never charges it).

CREATE OR REPLACE FUNCTION public.mark_trade_broadcast_sent(
    p_ids        uuid[],
    p_channel    text,
    p_message_id text
)
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $fn$
DECLARE
    v_n integer;
BEGIN
    WITH done AS (
        UPDATE public.trade_broadcasts
           SET status              = 'sent',
               sent_at             = now(),
               provider_message_id = p_message_id,
               claimed_at          = NULL,
               error               = NULL
         WHERE id = ANY (p_ids)
           AND channel = p_channel
           AND status <> 'sent'
           AND status <> 'canceled'
        RETURNING 1
    )
    SELECT count(*) INTO v_n FROM done;

    RETURN v_n;
END;
$fn$;

CREATE OR REPLACE FUNCTION public.mark_trade_broadcast_attempt(
    p_ids        uuid[],
    p_channel    text,
    p_delay_ms   integer DEFAULT 0,
    p_error      text DEFAULT NULL,
    p_charge     boolean DEFAULT true
)
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $fn$
DECLARE
    v_n integer;
BEGIN
    WITH bumped AS (
        UPDATE public.trade_broadcasts
           SET send_attempts   = send_attempts + CASE WHEN p_charge THEN 1 ELSE 0 END,
               status          = 'pending',
               claimed_at      = NULL,
               next_attempt_at = now() + make_interval(secs => GREATEST(p_delay_ms, 1) / 1000.0),
               error           = p_error
         WHERE id = ANY (p_ids)
           AND channel = p_channel
           AND status <> 'sent'
           AND status <> 'canceled'
        RETURNING 1
    )
    SELECT count(*) INTO v_n FROM bumped;

    RETURN v_n;
END;
$fn$;

-- Terminal write for a permanent rejection (4xx that is not 429) and for an
-- ambiguous timeout, where re-sending would duplicate rather than repair.
CREATE OR REPLACE FUNCTION public.mark_trade_broadcast_failed(
    p_ids     uuid[],
    p_channel text,
    p_error   text
)
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $fn$
DECLARE
    v_n integer;
BEGIN
    WITH failed AS (
        UPDATE public.trade_broadcasts
           SET status     = 'failed',
               claimed_at = NULL,
               error      = left(COALESCE(p_error, 'delivery failed'), 200)
         WHERE id = ANY (p_ids)
           AND channel = p_channel
           AND status IN ('pending', 'sending', 'failed')
        RETURNING 1
    )
    SELECT count(*) INTO v_n FROM failed;

    RETURN v_n;
END;
$fn$;

REVOKE ALL ON FUNCTION public.mark_trade_broadcast_sent(uuid[], text, text)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.mark_trade_broadcast_sent(uuid[], text, text)
    TO service_role;

REVOKE ALL ON FUNCTION public.mark_trade_broadcast_attempt(uuid[], text, integer, text, boolean)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.mark_trade_broadcast_attempt(uuid[], text, integer, text, boolean)
    TO service_role;

REVOKE ALL ON FUNCTION public.mark_trade_broadcast_failed(uuid[], text, text)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.mark_trade_broadcast_failed(uuid[], text, text)
    TO service_role;

NOTIFY pgrst, 'reload schema';
