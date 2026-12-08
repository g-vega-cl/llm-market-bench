-- Monid free-tier ingestion lane: candidate ledger, per-lane state, atomic reservation.
--
-- The lane reserves a URL *before* it pays to fetch it, so a re-crawl never re-buys the
-- same article, and monid_lane_state carries the spend halt plus the persisted daily
-- latches (prune day, papers day, zero-insert streak) that must survive a container
-- recreate. Both tables are service-role only: the crawl ledger is operational data.

CREATE TABLE IF NOT EXISTS public.monid_fetch_ledger (
    canonical_url TEXT PRIMARY KEY,
    lane TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('reserved', 'spent', 'failed', 'spent_unknown')),
    reserved_at TIMESTAMPTZ,
    spent_at TIMESTAMPTZ,
    first_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_monid_ledger_lane_day
    ON public.monid_fetch_ledger (lane, reserved_at DESC);

CREATE TABLE IF NOT EXISTS public.monid_lane_state (
    lane TEXT PRIMARY KEY,
    halted_at TIMESTAMPTZ,
    halt_reason TEXT,
    last_prune_at TIMESTAMPTZ,
    last_papers_at TIMESTAMPTZ,
    zero_insert_streak SMALLINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE public.monid_fetch_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.monid_lane_state ENABLE ROW LEVEL SECURITY;

CREATE POLICY "monid_fetch_ledger_service_role" ON public.monid_fetch_ledger
    FOR ALL USING (auth.role() = 'service_role') WITH CHECK (auth.role() = 'service_role');

CREATE POLICY "monid_lane_state_service_role" ON public.monid_lane_state
    FOR ALL USING (auth.role() = 'service_role') WITH CHECK (auth.role() = 'service_role');

GRANT ALL ON public.monid_fetch_ledger TO service_role;
GRANT ALL ON public.monid_lane_state TO service_role;

-- The archive DB grants new tables to anon/authenticated by default. RLS already hides every
-- row from them, but an operational crawl ledger should not be reachable at all.
REVOKE ALL ON public.monid_fetch_ledger FROM anon, authenticated;
REVOKE ALL ON public.monid_lane_state FROM anon, authenticated;

-- Atomic reservation. One transaction per lane: advisory lock, lease expiry, quota check,
-- insert, and the re-eligible `failed` rows, so two processes cannot both pass the quota
-- and a crashed cycle cannot strand a URL as reserved forever.
CREATE OR REPLACE FUNCTION public.monid_reserve(p_lane TEXT, p_urls TEXT[], p_quota INT)
RETURNS TEXT[]
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_reserved TEXT[];
    v_today INT;
    v_slots INT;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('monid_reserve:' || p_lane));

    -- A reservation that never became a fetch (crash, deploy) is a lease, not a booking.
    -- Delete it so the URL is immediately eligible again; rewriting it to 'failed' would
    -- hand it the 6-hour backoff that a real fetch error earns.
    DELETE FROM monid_fetch_ledger
     WHERE lane = p_lane
       AND state = 'reserved'
       AND reserved_at < now() - INTERVAL '15 minutes';

    -- Every state reserved today consumed a vendor unit: failed and spent_unknown included.
    SELECT count(*) INTO v_today
      FROM monid_fetch_ledger
     WHERE lane = p_lane
       AND reserved_at >= date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';

    v_slots := GREATEST(p_quota - v_today, 0);
    IF v_slots = 0 OR p_urls IS NULL OR array_length(p_urls, 1) IS NULL THEN
        RETURN '{}';
    END IF;

    WITH eligible AS (
        SELECT DISTINCT u
          FROM unnest(p_urls) AS u
         WHERE NOT EXISTS (
             SELECT 1
               FROM monid_fetch_ledger l
              WHERE l.canonical_url = u
                AND NOT (l.state = 'failed' AND l.last_seen < now() - INTERVAL '6 hours')
         )
         LIMIT v_slots
    ), ins AS (
        INSERT INTO monid_fetch_ledger (canonical_url, lane, state, reserved_at)
        SELECT u, p_lane, 'reserved', now() FROM eligible
        ON CONFLICT (canonical_url) DO UPDATE
           SET lane = p_lane,
               state = 'reserved',
               reserved_at = now(),
               last_seen = now()
         WHERE monid_fetch_ledger.state = 'failed'
           AND monid_fetch_ledger.last_seen < now() - INTERVAL '6 hours'
        RETURNING canonical_url
    )
    SELECT array_agg(canonical_url) INTO v_reserved FROM ins;

    RETURN COALESCE(v_reserved, '{}');
END;
$$;

REVOKE ALL ON FUNCTION public.monid_reserve(TEXT, TEXT[], INT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.monid_reserve(TEXT, TEXT[], INT) TO service_role;

COMMENT ON TABLE public.monid_fetch_ledger IS
    'Monid crawl ledger: URLs reserved or fetched by the free-tier ingestion lane';
COMMENT ON TABLE public.monid_lane_state IS
    'Monid lane control: spend halt flag plus persisted daily latches';

NOTIFY pgrst, 'reload schema';
