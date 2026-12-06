-- 20261205150000_trade_broadcast_live_window.sql
--
-- "Live" means two minutes. A trade announced later than that carries a price the
-- audience can no longer act on, so it is worse than a gap: it looks authoritative
-- and is not. This also makes every backfill, nightly repair and rebuild silent by
-- construction rather than by a 48 h heuristic.
--
-- Consequences, deliberate:
--   * a relay outage longer than two minutes drops that window's trades instead of
--     dumping them late; the daily digest reports how many were dropped
--   * the pacing ceiling still applies inside the window: 14 portfolios at 3 s per
--     message is 42 s, and 20 messages is the 60 s limit
--
-- Replaces the enqueue guard and the sweep's deadline arm. No new table.

-- The column default is only a fallback; the trigger sets deliver_by from executed_at.
ALTER TABLE public.trade_broadcasts
    ALTER COLUMN deliver_by SET DEFAULT now() + interval '2 minutes';

CREATE OR REPLACE FUNCTION public.enqueue_trade_broadcasts()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $fn$
DECLARE
    v_owner  text;
    v_reason text;
    v_pnl    numeric;
BEGIN
    BEGIN
        -- Live only: a trade more than two minutes old is not worth announcing --
        -- a follower cannot act on a price that has moved, and the feed claims to be
        -- real-time. This is also what makes backfills and nightly repair silent.
        -- executed_at is a scheduled session stamp, so the future bound drops an exit
        -- stamped for a session that has not happened yet.
        IF NEW.executed_at IS NULL
           OR NEW.executed_at <= now() - interval '2 minutes'
           OR NEW.executed_at >= now() + interval '1 hour' THEN
            RETURN NULL;
        END IF;

        SELECT p.owner_id INTO v_owner
          FROM public.portfolios p
         WHERE p.id = NEW.portfolio_id;

        IF v_owner IS NULL OR v_owner = 'test_model' THEN
            RETURN NULL;
        END IF;

        -- archived_owner_ids_begin — parity test: tests/test_trade_broadcast_scope.py
        IF v_owner IN (
            'sys-daily-spy-MiniMax-M3',
            'sys-daily-spy-close-MiniMax-M3',
            'sys-daily-spy-deepseek-v4-flash',
            'sys-daily-spy-close-deepseek-v4-flash',
            'sys-daily-tlt-close-deepseek-v4-flash',
            'sys-daily-tlt-close-gpt-5.6-luna',
            'sys-daily-spy-close-jev-local-autoresearched',
            'sys-daily-spy-close-jev-four-regime-champion'
        ) THEN
            RETURN NULL;
        END IF;
        -- archived_owner_ids_end

        -- PnL belongs on an exit only: 402/418 SHORT entry rows and 188 BUY rows
        -- carry a projected PnL, so a non-null value cannot be the gate.
        v_pnl := CASE WHEN NEW.signal IN ('SELL', 'COVER') THEN NEW.realized_pnl END;

        -- Rationale: strictly by id. Never "newest row for this ticker".
        IF NEW.decision_id IS NOT NULL THEN
            SELECT d.reasoning INTO v_reason
              FROM public.decisions d
             WHERE d.id = NEW.decision_id;
        END IF;

        -- sys-picks trades carry the BASKET id in decision_id
        -- (execution/stock_picks_trading.py: `"decision_id": basket_id`).
        IF v_reason IS NULL AND v_owner LIKE 'sys-picks-%' AND NEW.decision_id IS NOT NULL THEN
            SELECT s.reasoning INTO v_reason
              FROM public.daily_stock_picks s
             WHERE s.basket_id = NEW.decision_id
               AND s.ticker = NEW.ticker
             ORDER BY s.created_at DESC
             LIMIT 1;
        END IF;

        -- Last resort: the ledger row's own note, unless it is an ops marker.
        IF v_reason IS NULL THEN
            v_reason := NEW.reasoning;
            IF v_reason ~ '^(session-|settled by repair|Automatic dust|Sector rebalance)' THEN
                v_reason := NULL;
            END IF;
        END IF;

        INSERT INTO public.trade_broadcasts (
            trade_id, channel, portfolio_id, owner_id, ticker, signal,
            quantity, price, realized_pnl, reason, executed_at, deliver_by
        )
        SELECT NEW.id, c.channel, NEW.portfolio_id, v_owner, NEW.ticker, NEW.signal,
               NEW.quantity, NEW.price, v_pnl, v_reason, NEW.executed_at,
               NEW.executed_at + interval '2 minutes'
          FROM (VALUES ('telegram'), ('discord')) AS c(channel)
        ON CONFLICT DO NOTHING;
    EXCEPTION WHEN OTHERS THEN
        RAISE WARNING 'trade_broadcast enqueue failed for trade %: % (%)',
            NEW.id, SQLERRM, SQLSTATE;
    END;

    RETURN NULL;
END;
$fn$;;

-- The deadline arm must not kill a message that is mid-flight: a marked row is
-- resolved by the "delivery unknown" arm once its lease expires, not here.
CREATE OR REPLACE FUNCTION public.expire_trade_broadcasts()
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $fn$
DECLARE
    v_stale integer;
    v_unknown integer;
BEGIN
    WITH stale AS (
        UPDATE public.trade_broadcasts
           SET status = 'failed',
               error  = COALESCE(NULLIF(error, ''), 'stale: executed more than 2 minutes ago')
         WHERE status IN ('pending', 'sending')
           AND send_started_at IS NULL
           AND (deliver_by <= now() OR send_attempts >= 5)
        RETURNING 1
    )
    SELECT count(*) INTO v_stale FROM stale;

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

    RETURN v_stale + v_unknown;
END;
$fn$;

REVOKE ALL ON FUNCTION public.expire_trade_broadcasts() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.expire_trade_broadcasts() TO service_role;

NOTIFY pgrst, 'reload schema';
