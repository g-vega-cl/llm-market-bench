-- 20261209190000_archive_three_superseded_agent_books.sql
--
-- Three agent portfolios were replaced in models.json and then liquidated to flat
-- cash on 2026-12-09 (gpt-5.6-luna -> gpt-6-luna, MiniMax-M3 -> MiniMax-M3.1-Flash,
-- deepseek-v4-flash -> deepseek-flash). They are declared archived so the marks loop
-- stops writing a flat snapshot for them every session.
--
-- The leaderboard view (20261119120000) and the metrics RPC (20261125020000) already
-- exclude these three as "superseded", so only the trade-broadcast guard has to learn
-- the new ids: an archived owner is a record, not a live feed. Replaces the enqueue
-- guard from 20261205150000 with the same body and the enlarged array; no new table.
--
-- Parity: apps/engine/tests/test_trade_broadcast_scope.py reads the newest migration
-- carrying the archived_owner_ids markers and asserts it equals
-- packages/config/models.json (ARCHIVED_PORTFOLIO_OWNER_IDS).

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
            'sys-daily-spy-close-jev-four-regime-champion',
            'gpt-5.6-luna',
            'MiniMax-M3',
            'deepseek-v4-flash'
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
$fn$;

REVOKE ALL ON FUNCTION public.enqueue_trade_broadcasts() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.enqueue_trade_broadcasts() TO service_role;

NOTIFY pgrst, 'reload schema';
