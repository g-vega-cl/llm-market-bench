-- 20261205140000_trade_broadcast_send_intent.sql
--
-- Closes the duplicate window that no provider idempotency key can close.
--
-- Neither transport accepts a key (Discord Execute Webhook takes only wait / thread_id
-- and the body has no nonce; Telegram sendMessage has no idempotency field), so the
-- guarantee has to be built on our side of the wire. The marker below is set in one
-- statement immediately before the HTTP call:
--
--   * lease expires, send_started_at IS NULL  -> the message never left this process
--                                               (or was refused), safe to retry
--   * lease expires, send_started_at NOT NULL -> the provider may have accepted it;
--                                               fail it as "delivery unknown" instead
--                                               of posting the same trade twice
--
-- Cost of this choice, stated plainly: a crash between the marker and connect loses
-- one message (sub-100 ms window, because the marker is written after the pacer wait).
-- A duplicate is unrecoverable and contradicts the ledger in public; a loss is a
-- visible gap that a human can repost.
--
-- No new table is created, so apps/engine/tests/test_migration_grants.py is unaffected.
-- Do not write the phrase "CREATE TABLE" in this file: the gate regexes comments too.

-- Metadata-only on PG 15 (nullable, no default); short lock because the enqueue
-- trigger inserts into this table inside every trade transaction.
SET lock_timeout = '3s';
ALTER TABLE public.trade_broadcasts ADD COLUMN IF NOT EXISTS send_started_at timestamptz;
RESET lock_timeout;

-- ---------------------------------------------------------------------------
-- 1. Intent marker: all-or-nothing across the rendered message. A partial mark
--    is worse than none -- it would let a second sender post a message that
--    contains a leg the first sender is about to post.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.mark_trade_broadcast_sending(
    p_ids     uuid[],
    p_channel text
)
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $fn$
DECLARE
    v_n integer;
    v_expected integer := COALESCE(cardinality(p_ids), 0);
BEGIN
    IF v_expected = 0 THEN
        RETURN 0;
    END IF;

    BEGIN
        UPDATE public.trade_broadcasts
           SET send_started_at = now()
         WHERE id = ANY (p_ids)
           AND channel = p_channel
           AND status = 'sending'
           AND send_started_at IS NULL;

        GET DIAGNOSTICS v_n = ROW_COUNT;

        IF v_n <> v_expected THEN
            -- Rolls back this subtransaction: a partial mark would be unsound.
            RAISE EXCEPTION 'mark_sending: % of % rows eligible', v_n, v_expected
                USING ERRCODE = 'P0001';
        END IF;

        RETURN v_n;
    EXCEPTION WHEN SQLSTATE 'P0001' THEN
        RETURN 0;
    END;
END;
$fn$;

-- ---------------------------------------------------------------------------
-- 2. Release: give back work this sender claimed but never marked. It must not
--    touch a marked row -- that row belongs to whichever sender marked it.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.release_trade_broadcasts(
    p_ids     uuid[],
    p_channel text
)
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $fn$
DECLARE
    v_n integer;
BEGIN
    WITH released AS (
        UPDATE public.trade_broadcasts
           SET status          = 'pending',
               claimed_at      = NULL,
               next_attempt_at = now(),
               error           = COALESCE(NULLIF(error, ''), 'released: earlier message failed')
         WHERE id = ANY (p_ids)
           AND channel = p_channel
           AND status = 'sending'
           AND send_started_at IS NULL
        RETURNING 1
    )
    SELECT count(*) INTO v_n FROM released;

    RETURN v_n;
END;
$fn$;

-- ---------------------------------------------------------------------------
-- 3. Retry / terminal writes must clear the marker, or the row can never be
--    claimed and marked again (verified: a 429 after a mark stranded the row).
-- ---------------------------------------------------------------------------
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
               send_started_at = NULL,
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
           SET status          = 'failed',
               claimed_at      = NULL,
               send_started_at = NULL,
               error           = left(COALESCE(p_error, 'delivery failed'), 200)
         WHERE id = ANY (p_ids)
           AND channel = p_channel
           AND status IN ('pending', 'sending', 'failed')
        RETURNING 1
    )
    SELECT count(*) INTO v_n FROM failed;

    RETURN v_n;
END;
$fn$;

-- ---------------------------------------------------------------------------
-- 4. Claim must never hand out a marked row again. The marker is the whole
--    point: re-claiming it is what produced the duplicate.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.claim_trade_broadcasts(
    p_channel       text,
    p_limit         integer DEFAULT 1,
    p_stale_seconds integer DEFAULT 90
)
RETURNS SETOF public.trade_broadcasts
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $fn$
DECLARE
    v_pid   uuid;
    v_taken integer := 0;
    v_batch uuid[];
    v_ids   uuid[] := '{}';
BEGIN
    IF p_channel NOT IN ('telegram', 'discord') THEN
        RAISE EXCEPTION 'claim_trade_broadcasts: unknown channel %', p_channel
            USING ERRCODE = '22023';
    END IF;

    FOR v_pid IN
        SELECT b.portfolio_id
          FROM public.trade_broadcasts b
         WHERE b.channel = p_channel
           AND b.send_started_at IS NULL
           AND (b.status = 'pending'
                OR (b.status = 'sending'
                    AND b.claimed_at < now() - make_interval(secs => p_stale_seconds)))
           AND (b.next_attempt_at IS NULL OR b.next_attempt_at <= now())
           AND b.send_attempts < 5
           AND b.deliver_by > now()
         GROUP BY b.portfolio_id
         ORDER BY min(b.created_at)
    LOOP
        EXIT WHEN v_taken >= p_limit;

        IF NOT pg_try_advisory_xact_lock(hashtextextended(v_pid::text, 0)) THEN
            CONTINUE;
        END IF;

        v_taken := v_taken + 1;
        v_batch := NULL;

        WITH picked AS (
            SELECT b.id
              FROM public.trade_broadcasts b
             WHERE b.portfolio_id = v_pid
               AND b.channel = p_channel
               AND b.send_started_at IS NULL
               AND (b.status = 'pending'
                    OR (b.status = 'sending'
                        AND b.claimed_at < now() - make_interval(secs => p_stale_seconds)))
               AND (b.next_attempt_at IS NULL OR b.next_attempt_at <= now())
               AND b.send_attempts < 5
               AND b.deliver_by > now()
             ORDER BY b.created_at, b.id
             FOR UPDATE SKIP LOCKED
        ), claimed AS (
            UPDATE public.trade_broadcasts b
               SET status      = 'sending',
                   claim_count = b.claim_count + 1,
                   claimed_at  = now()
              FROM picked
             WHERE b.id = picked.id
            RETURNING b.id
        )
        SELECT array_agg(id) INTO v_batch FROM claimed;

        v_ids := v_ids || COALESCE(v_batch, '{}'::uuid[]);
    END LOOP;

    RETURN QUERY
        SELECT * FROM public.trade_broadcasts
         WHERE id = ANY (v_ids)
         ORDER BY created_at, id;
END;
$fn$;

-- ---------------------------------------------------------------------------
-- 5. Sweep: the "delivery unknown" arm is a top-level OR, NOT gated on
--    deliver_by -- otherwise a marked row hides for six hours. Same lease value
--    as the claim (90 s) so the claimer and the reaper agree on when a row is dead.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.expire_trade_broadcasts()
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $fn$
DECLARE
    v_n integer;
    v_unknown integer;
BEGIN
    WITH expired AS (
        UPDATE public.trade_broadcasts
           SET status = 'failed',
               error  = COALESCE(NULLIF(error, ''), 'delivery deadline exceeded')
         WHERE status IN ('pending', 'sending')
           AND (deliver_by <= now() OR send_attempts >= 5)
        RETURNING 1
    )
    SELECT count(*) INTO v_n FROM expired;

    WITH unknown AS (
        UPDATE public.trade_broadcasts
           SET status          = 'failed',
               error           = 'delivery unknown: not re-sent',
               send_started_at = NULL
         WHERE status = 'sending'
           AND send_started_at IS NOT NULL
           AND claimed_at < now() - interval '90 seconds'
        RETURNING 1
    )
    SELECT count(*) INTO v_unknown FROM unknown;

    RETURN v_n + v_unknown;
END;
$fn$;

REVOKE ALL ON FUNCTION public.mark_trade_broadcast_sending(uuid[], text)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.mark_trade_broadcast_sending(uuid[], text)
    TO service_role;

REVOKE ALL ON FUNCTION public.release_trade_broadcasts(uuid[], text)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.release_trade_broadcasts(uuid[], text)
    TO service_role;

-- The replaced functions keep their existing grants; re-issued here so a fresh
-- database created from all migrations in order is identical to the live one.
REVOKE ALL ON FUNCTION public.claim_trade_broadcasts(text, integer, integer)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.claim_trade_broadcasts(text, integer, integer)
    TO service_role;

REVOKE ALL ON FUNCTION public.expire_trade_broadcasts() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.expire_trade_broadcasts() TO service_role;

REVOKE ALL ON FUNCTION public.mark_trade_broadcast_attempt(uuid[], text, integer, text, boolean)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.mark_trade_broadcast_attempt(uuid[], text, integer, text, boolean)
    TO service_role;

REVOKE ALL ON FUNCTION public.mark_trade_broadcast_failed(uuid[], text, text)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.mark_trade_broadcast_failed(uuid[], text, text)
    TO service_role;

NOTIFY pgrst, 'reload schema';
