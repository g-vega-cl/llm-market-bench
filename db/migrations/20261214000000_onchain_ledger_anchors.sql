-- 20261214000000_onchain_ledger_anchors.sql
--
-- On-chain trade verification ledger:
--   1. public.ledger_anchor_outbox  (service_role only): trigger-queued public-cohort
--      trades + explicit void/amend records, deduped by economic content key with no
--      hard FK on public.trades(id) so idempotent sector rebalances never fail.
--   2. public.ledger_anchor_batches (public SELECT): single Base (chain 8453) EOA
--      nonce sequence covering BOTH live trade bursts ('batch') and daily/genesis
--      seals ('seal'), with write-before-broadcast intent tracking ('broadcasting' -> 'confirmed').
--   3. public.ledger_anchor_items   (public SELECT): per-trade/void/amend proof link
--      with exact block_timestamp, anchor_lag_seconds, and is_delayed (> 60s).
--   4. public.daily_ledger_seals    (public SELECT): chained daily (plus genesis)
--      Merkle root anchored to Base + stamped into Bitcoin via OpenTimestamps (.ots).

CREATE TABLE IF NOT EXISTS public.ledger_anchor_outbox (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trade_id          UUID,
    portfolio_id      UUID NOT NULL,
    owner_id          TEXT NOT NULL,
    kind              TEXT NOT NULL DEFAULT 'trade'
                      CHECK (kind IN ('trade', 'void', 'amend')),
    content_key       TEXT NOT NULL,
    ref_content_key   TEXT,
    ticker            TEXT NOT NULL,
    signal            TEXT NOT NULL,
    quantity          NUMERIC NOT NULL,
    price             NUMERIC NOT NULL,
    realized_pnl      NUMERIC,
    executed_at       TIMESTAMPTZ NOT NULL,
    reasoning_sha256  TEXT,
    reason            TEXT,
    status            TEXT NOT NULL DEFAULT 'pending'
                      CHECK (status IN ('pending', 'anchoring', 'anchored', 'superseded')),
    attempts          INTEGER NOT NULL DEFAULT 0,
    claimed_at        TIMESTAMPTZ,
    last_error        TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT ledger_anchor_outbox_content_kind_key UNIQUE (content_key, kind)
);

CREATE INDEX IF NOT EXISTS idx_ledger_anchor_outbox_pending
    ON public.ledger_anchor_outbox (status, created_at ASC)
    WHERE status IN ('pending', 'anchoring');

ALTER TABLE public.ledger_anchor_outbox ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS ledger_anchor_outbox_service_all ON public.ledger_anchor_outbox;
CREATE POLICY ledger_anchor_outbox_service_all
    ON public.ledger_anchor_outbox FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);
REVOKE ALL ON public.ledger_anchor_outbox FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.ledger_anchor_outbox TO service_role;

CREATE TABLE IF NOT EXISTS public.ledger_anchor_batches (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nonce             BIGINT NOT NULL UNIQUE,
    chain_id          INTEGER NOT NULL DEFAULT 8453,
    anchor_address    TEXT NOT NULL,
    payload_kind      TEXT NOT NULL DEFAULT 'batch'
                      CHECK (payload_kind IN ('batch', 'seal')),
    status            TEXT NOT NULL DEFAULT 'confirmed'
                      CHECK (status IN ('broadcasting', 'confirmed')),
    tx_hash           TEXT NOT NULL UNIQUE,
    raw_tx_hex        TEXT,
    block_number      BIGINT,
    block_timestamp   TIMESTAMPTZ,
    batch_root        TEXT NOT NULL,
    prev_batch_root   TEXT,
    payload_json      JSONB NOT NULL,
    item_count        INTEGER NOT NULL DEFAULT 0 CHECK (item_count >= 0),
    anchored_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ledger_anchor_batches_block_ts
    ON public.ledger_anchor_batches (block_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_ledger_anchor_batches_broadcasting
    ON public.ledger_anchor_batches (status, nonce ASC)
    WHERE status = 'broadcasting';

ALTER TABLE public.ledger_anchor_batches ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS ledger_anchor_batches_public_read ON public.ledger_anchor_batches;
CREATE POLICY ledger_anchor_batches_public_read
    ON public.ledger_anchor_batches FOR SELECT
    TO anon, authenticated
    USING (true);
DROP POLICY IF EXISTS ledger_anchor_batches_service_all ON public.ledger_anchor_batches;
CREATE POLICY ledger_anchor_batches_service_all
    ON public.ledger_anchor_batches FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);
GRANT SELECT ON public.ledger_anchor_batches TO anon, authenticated;
GRANT ALL ON public.ledger_anchor_batches TO service_role;

CREATE TABLE IF NOT EXISTS public.ledger_anchor_items (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id           UUID NOT NULL REFERENCES public.ledger_anchor_batches(id) ON DELETE CASCADE,
    trade_id           UUID,
    portfolio_id       UUID NOT NULL,
    owner_id           TEXT NOT NULL,
    content_key        TEXT NOT NULL,
    kind               TEXT NOT NULL DEFAULT 'trade'
                       CHECK (kind IN ('trade', 'void', 'amend')),
    item_hash          TEXT NOT NULL,
    ref_item_hash      TEXT,
    reasoning_sha256   TEXT,
    executed_at        TIMESTAMPTZ NOT NULL,
    block_timestamp    TIMESTAMPTZ NOT NULL,
    anchor_lag_seconds INTEGER NOT NULL,
    is_delayed         BOOLEAN NOT NULL DEFAULT FALSE,
    tx_hash            TEXT NOT NULL,
    nonce              BIGINT NOT NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT ledger_anchor_items_content_kind_key UNIQUE (content_key, kind)
);

CREATE INDEX IF NOT EXISTS idx_ledger_anchor_items_trade_id
    ON public.ledger_anchor_items (trade_id)
    WHERE trade_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_ledger_anchor_items_portfolio_exec
    ON public.ledger_anchor_items (portfolio_id, executed_at DESC);

ALTER TABLE public.ledger_anchor_items ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS ledger_anchor_items_public_read ON public.ledger_anchor_items;
CREATE POLICY ledger_anchor_items_public_read
    ON public.ledger_anchor_items FOR SELECT
    TO anon, authenticated
    USING (true);
DROP POLICY IF EXISTS ledger_anchor_items_service_all ON public.ledger_anchor_items;
CREATE POLICY ledger_anchor_items_service_all
    ON public.ledger_anchor_items FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);
GRANT SELECT ON public.ledger_anchor_items TO anon, authenticated;
GRANT ALL ON public.ledger_anchor_items TO service_role;

CREATE TABLE IF NOT EXISTS public.daily_ledger_seals (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_date         TEXT NOT NULL UNIQUE,
    seal_kind            TEXT NOT NULL DEFAULT 'daily'
                         CHECK (seal_kind IN ('genesis', 'daily')),
    prev_seal_root       TEXT,
    merkle_root          TEXT NOT NULL,
    trade_count          INTEGER NOT NULL DEFAULT 0,
    attestation_count    INTEGER NOT NULL DEFAULT 0,
    portfolio_count      INTEGER NOT NULL DEFAULT 0,
    base_tx_hash         TEXT,
    base_nonce           BIGINT,
    base_block_number    BIGINT,
    base_block_timestamp TIMESTAMPTZ,
    anchor_address       TEXT NOT NULL,
    ots_status           TEXT NOT NULL DEFAULT 'UNSTAMPED'
                         CHECK (ots_status IN ('UNSTAMPED', 'PENDING_BTC', 'CONFIRMED')),
    ots_proof_b64        TEXT,
    btc_block_height     BIGINT,
    btc_block_time       TIMESTAMPTZ,
    manifest_json        JSONB NOT NULL,
    github_commit_sha    TEXT,
    sealed_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    upgraded_at          TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_daily_ledger_seals_sealed_at
    ON public.daily_ledger_seals (sealed_at DESC);

ALTER TABLE public.daily_ledger_seals ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS daily_ledger_seals_public_read ON public.daily_ledger_seals;
CREATE POLICY daily_ledger_seals_public_read
    ON public.daily_ledger_seals FOR SELECT
    TO anon, authenticated
    USING (true);
DROP POLICY IF EXISTS daily_ledger_seals_service_all ON public.daily_ledger_seals;
CREATE POLICY daily_ledger_seals_service_all
    ON public.daily_ledger_seals FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);
GRANT SELECT ON public.daily_ledger_seals TO anon, authenticated;
GRANT ALL ON public.daily_ledger_seals TO service_role;

-- ---------------------------------------------------------------------------
-- Helper: canonical economic content key (exact parity with Python canonical.py).
-- Uses built-in PG13+ sha256(convert_to(..., 'UTF8')) and rtrim(..., '.') so
-- integer quantities/prices never carry a stray trailing decimal point.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.ledger_trade_content_key(
    p_portfolio_id UUID,
    p_ticker       TEXT,
    p_signal       TEXT,
    p_executed_at  TIMESTAMPTZ,
    p_quantity     NUMERIC,
    p_price        NUMERIC,
    p_realized_pnl NUMERIC
)
RETURNS TEXT
LANGUAGE sql
IMMUTABLE
AS $fn$
    SELECT encode(
        sha256(
            convert_to(
                concat_ws(
                    '|',
                    p_portfolio_id::text,
                    UPPER(COALESCE(p_ticker, '')),
                    UPPER(COALESCE(p_signal, '')),
                    to_char(p_executed_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                    COALESCE(NULLIF(rtrim(trim(to_char(p_quantity, 'FM999999999999990.99999999')), '.'), '-0'), '0'),
                    COALESCE(NULLIF(rtrim(trim(to_char(p_price, 'FM999999999999990.99999999')), '.'), '-0'), '0'),
                    CASE
                        WHEN UPPER(COALESCE(p_signal, '')) IN ('SELL', 'COVER') AND p_realized_pnl IS NOT NULL
                        THEN COALESCE(NULLIF(rtrim(trim(to_char(p_realized_pnl, 'FM999999999999990.99999999')), '.'), '-0'), '0')
                        ELSE 'NULL'
                    END
                ),
                'UTF8'
            )
        ),
        'hex'
    );
$fn$;

REVOKE ALL ON FUNCTION public.ledger_trade_content_key(UUID, TEXT, TEXT, TIMESTAMPTZ, NUMERIC, NUMERIC, NUMERIC)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.ledger_trade_content_key(UUID, TEXT, TEXT, TIMESTAMPTZ, NUMERIC, NUMERIC, NUMERIC)
    TO service_role;

CREATE OR REPLACE FUNCTION public.is_anchored_benchmark_owner(p_owner TEXT)
RETURNS BOOLEAN
LANGUAGE plpgsql
IMMUTABLE
AS $fn$
BEGIN
    IF p_owner IS NULL OR p_owner = 'test_model' THEN
        RETURN FALSE;
    END IF;

    -- anchor_archived_owner_ids_begin
    IF p_owner IN (
        'sys-daily-spy-MiniMax-M3',
        'sys-daily-spy-close-MiniMax-M3',
        'sys-daily-spy-deepseek-v4-flash',
        'sys-daily-spy-close-deepseek-v4-flash',
        'sys-daily-tlt-close-deepseek-v4-flash',
        'sys-daily-tlt-close-gpt-5.6-luna',
        'sys-daily-spy-close-jev-local-autoresearched',
        'sys-daily-spy-close-jev-four-regime-champion',
        'gpt-5.6-luna',
        'MiniMax-M3',
        'deepseek-v4-flash'
    ) THEN
        RETURN FALSE;
    END IF;
    -- anchor_archived_owner_ids_end

    RETURN (
        p_owner IN (
            'gpt-6-luna',
            'claude-haiku-5-5',
            'gemini-3.5-flash-lite',
            'deepseek-flash',
            'MiniMax-M3.1-Flash',
            'live-spy-trader'
        )
        OR LOWER(p_owner) LIKE 'sys-%'
        OR LOWER(p_owner) LIKE 'sys\_%' ESCAPE '\'
    );
END;
$fn$;

REVOKE ALL ON FUNCTION public.is_anchored_benchmark_owner(TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.is_anchored_benchmark_owner(TEXT) TO service_role;

-- ---------------------------------------------------------------------------
-- Trigger 1 (INSERT): enqueue public benchmark trades into ledger_anchor_outbox
-- and relink ledger_anchor_items.trade_id on idempotent sector-rebalance re-inserts.
-- Exception-guarded so anchoring can NEVER abort a trade insert.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.enqueue_ledger_anchor()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $fn$
DECLARE
    v_owner       TEXT;
    v_pnl         NUMERIC;
    v_content_key TEXT;
    v_reason_hash TEXT;
BEGIN
    BEGIN
        IF NEW.executed_at IS NULL THEN
            RETURN NULL;
        END IF;

        SELECT p.owner_id INTO v_owner
          FROM public.portfolios p
         WHERE p.id = NEW.portfolio_id;

        IF NOT public.is_anchored_benchmark_owner(v_owner) THEN
            RETURN NULL;
        END IF;

        v_pnl := CASE WHEN UPPER(NEW.signal) IN ('SELL', 'COVER') THEN NEW.realized_pnl END;
        v_content_key := public.ledger_trade_content_key(
            NEW.portfolio_id, NEW.ticker, NEW.signal, NEW.executed_at,
            NEW.quantity, NEW.price, v_pnl
        );

        IF NEW.reasoning IS NOT NULL AND length(btrim(NEW.reasoning)) > 0 THEN
            v_reason_hash := encode(sha256(convert_to(NEW.reasoning, 'UTF8')), 'hex');
        END IF;

        -- Relink existing anchored item on idempotent delete+reinsert (new trades.id, same economics).
        UPDATE public.ledger_anchor_items
           SET trade_id = NEW.id
         WHERE content_key = v_content_key
           AND kind = 'trade'
           AND trade_id IS DISTINCT FROM NEW.id;

        INSERT INTO public.ledger_anchor_outbox (
            trade_id, portfolio_id, owner_id, kind, content_key,
            ticker, signal, quantity, price, realized_pnl,
            executed_at, reasoning_sha256
        )
        VALUES (
            NEW.id, NEW.portfolio_id, v_owner, 'trade', v_content_key,
            UPPER(NEW.ticker), UPPER(NEW.signal), NEW.quantity, NEW.price, v_pnl,
            NEW.executed_at, v_reason_hash
        )
        ON CONFLICT (content_key, kind) DO UPDATE
           SET trade_id = EXCLUDED.trade_id
         WHERE public.ledger_anchor_outbox.status = 'pending';
    EXCEPTION WHEN OTHERS THEN
        RAISE WARNING 'ledger_anchor enqueue failed for trade %: % (%)',
            NEW.id, SQLERRM, SQLSTATE;
    END;

    RETURN NULL;
END;
$fn$;

DROP TRIGGER IF EXISTS trg_enqueue_ledger_anchor ON public.trades;
CREATE TRIGGER trg_enqueue_ledger_anchor
    AFTER INSERT ON public.trades
    FOR EACH ROW
    EXECUTE FUNCTION public.enqueue_ledger_anchor();

REVOKE ALL ON FUNCTION public.enqueue_ledger_anchor() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.enqueue_ledger_anchor() TO service_role;

-- ---------------------------------------------------------------------------
-- Trigger 2 (UPDATE): enqueue explicit kind='amend' ONLY when economic fields
-- change on a public benchmark trade (ignores async alpaca_*/audit_flag updates).
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.enqueue_ledger_anchor_amend()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $fn$
DECLARE
    v_owner       TEXT;
    v_old_pnl     NUMERIC;
    v_new_pnl     NUMERIC;
    v_old_key     TEXT;
    v_new_key     TEXT;
    v_reason_hash TEXT;
BEGIN
    BEGIN
        IF NEW.executed_at IS NULL THEN
            RETURN NULL;
        END IF;

        IF OLD.ticker IS NOT DISTINCT FROM NEW.ticker
           AND OLD.signal IS NOT DISTINCT FROM NEW.signal
           AND OLD.quantity IS NOT DISTINCT FROM NEW.quantity
           AND OLD.price IS NOT DISTINCT FROM NEW.price
           AND OLD.realized_pnl IS NOT DISTINCT FROM NEW.realized_pnl
           AND OLD.executed_at IS NOT DISTINCT FROM NEW.executed_at THEN
            RETURN NULL;
        END IF;

        SELECT p.owner_id INTO v_owner
          FROM public.portfolios p
         WHERE p.id = NEW.portfolio_id;

        IF NOT public.is_anchored_benchmark_owner(v_owner) THEN
            RETURN NULL;
        END IF;

        v_old_pnl := CASE WHEN UPPER(OLD.signal) IN ('SELL', 'COVER') THEN OLD.realized_pnl END;
        v_new_pnl := CASE WHEN UPPER(NEW.signal) IN ('SELL', 'COVER') THEN NEW.realized_pnl END;
        v_old_key := public.ledger_trade_content_key(
            OLD.portfolio_id, OLD.ticker, OLD.signal, COALESCE(OLD.executed_at, NEW.executed_at),
            OLD.quantity, OLD.price, v_old_pnl
        );
        v_new_key := public.ledger_trade_content_key(
            NEW.portfolio_id, NEW.ticker, NEW.signal, NEW.executed_at,
            NEW.quantity, NEW.price, v_new_pnl
        );

        IF v_old_key = v_new_key THEN
            RETURN NULL;
        END IF;

        IF NEW.reasoning IS NOT NULL AND length(btrim(NEW.reasoning)) > 0 THEN
            v_reason_hash := encode(sha256(convert_to(NEW.reasoning, 'UTF8')), 'hex');
        END IF;

        INSERT INTO public.ledger_anchor_outbox (
            trade_id, portfolio_id, owner_id, kind, content_key, ref_content_key,
            ticker, signal, quantity, price, realized_pnl,
            executed_at, reasoning_sha256, reason
        )
        VALUES (
            NEW.id, NEW.portfolio_id, v_owner, 'amend', v_new_key, v_old_key,
            UPPER(NEW.ticker), UPPER(NEW.signal), NEW.quantity, NEW.price, v_new_pnl,
            NEW.executed_at, v_reason_hash, 'Economic trade fields amended'
        )
        ON CONFLICT (content_key, kind) DO NOTHING;
    EXCEPTION WHEN OTHERS THEN
        RAISE WARNING 'ledger_anchor amend enqueue failed for trade %: % (%)',
            NEW.id, SQLERRM, SQLSTATE;
    END;

    RETURN NULL;
END;
$fn$;

DROP TRIGGER IF EXISTS trg_enqueue_ledger_anchor_amend ON public.trades;
CREATE TRIGGER trg_enqueue_ledger_anchor_amend
    AFTER UPDATE ON public.trades
    FOR EACH ROW
    EXECUTE FUNCTION public.enqueue_ledger_anchor_amend();

REVOKE ALL ON FUNCTION public.enqueue_ledger_anchor_amend() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.enqueue_ledger_anchor_amend() TO service_role;

-- ---------------------------------------------------------------------------
-- Atomic outbox claim RPC for the MiniPC anchor daemon (FOR UPDATE SKIP LOCKED).
-- Re-claims stale 'anchoring' rows older than 5 minutes so restarts recover.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.claim_ledger_anchor_outbox(p_limit INTEGER DEFAULT 50)
RETURNS SETOF public.ledger_anchor_outbox
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $fn$
BEGIN
    RETURN QUERY
    WITH picked AS (
        SELECT o.id
          FROM public.ledger_anchor_outbox o
         WHERE o.status = 'pending'
            OR (o.status = 'anchoring' AND o.claimed_at < NOW() - INTERVAL '5 minutes')
         ORDER BY o.created_at ASC
         LIMIT GREATEST(1, LEAST(COALESCE(p_limit, 50), 200))
         FOR UPDATE SKIP LOCKED
    )
    UPDATE public.ledger_anchor_outbox o
       SET status = 'anchoring',
           claimed_at = NOW(),
           attempts = o.attempts + 1
      FROM picked
     WHERE o.id = picked.id
    RETURNING o.*;
END;
$fn$;

REVOKE ALL ON FUNCTION public.claim_ledger_anchor_outbox(INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.claim_ledger_anchor_outbox(INTEGER) TO service_role;

NOTIFY pgrst, 'reload schema';
