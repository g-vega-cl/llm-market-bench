-- Contract tests for public.enqueue_builder_compile (the /build compile admission).
-- Every block raises on failure; the runner passes only on a clean exit.

\set ON_ERROR_STOP on
SET client_min_messages = notice;

-- Shape anything the stub schema did not cover, and relax the pre-compile-lane
-- NOT NULL the real database dropped in 20261122150000_recipe_compile_queue.sql.
CREATE TABLE IF NOT EXISTS public.guest_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid()
);
CREATE TABLE IF NOT EXISTS public.guest_daily_usage (
    guest_id      UUID NOT NULL REFERENCES public.guest_sessions(id) ON DELETE CASCADE,
    usage_day     DATE NOT NULL,
    chat_messages INTEGER NOT NULL DEFAULT 0,
    compiles      INTEGER NOT NULL DEFAULT 0,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guest_id, usage_day)
);
ALTER TABLE public.recipe_execution_queue ALTER COLUMN recipe_id DROP NOT NULL;
-- The stub schema predates the compile lane: add the columns the lane writes so this
-- file runs behind 000_stub_schema.sql, not only on a production-shaped copy.
ALTER TABLE public.recipe_execution_queue
    ADD COLUMN IF NOT EXISTS priority INTEGER NOT NULL DEFAULT 10,
    ADD COLUMN IF NOT EXISTS provider TEXT NOT NULL DEFAULT 'auto-strata',
    ADD COLUMN IF NOT EXISTS model TEXT NOT NULL DEFAULT 'strata',
    ADD COLUMN IF NOT EXISTS payload_json JSONB;
CREATE UNIQUE INDEX IF NOT EXISTS idx_recipe_one_pending_compile_per_user
    ON public.recipe_execution_queue (user_id)
    WHERE mode = 'compile' AND status IN ('pending', 'processing');

-- 1. Admission inserts one pending compile row and returns its id -----------------
DO $$
DECLARE
    v_user UUID := '11111111-1111-1111-1111-111111111111';
    v_job UUID;
    v_row RECORD;
BEGIN
    DELETE FROM public.recipe_execution_queue;
    DELETE FROM public.guest_daily_usage;
    DELETE FROM public.guest_sessions;

    v_job := public.enqueue_builder_compile(
        v_user, FALSE, 'auto-go', 'auto-go', '{"max_tokens": 900}'::jsonb, 10, 5, 300000);

    SELECT * INTO v_row FROM public.recipe_execution_queue WHERE id = v_job;
    IF v_row IS NULL THEN
        RAISE EXCEPTION 'admission inserts a row';
    END IF;
    IF v_row.mode <> 'compile' OR v_row.status <> 'pending' OR v_row.priority <> 10 THEN
        RAISE EXCEPTION 'admission row shape: mode=% status=% priority=%',
            v_row.mode, v_row.status, v_row.priority;
    END IF;
    IF v_row.provider <> 'auto-go' OR v_row.model <> 'auto-go' THEN
        RAISE EXCEPTION 'admission keeps the caller lane: provider=% model=%',
            v_row.provider, v_row.model;
    END IF;
    IF v_row.payload_json <> '{"max_tokens": 900}'::jsonb THEN
        RAISE EXCEPTION 'admission stores the payload verbatim: %', v_row.payload_json;
    END IF;
END $$;

-- 2. A second submit is refused and the refused call charges nothing --------------
DO $$
DECLARE
    v_guest UUID := '22222222-2222-2222-2222-222222222222';
    v_before INTEGER;
    v_after INTEGER;
    v_rows INTEGER;
    v_code TEXT;
BEGIN
    DELETE FROM public.recipe_execution_queue;
    DELETE FROM public.guest_daily_usage;
    DELETE FROM public.guest_sessions;
    INSERT INTO public.guest_sessions (id) VALUES (v_guest);

    PERFORM public.enqueue_builder_compile(
        v_guest, TRUE, 'free-llm-proxy', 'free-auto', '{}'::jsonb, 10, 5, 300000);
    SELECT compiles INTO v_before FROM public.guest_daily_usage WHERE guest_id = v_guest;

    BEGIN
        PERFORM public.enqueue_builder_compile(
            v_guest, TRUE, 'free-llm-proxy', 'free-auto', '{}'::jsonb, 10, 5, 300000);
        RAISE EXCEPTION 'a second submit should have been refused';
    EXCEPTION
        WHEN SQLSTATE 'P0001' THEN
            GET STACKED DIAGNOSTICS v_code = MESSAGE_TEXT;
    END;

    IF v_code IS DISTINCT FROM 'builder_refused: single_flight' THEN
        RAISE EXCEPTION 'second submit code: %', v_code;
    END IF;
    SELECT compiles INTO v_after FROM public.guest_daily_usage WHERE guest_id = v_guest;
    IF v_after <> v_before OR v_after <> 1 THEN
        RAISE EXCEPTION 'a refused submit charged the guest: before=% after=%', v_before, v_after;
    END IF;
    SELECT COUNT(*) INTO v_rows FROM public.recipe_execution_queue;
    IF v_rows <> 1 THEN
        RAISE EXCEPTION 'a refused submit queued a row: rows=%', v_rows;
    END IF;
END $$;

-- 3. Guest metering spends exactly the ceiling, then refuses ----------------------
DO $$
DECLARE
    v_guest UUID := '33333333-3333-3333-3333-333333333333';
    v_limit INTEGER := 3;
    v_job UUID;
    v_compiles INTEGER;
    v_code TEXT;
    i INTEGER;
BEGIN
    DELETE FROM public.recipe_execution_queue;
    DELETE FROM public.guest_daily_usage;
    DELETE FROM public.guest_sessions;
    INSERT INTO public.guest_sessions (id) VALUES (v_guest);

    FOR i IN 1..v_limit LOOP
        v_job := public.enqueue_builder_compile(
            v_guest, TRUE, 'free-llm-proxy', 'free-auto', '{}'::jsonb, v_limit, 100, 300000);
        UPDATE public.recipe_execution_queue SET status = 'completed' WHERE id = v_job;
    END LOOP;

    BEGIN
        PERFORM public.enqueue_builder_compile(
            v_guest, TRUE, 'free-llm-proxy', 'free-auto', '{}'::jsonb, v_limit, 100, 300000);
        RAISE EXCEPTION 'the ceiling submit should have been refused';
    EXCEPTION
        WHEN SQLSTATE 'P0001' THEN
            GET STACKED DIAGNOSTICS v_code = MESSAGE_TEXT;
    END;

    IF v_code IS DISTINCT FROM 'builder_refused: guest_limit' THEN
        RAISE EXCEPTION 'ceiling code: %', v_code;
    END IF;
    SELECT compiles INTO v_compiles FROM public.guest_daily_usage WHERE guest_id = v_guest;
    IF v_compiles <> v_limit THEN
        RAISE EXCEPTION 'metering spent beyond the ceiling: compiles=% limit=%', v_compiles, v_limit;
    END IF;
END $$;

-- 4. The burst window refuses a sixth submit inside five minutes ------------------
DO $$
DECLARE
    v_user UUID := '44444444-4444-4444-4444-444444444444';
    v_job UUID;
    v_code TEXT;
    i INTEGER;
BEGIN
    DELETE FROM public.recipe_execution_queue;

    FOR i IN 1..5 LOOP
        v_job := public.enqueue_builder_compile(
            v_user, FALSE, 'auto-go', 'auto-go', '{}'::jsonb, 10, 5, 300000);
        UPDATE public.recipe_execution_queue SET status = 'completed' WHERE id = v_job;
    END LOOP;

    BEGIN
        PERFORM public.enqueue_builder_compile(
            v_user, FALSE, 'auto-go', 'auto-go', '{}'::jsonb, 10, 5, 300000);
        RAISE EXCEPTION 'the burst submit should have been refused';
    EXCEPTION
        WHEN SQLSTATE 'P0001' THEN
            GET STACKED DIAGNOSTICS v_code = MESSAGE_TEXT;
    END;

    IF v_code IS DISTINCT FROM 'builder_refused: burst' THEN
        RAISE EXCEPTION 'burst code: %', v_code;
    END IF;
    IF (SELECT COUNT(*) FROM public.recipe_execution_queue WHERE user_id = v_user) <> 5 THEN
        RAISE EXCEPTION 'the burst refusal queued a row';
    END IF;
END $$;

-- 5. A cancelled row frees the lane for the next submit ---------------------------
DO $$
DECLARE
    v_user UUID := '55555555-5555-5555-5555-555555555555';
    v_job UUID;
    v_next UUID;
BEGIN
    DELETE FROM public.recipe_execution_queue;

    v_job := public.enqueue_builder_compile(
        v_user, FALSE, 'auto-go', 'auto-go', '{}'::jsonb, 10, 5, 300000);
    UPDATE public.recipe_execution_queue SET status = 'cancelled' WHERE id = v_job;
    v_next := public.enqueue_builder_compile(
        v_user, FALSE, 'auto-go', 'auto-go', '{}'::jsonb, 10, 5, 300000);

    IF v_next IS NULL OR v_next = v_job THEN
        RAISE EXCEPTION 'a cancelled row did not free the lane';
    END IF;
END $$;

-- 6. The day key is UTC regardless of the session time zone ----------------------
DO $$
DECLARE
    v_guests UUID[] := ARRAY[
        '66666666-6666-6666-6666-666666666666',
        '66666666-6666-6666-6666-666666666667'
    ];
    v_zones TEXT[] := ARRAY['Pacific/Kiritimati', 'Etc/GMT+12'];
    v_utc DATE := (NOW() AT TIME ZONE 'UTC')::DATE;
    v_guest UUID;
    v_day DATE;
    v_local DATE;
    v_differing INTEGER := 0;
    i INTEGER;
BEGIN
    DELETE FROM public.recipe_execution_queue;
    DELETE FROM public.guest_daily_usage;
    DELETE FROM public.guest_sessions;
    FOREACH v_guest IN ARRAY v_guests LOOP
        INSERT INTO public.guest_sessions (id) VALUES (v_guest);
    END LOOP;

    FOR i IN 1..2 LOOP
        PERFORM set_config('TimeZone', v_zones[i], true);
        -- With CURRENT_DATE the row would land on the local date; count the offsets where
        -- that differs from UTC so this block cannot pass vacuously.
        v_local := (NOW())::DATE;
        IF v_local <> v_utc THEN
            v_differing := v_differing + 1;
        END IF;
        PERFORM public.enqueue_builder_compile(
            v_guests[i], TRUE, 'free-llm-proxy', 'free-auto', '{}'::jsonb, 10, 5, 300000);
        SELECT usage_day INTO v_day FROM public.guest_daily_usage WHERE guest_id = v_guests[i];
        IF v_day IS DISTINCT FROM v_utc THEN
            RAISE EXCEPTION 'day key % is not the UTC day % under %', v_day, v_utc, v_zones[i];
        END IF;
    END LOOP;
    PERFORM set_config('TimeZone', 'UTC', true);

    IF v_differing < 1 THEN
        RAISE EXCEPTION 'neither probe zone crossed the UTC date; the check proved nothing';
    END IF;
END $$;

-- 7. An unrelated unique violation is not relabelled as single-flight -------------
DO $$
DECLARE
    v_user UUID := '77777777-7777-7777-7777-777777777777';
    v_code TEXT;
BEGIN
    DELETE FROM public.recipe_execution_queue;

    CREATE OR REPLACE FUNCTION public.probe_unique_violation() RETURNS TRIGGER AS $fn$
    BEGIN
        RAISE unique_violation USING MESSAGE = 'probe: unrelated unique violation';
    END;
    $fn$ LANGUAGE plpgsql;
    CREATE TRIGGER probe_unique_violation BEFORE INSERT ON public.recipe_execution_queue
        FOR EACH ROW EXECUTE FUNCTION public.probe_unique_violation();

    BEGIN
        PERFORM public.enqueue_builder_compile(
            v_user, FALSE, 'auto-go', 'auto-go', '{}'::jsonb, 10, 5, 300000);
        RAISE EXCEPTION 'the probe violation did not surface';
    EXCEPTION
        WHEN SQLSTATE '23505' THEN
            v_code := 'unique_violation';
        WHEN SQLSTATE 'P0001' THEN
            v_code := 'relabelled';
    END;

    DROP TRIGGER probe_unique_violation ON public.recipe_execution_queue;
    DROP FUNCTION public.probe_unique_violation();

    IF v_code IS DISTINCT FROM 'unique_violation' THEN
        RAISE EXCEPTION 'an unrelated unique violation was % (want it surfaced as itself)', v_code;
    END IF;
END $$;

\echo 'builder enqueue contract: ok'
