-- ============================================================================
-- Migration: 20261203180000_atomic_builder_enqueue.sql
-- Description: Move /build compile admission (single-flight, burst window, guest
--              metering and the queue insert) into one transaction. Previously the
--              web layer charged a guest compile, then checked the in-flight and
--              burst windows, then inserted: a refused submit still spent one of
--              the guest's ten daily compiles, and a lost insert race (23505 from
--              idx_recipe_one_pending_compile_per_user) charged without queueing
--              anything. Charging in the same statement sequence as the insert
--              means a refusal charges nothing, and a lost race rolls the charge
--              back with the failed insert.
-- ============================================================================

BEGIN;

CREATE OR REPLACE FUNCTION public.enqueue_builder_compile(
    p_user_id UUID,
    p_is_guest BOOLEAN,
    p_provider TEXT,
    p_model TEXT,
    p_payload JSONB,
    p_guest_limit INTEGER,
    p_burst_limit INTEGER,
    p_burst_window_ms INTEGER
) RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_job_id UUID;
    v_compiles INTEGER;
    v_recent INTEGER;
BEGIN
    -- Cheap refusals first, so nothing is ever charged for a request that will not
    -- be admitted. The unique index is the real lock; this check exists to answer
    -- with the honest single-flight copy instead of a duplicate-key error.
    IF EXISTS (
        SELECT 1
          FROM public.recipe_execution_queue
         WHERE user_id = p_user_id
           AND mode = 'compile'
           AND status IN ('pending', 'processing')
    ) THEN
        RAISE EXCEPTION 'builder_refused: single_flight' USING ERRCODE = 'P0001';
    END IF;

    SELECT COUNT(*) INTO v_recent
      FROM public.recipe_execution_queue
     WHERE user_id = p_user_id
       AND mode = 'compile'
       AND created_at >= NOW() - make_interval(secs => p_burst_window_ms::DOUBLE PRECISION / 1000);
    IF v_recent >= p_burst_limit THEN
        RAISE EXCEPTION 'builder_refused: burst' USING ERRCODE = 'P0001';
    END IF;

    -- One statement spends and checks the ceiling, so two concurrent submits cannot
    -- both read the same count and both spend it.
    IF p_is_guest THEN
        -- The day key is UTC on both sides: chat-server.ts writes the same row with
        -- `toISOString().slice(0, 10)`, so a database session in another time zone must not
        -- split one UTC day across two rows and hand out a second full allowance.
        INSERT INTO public.guest_daily_usage AS g (guest_id, usage_day, compiles, updated_at)
        VALUES (p_user_id, (NOW() AT TIME ZONE 'UTC')::date, 1, NOW())
        ON CONFLICT (guest_id, usage_day) DO UPDATE
           SET compiles = g.compiles + 1,
               updated_at = NOW()
         WHERE g.compiles < p_guest_limit
        RETURNING compiles INTO v_compiles;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'builder_refused: guest_limit' USING ERRCODE = 'P0001';
        END IF;
    END IF;

    INSERT INTO public.recipe_execution_queue
        (recipe_id, user_id, mode, priority, provider, model, payload_json)
    VALUES
        (NULL, p_user_id, 'compile', 10, p_provider, p_model, p_payload)
    ON CONFLICT (user_id) WHERE (mode = 'compile' AND status IN ('pending', 'processing'))
    DO NOTHING
    RETURNING id INTO v_job_id;

    -- Lost the single-flight race. Raising aborts this call, so the guest charge above rolls
    -- back with it and a losing submit costs nothing. Only the single-flight index is named
    -- here: any other unique violation still surfaces as itself instead of masquerading as
    -- "a compile is in flight" (which is what a blanket WHEN unique_violation handler did).
    IF v_job_id IS NULL THEN
        RAISE EXCEPTION 'builder_refused: single_flight' USING ERRCODE = 'P0001';
    END IF;

    RETURN v_job_id;
END;
$$;

COMMENT ON FUNCTION public.enqueue_builder_compile(
    UUID, BOOLEAN, TEXT, TEXT, JSONB, INTEGER, INTEGER, INTEGER
) IS
    'Admits one /build compile atomically: single-flight, burst window, guest metering and the queue insert either all succeed or none of them are spent.';

REVOKE ALL ON FUNCTION public.enqueue_builder_compile(
    UUID, BOOLEAN, TEXT, TEXT, JSONB, INTEGER, INTEGER, INTEGER
) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.enqueue_builder_compile(
    UUID, BOOLEAN, TEXT, TEXT, JSONB, INTEGER, INTEGER, INTEGER
) TO service_role;

COMMIT;

-- PostgREST caches the function list; ask it to reload. The MiniPC replica does not
-- receive this NOTIFY — redeploy after applying, then probe the RPC live.
NOTIFY pgrst, 'reload schema';
