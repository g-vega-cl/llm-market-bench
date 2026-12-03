-- ============================================================================
-- Migration: 20261203160000_guest_abuse_chat_and_unlimited_accounts.sql
-- Description: Un-gate user-facing features for verified guests while adding
--              fp_hash correlation, blocklist enforcement, off-topic/jailbreak
--              strike tracking, guest daily usage metering, Postgres-backed
--              chat_threads, atomic guest-to-account workspace claiming, and
--              quota-free live/backtest funding for signed-in accounts.
-- ============================================================================

BEGIN;

-- 1. Extend guest_sessions with fp_hash and block status ----------------------
ALTER TABLE public.guest_sessions
    ADD COLUMN IF NOT EXISTS fp_hash BYTEA,
    ADD COLUMN IF NOT EXISTS is_blocked BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS blocked_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS block_reason TEXT;

CREATE INDEX IF NOT EXISTS idx_guest_sessions_fp
    ON public.guest_sessions (fp_hash)
    WHERE fp_hash IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_guest_sessions_ip_created
    ON public.guest_sessions (ip_hash, created_at DESC)
    WHERE ip_hash IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_guest_sessions_fp_created
    ON public.guest_sessions (fp_hash, created_at DESC)
    WHERE fp_hash IS NOT NULL;

-- 2. Blocklist table ----------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.blocked_identities (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    kind          TEXT NOT NULL CHECK (kind IN ('guest_id', 'ip_hash', 'fp_hash', 'user_id')),
    identity_hash TEXT NOT NULL,
    reason        TEXT NOT NULL DEFAULT '',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at    TIMESTAMPTZ
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_blocked_identities_unique
    ON public.blocked_identities (kind, identity_hash);

CREATE INDEX IF NOT EXISTS idx_blocked_identities_expires
    ON public.blocked_identities (expires_at)
    WHERE expires_at IS NOT NULL;

ALTER TABLE public.blocked_identities ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS service_role_all_blocked_identities ON public.blocked_identities;
CREATE POLICY service_role_all_blocked_identities ON public.blocked_identities
    FOR ALL TO service_role USING (true) WITH CHECK (true);
REVOKE ALL ON public.blocked_identities FROM PUBLIC, anon, authenticated;
GRANT ALL ON public.blocked_identities TO service_role;

-- 3. Off-topic / jailbreak strike ledger --------------------------------------
CREATE TABLE IF NOT EXISTS public.llm_abuse_strikes (
    id         BIGSERIAL PRIMARY KEY,
    actor_key  TEXT NOT NULL CHECK (actor_key ~ '^(user|guest):[A-Za-z0-9-]{1,64}$'),
    surface    TEXT NOT NULL CHECK (surface IN ('chat', 'build')),
    reason     TEXT NOT NULL DEFAULT '',
    ip_hash    BYTEA,
    fp_hash    BYTEA,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_llm_abuse_strikes_actor_created
    ON public.llm_abuse_strikes (actor_key, created_at DESC);

ALTER TABLE public.llm_abuse_strikes ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS service_role_all_llm_abuse_strikes ON public.llm_abuse_strikes;
CREATE POLICY service_role_all_llm_abuse_strikes ON public.llm_abuse_strikes
    FOR ALL TO service_role USING (true) WITH CHECK (true);
REVOKE ALL ON public.llm_abuse_strikes FROM PUBLIC, anon, authenticated;
GRANT ALL ON public.llm_abuse_strikes TO service_role;
GRANT USAGE, SELECT ON SEQUENCE public.llm_abuse_strikes_id_seq TO service_role;

-- 4. Guest daily usage metering (chat + compiles) -----------------------------
CREATE TABLE IF NOT EXISTS public.guest_daily_usage (
    guest_id      UUID NOT NULL REFERENCES public.guest_sessions(id) ON DELETE CASCADE,
    usage_day     DATE NOT NULL,
    chat_messages INTEGER NOT NULL DEFAULT 0 CHECK (chat_messages >= 0),
    compiles      INTEGER NOT NULL DEFAULT 0 CHECK (compiles >= 0),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guest_id, usage_day)
);

ALTER TABLE public.guest_daily_usage ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS service_role_all_guest_daily_usage ON public.guest_daily_usage;
CREATE POLICY service_role_all_guest_daily_usage ON public.guest_daily_usage
    FOR ALL TO service_role USING (true) WITH CHECK (true);
REVOKE ALL ON public.guest_daily_usage FROM PUBLIC, anon, authenticated;
GRANT ALL ON public.guest_daily_usage TO service_role;

-- 5. Postgres-backed chat threads (guest + account) ---------------------------
CREATE TABLE IF NOT EXISTS public.chat_threads (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id      UUID NOT NULL,
    owner_tier    TEXT NOT NULL CHECK (owner_tier IN ('guest', 'account')),
    title         TEXT NOT NULL DEFAULT 'New research thread',
    messages_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_threads_owner_updated
    ON public.chat_threads (owner_id, updated_at DESC);

ALTER TABLE public.chat_threads ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS service_role_all_chat_threads ON public.chat_threads;
CREATE POLICY service_role_all_chat_threads ON public.chat_threads
    FOR ALL TO service_role USING (true) WITH CHECK (true);
REVOKE ALL ON public.chat_threads FROM PUBLIC, anon, authenticated;
GRANT ALL ON public.chat_threads TO service_role;

-- 6. Update mint_guest_tokens with fp_hash, blocklist, and 24h mint caps ------
DROP FUNCTION IF EXISTS public.mint_guest_tokens(TEXT, TEXT);

CREATE OR REPLACE FUNCTION public.mint_guest_tokens(
    p_token_hash TEXT,
    p_ip_hash    TEXT DEFAULT NULL,
    p_fp_hash    TEXT DEFAULT NULL
) RETURNS TABLE (guest_id UUID, balance INTEGER, created BOOLEAN, blocked BOOLEAN, block_reason TEXT)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_hash         BYTEA;
    v_ip           BYTEA;
    v_fp           BYTEA;
    v_id           UUID;
    v_created      BOOLEAN := FALSE;
    v_balance      INTEGER;
    v_blocked      BOOLEAN := FALSE;
    v_block_reason TEXT := NULL;
    v_ip_mints     INTEGER := 0;
    v_fp_mints     INTEGER := 0;
BEGIN
    IF p_token_hash IS NULL OR p_token_hash !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'guest token hash must be a lowercase sha256 hex digest';
    END IF;
    v_hash := decode(p_token_hash, 'hex');

    IF p_ip_hash IS NOT NULL THEN
        IF p_ip_hash !~ '^[0-9a-f]{64}$' THEN
            RAISE EXCEPTION 'ip hash must be a lowercase sha256 hex digest';
        END IF;
        v_ip := decode(p_ip_hash, 'hex');
    END IF;

    IF p_fp_hash IS NOT NULL THEN
        IF p_fp_hash !~ '^[0-9a-f]{64}$' THEN
            RAISE EXCEPTION 'fp hash must be a lowercase sha256 hex digest';
        END IF;
        v_fp := decode(p_fp_hash, 'hex');
    END IF;

    -- Check blocklist on ip_hash / fp_hash before resolving or minting.
    SELECT b.reason INTO v_block_reason
      FROM public.blocked_identities b
     WHERE (b.expires_at IS NULL OR b.expires_at > NOW())
       AND (
           (p_ip_hash IS NOT NULL AND b.kind = 'ip_hash' AND b.identity_hash = p_ip_hash)
           OR (p_fp_hash IS NOT NULL AND b.kind = 'fp_hash' AND b.identity_hash = p_fp_hash)
       )
     LIMIT 1;

    IF v_block_reason IS NOT NULL THEN
        RETURN QUERY SELECT NULL::UUID, 0, FALSE, TRUE, v_block_reason;
        RETURN;
    END IF;

    SELECT g.id, g.is_blocked, g.block_reason
      INTO v_id, v_blocked, v_block_reason
      FROM public.guest_sessions g
     WHERE g.token_hash = v_hash;

    IF v_id IS NOT NULL AND v_blocked THEN
        RETURN QUERY SELECT v_id, 0, FALSE, TRUE, COALESCE(v_block_reason, 'Session blocked');
        RETURN;
    END IF;

    IF v_id IS NULL THEN
        -- Enforce per-IP and per-fingerprint 24h mint ceiling (max 3).
        IF v_ip IS NOT NULL THEN
            SELECT COUNT(*) INTO v_ip_mints
              FROM public.guest_sessions g
             WHERE g.ip_hash = v_ip
               AND g.created_at > NOW() - INTERVAL '24 hours';
            IF v_ip_mints >= 3 THEN
                RETURN QUERY SELECT NULL::UUID, 0, FALSE, TRUE, 'Too many guest sessions from this network';
                RETURN;
            END IF;
        END IF;

        IF v_fp IS NOT NULL THEN
            SELECT COUNT(*) INTO v_fp_mints
              FROM public.guest_sessions g
             WHERE g.fp_hash = v_fp
               AND g.created_at > NOW() - INTERVAL '24 hours';
            IF v_fp_mints >= 3 THEN
                RETURN QUERY SELECT NULL::UUID, 0, FALSE, TRUE, 'Too many guest sessions from this device';
                RETURN;
            END IF;
        END IF;

        INSERT INTO public.guest_sessions (id, token_hash, ip_hash, fp_hash)
        VALUES (gen_random_uuid(), v_hash, v_ip, v_fp)
        ON CONFLICT (token_hash) DO NOTHING
        RETURNING id INTO v_id;

        IF v_id IS NOT NULL THEN
            v_created := TRUE;
        ELSE
            SELECT g.id INTO v_id FROM public.guest_sessions g WHERE g.token_hash = v_hash;
        END IF;
    ELSE
        UPDATE public.guest_sessions
           SET last_seen_at = NOW(),
               ip_hash = COALESCE(v_ip, ip_hash),
               fp_hash = COALESCE(v_fp, fp_hash)
         WHERE id = v_id;
    END IF;

    IF v_id IS NULL THEN
        RAISE EXCEPTION 'guest session could not be resolved';
    END IF;

    INSERT INTO public.token_balances (owner_key, tier, balance, period_start)
    VALUES ('guest:' || v_id::text, 'guest', 5, public.token_week())
    ON CONFLICT (owner_key) DO NOTHING;

    SELECT b.balance INTO v_balance
      FROM public.token_balances b
     WHERE b.owner_key = 'guest:' || v_id::text;

    RETURN QUERY SELECT v_id, COALESCE(v_balance, 0), v_created, FALSE, NULL::TEXT;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.mint_guest_tokens(TEXT, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.mint_guest_tokens(TEXT, TEXT, TEXT) TO service_role;

-- 7. Record off-topic / jailbreak strike and auto-block at 3 strikes / 24h ---
CREATE OR REPLACE FUNCTION public.record_llm_abuse_strike(
    p_actor_key TEXT,
    p_surface   TEXT,
    p_reason    TEXT,
    p_ip_hash   TEXT DEFAULT NULL,
    p_fp_hash   TEXT DEFAULT NULL
) RETURNS TABLE (strikes_24h INTEGER, blocked BOOLEAN)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_ip        BYTEA;
    v_fp        BYTEA;
    v_strikes   INTEGER := 0;
    v_blocked   BOOLEAN := FALSE;
    v_guest_id  UUID;
BEGIN
    IF p_ip_hash IS NOT NULL AND p_ip_hash ~ '^[0-9a-f]{64}$' THEN
        v_ip := decode(p_ip_hash, 'hex');
    END IF;
    IF p_fp_hash IS NOT NULL AND p_fp_hash ~ '^[0-9a-f]{64}$' THEN
        v_fp := decode(p_fp_hash, 'hex');
    END IF;

    INSERT INTO public.llm_abuse_strikes (actor_key, surface, reason, ip_hash, fp_hash)
    VALUES (p_actor_key, p_surface, COALESCE(p_reason, ''), v_ip, v_fp);

    SELECT COUNT(*) INTO v_strikes
      FROM public.llm_abuse_strikes s
     WHERE s.actor_key = p_actor_key
       AND s.created_at > NOW() - INTERVAL '24 hours';

    IF v_strikes >= 3 THEN
        v_blocked := TRUE;
        IF p_actor_key LIKE 'guest:%' THEN
            v_guest_id := substring(p_actor_key FROM 7)::UUID;
            UPDATE public.guest_sessions
               SET is_blocked = TRUE,
                   blocked_at = COALESCE(blocked_at, NOW()),
                   block_reason = 'Auto-blocked: repeated off-topic or jailbreak prompts'
             WHERE id = v_guest_id;

            INSERT INTO public.blocked_identities (kind, identity_hash, reason)
            VALUES ('guest_id', v_guest_id::text, 'Auto-blocked: 3 abuse strikes in 24h')
            ON CONFLICT (kind, identity_hash) DO NOTHING;

            IF p_ip_hash IS NOT NULL THEN
                INSERT INTO public.blocked_identities (kind, identity_hash, reason, expires_at)
                VALUES ('ip_hash', p_ip_hash, 'Auto-blocked: 3 abuse strikes in 24h', NOW() + INTERVAL '7 days')
                ON CONFLICT (kind, identity_hash) DO NOTHING;
            END IF;

            IF p_fp_hash IS NOT NULL THEN
                INSERT INTO public.blocked_identities (kind, identity_hash, reason, expires_at)
                VALUES ('fp_hash', p_fp_hash, 'Auto-blocked: 3 abuse strikes in 24h', NOW() + INTERVAL '7 days')
                ON CONFLICT (kind, identity_hash) DO NOTHING;
            END IF;
        ELSE
            INSERT INTO public.blocked_identities (kind, identity_hash, reason)
            VALUES ('user_id', substring(p_actor_key FROM 6), 'Auto-suspended: 3 abuse strikes in 24h')
            ON CONFLICT (kind, identity_hash) DO NOTHING;
        END IF;
    END IF;

    RETURN QUERY SELECT v_strikes, v_blocked;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.record_llm_abuse_strike(TEXT, TEXT, TEXT, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_llm_abuse_strike(TEXT, TEXT, TEXT, TEXT, TEXT) TO service_role;

-- 8. Atomic guest-to-account workspace claim ----------------------------------
CREATE OR REPLACE FUNCTION public.claim_guest_workspace(
    p_guest_id UUID,
    p_user_id  UUID
) RETURNS TABLE (
    claimed_recipes INTEGER,
    claimed_jobs    INTEGER,
    claimed_threads INTEGER,
    claimed_memories INTEGER,
    skipped_blocked BOOLEAN
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_is_blocked BOOLEAN := FALSE;
    v_recipes    INTEGER := 0;
    v_jobs       INTEGER := 0;
    v_threads    INTEGER := 0;
    v_memories   INTEGER := 0;
BEGIN
    IF p_guest_id IS NULL OR p_user_id IS NULL THEN
        RETURN QUERY SELECT 0, 0, 0, 0, FALSE;
        RETURN;
    END IF;

    SELECT g.is_blocked INTO v_is_blocked
      FROM public.guest_sessions g
     WHERE g.id = p_guest_id;

    IF COALESCE(v_is_blocked, FALSE) THEN
        RETURN QUERY SELECT 0, 0, 0, 0, TRUE;
        RETURN;
    END IF;

    UPDATE public.strategy_recipes
       SET user_id = p_user_id, updated_at = NOW()
     WHERE user_id = p_guest_id;
    GET DIAGNOSTICS v_recipes = ROW_COUNT;

    UPDATE public.recipe_execution_queue
       SET user_id = p_user_id
     WHERE user_id = p_guest_id;
    GET DIAGNOSTICS v_jobs = ROW_COUNT;

    UPDATE public.chat_threads
       SET owner_id = p_user_id, owner_tier = 'account', updated_at = NOW()
     WHERE owner_id = p_guest_id AND owner_tier = 'guest';
    GET DIAGNOSTICS v_threads = ROW_COUNT;

    UPDATE public.chat_memories
       SET user_id = p_user_id
     WHERE user_id = p_guest_id;
    GET DIAGNOSTICS v_memories = ROW_COUNT;

    RETURN QUERY SELECT v_recipes, v_jobs, v_threads, v_memories, FALSE;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.claim_guest_workspace(UUID, UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.claim_guest_workspace(UUID, UUID) TO service_role;

-- 9. Update start_live_week: guests spend 1 token (max 1 live), accounts unlimited
CREATE OR REPLACE FUNCTION public.start_live_week(
    p_user_id   UUID,
    p_recipe_id UUID
) RETURNS TABLE (
    is_live         BOOLEAN,
    live_expires_at TIMESTAMPTZ,
    token_balance   INTEGER
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_now      TIMESTAMPTZ := NOW();
    v_owner    UUID;
    v_archived TIMESTAMPTZ;
    v_already  BOOLEAN;
    v_is_guest BOOLEAN := FALSE;
    v_max      INTEGER := 3;
    v_live     INTEGER := 0;
    v_expires  TIMESTAMPTZ;
    v_balance  INTEGER;
    v_spend    RECORD;
BEGIN
    IF p_user_id IS NULL OR p_recipe_id IS NULL THEN
        RAISE EXCEPTION 'Missing user_id or recipe_id.';
    END IF;

    SELECT EXISTS (SELECT 1 FROM public.guest_sessions g WHERE g.id = p_user_id)
      INTO v_is_guest;

    SELECT r.user_id, r.archived_at, r.is_live
      INTO v_owner, v_archived, v_already
      FROM public.strategy_recipes r
     WHERE r.id = p_recipe_id
       FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Recipe not found: %', p_recipe_id;
    END IF;
    IF v_owner <> p_user_id THEN
        RAISE EXCEPTION 'Unauthorized: cannot modify live schedule for another user';
    END IF;
    IF v_archived IS NOT NULL THEN
        RAISE EXCEPTION 'This strategy was removed from My Strategies. Save it to restore before scheduling it live.';
    END IF;

    IF v_already THEN
        SELECT r.live_expires_at INTO v_expires
          FROM public.strategy_recipes r WHERE r.id = p_recipe_id;
        SELECT b.balance INTO v_balance
          FROM public.token_balances b
         WHERE b.owner_key = CASE WHEN v_is_guest THEN 'guest:' ELSE 'user:' END || p_user_id;
        RETURN QUERY SELECT TRUE, v_expires, COALESCE(v_balance, 0);
        RETURN;
    END IF;

    IF v_is_guest THEN
        v_max := 1;
    ELSE
        SELECT COALESCE(q.max_live_recipes, 3) INTO v_max
          FROM public.recipe_user_quotas q
         WHERE q.user_id = p_user_id;
    END IF;

    SELECT COUNT(*) INTO v_live
      FROM public.strategy_recipes r
     WHERE r.user_id = p_user_id
       AND r.is_live = TRUE
       AND r.id <> p_recipe_id;

    IF v_live >= COALESCE(v_max, 3) THEN
        RAISE EXCEPTION 'Scheduled live limit reached (%/%). Pause an existing live recipe first.',
            v_live + 1, COALESCE(v_max, 3);
    END IF;

    IF v_is_guest THEN
        SELECT * INTO v_spend
          FROM public.reserve_token('guest:' || p_user_id, 'live_week', p_recipe_id);
        IF NOT v_spend.ok THEN
            RAISE EXCEPTION 'TOKEN:%', v_spend.code;
        END IF;
        v_expires := v_now + INTERVAL '7 days';
        v_balance := v_spend.balance;
    ELSE
        -- Signed-in accounts have no token quota; set a rolling 30-day expiry to satisfy CHECK.
        v_expires := v_now + INTERVAL '30 days';
        v_balance := NULL;
    END IF;

    UPDATE public.strategy_recipes
       SET is_live = TRUE,
           live_expires_at = v_expires,
           updated_at = v_now
     WHERE id = p_recipe_id
       AND user_id = p_user_id;

    RETURN QUERY SELECT TRUE, v_expires, v_balance;
END;
$$;

-- 10. Cleanup unclaimed guest data after N idle days --------------------------
CREATE OR REPLACE FUNCTION public.cleanup_expired_guest_data(
    p_idle_days INTEGER DEFAULT 30
) RETURNS INTEGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_cutoff TIMESTAMPTZ := NOW() - make_interval(days => GREATEST(p_idle_days, 1));
    v_count  INTEGER := 0;
BEGIN
    DELETE FROM public.chat_threads t
     WHERE t.owner_tier = 'guest'
       AND t.owner_id IN (SELECT g.id FROM public.guest_sessions g WHERE g.last_seen_at < v_cutoff);

    DELETE FROM public.strategy_recipes r
     WHERE r.user_id IN (SELECT g.id FROM public.guest_sessions g WHERE g.last_seen_at < v_cutoff);

    DELETE FROM public.guest_sessions g
     WHERE g.last_seen_at < v_cutoff;
    GET DIAGNOSTICS v_count = ROW_COUNT;

    RETURN v_count;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.cleanup_expired_guest_data(INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.cleanup_expired_guest_data(INTEGER) TO service_role;

NOTIFY pgrst, 'reload schema';

COMMIT;
