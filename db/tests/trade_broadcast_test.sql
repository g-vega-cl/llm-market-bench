-- Behaviour tests for the trade broadcast outbox.
--
-- Runs against a THROWAWAY database: scripts/test_trade_broadcast.sh creates the
-- mock trading tables, applies both migrations, then runs this file with
-- ON_ERROR_STOP=1. Every assertion is a plpgsql ASSERT, so a regression fails the
-- script. Never point this at a real database: it truncates the outbox.

\set ON_ERROR_STOP on

TRUNCATE public.trade_broadcasts, public.trades CASCADE;

-- 1. An in-scope exit queues two rows, one per channel, and keeps its PnL.
DO $$
DECLARE
    v_id uuid;
    v_rows integer;
    v_pnl numeric;
BEGIN
    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, realized_pnl, executed_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'XLV', 'SELL', 13, 184.997455, 2404.97, 76.15309, now())
    RETURNING id INTO v_id;

    SELECT count(*) INTO v_rows FROM public.trade_broadcasts WHERE trade_id = v_id;
    ASSERT v_rows = 2, format('expected 2 outbox rows, got %s', v_rows);
    ASSERT (SELECT count(DISTINCT channel) FROM public.trade_broadcasts WHERE trade_id = v_id) = 2,
        'expected one row per channel';

    SELECT realized_pnl INTO v_pnl FROM public.trade_broadcasts WHERE trade_id = v_id LIMIT 1;
    ASSERT v_pnl = 76.15309, 'exit must keep realized_pnl';
END $$;

-- 2. An entry carrying a projected PnL stores NULL (the signal is the gate).
DO $$
DECLARE
    v_id uuid;
BEGIN
    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, realized_pnl, executed_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'AAPL', 'BUY', 10, 213.45, 2134.50, 99.99, now())
    RETURNING id INTO v_id;

    ASSERT (SELECT count(*) FROM public.trade_broadcasts WHERE trade_id = v_id AND realized_pnl IS NOT NULL) = 0,
        'entry rows must not publish a projected PnL';
END $$;

-- 3. Out of scope: archived owner, test_model, and anything older than 48h.
DO $$
DECLARE
    v_archived uuid;
    v_test uuid;
    v_id uuid;
BEGIN
    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, executed_at)
    VALUES ('33333333-3333-3333-3333-333333333333', 'ZZZ', 'BUY', 1, 1.00, 1.00, now()) RETURNING id INTO v_id;
    ASSERT (SELECT count(*) FROM public.trade_broadcasts WHERE trade_id = v_id) = 0, 'archived owner queued';

    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, executed_at)
    VALUES ('22222222-2222-2222-2222-222222222222', 'ZZZ', 'BUY', 1, 1.00, 1.00, now()) RETURNING id INTO v_id;
    ASSERT (SELECT count(*) FROM public.trade_broadcasts WHERE trade_id = v_id) = 0, 'test_model queued';

    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, executed_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'OLD', 'BUY', 1, 1.00, 1.00, now() - interval '50 hours')
    RETURNING id INTO v_id;
    ASSERT (SELECT count(*) FROM public.trade_broadcasts WHERE trade_id = v_id) = 0, 'a 50h-old row queued';
END $$;

-- 4. Two lots closed at the same instant are two events; a rebuild is not.
DO $$
DECLARE
    v_ts timestamptz := now();
    v_first uuid;
    v_second uuid;
BEGIN
    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, realized_pnl, executed_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'XLK', 'COVER', 14, 160.410165, 2245.74, 13.84733, v_ts)
    RETURNING id INTO v_first;
    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, realized_pnl, executed_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'XLK', 'COVER', 14, 160.410165, 2245.74, 8.52999, v_ts)
    RETURNING id INTO v_second;

    ASSERT (SELECT count(*) FROM public.trade_broadcasts WHERE trade_id = v_second) = 2,
        'the second lot was suppressed by the content key';

    -- rebuild: same content, new trade id
    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, realized_pnl, executed_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'XLK', 'COVER', 14, 160.410165, 2245.74, 8.52999, v_ts)
    RETURNING id INTO v_first;
    ASSERT (SELECT count(*) FROM public.trade_broadcasts WHERE trade_id = v_first) = 0,
        'a rebuilt trade must not queue again';
END $$;

-- 5. Claim returns each row once, and a canceled trade is not resurrected.
DO $$
DECLARE
    v_trade uuid;
    v_ids uuid[];
    v_first integer;
    v_second integer;
BEGIN
    TRUNCATE public.trade_broadcasts, public.trades;
    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, realized_pnl, executed_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'MSFT', 'SELL', 2, 400.00, 800.00, 10.00, now())
    RETURNING id INTO v_trade;

    SELECT array_agg(id) INTO v_ids FROM public.claim_trade_broadcasts('telegram', 5);
    SELECT cardinality(v_ids) INTO v_first;
    ASSERT v_first = 1, format('claim must return that portfolio''s telegram row only, got %s', v_first);

    SELECT cardinality(array_agg(id)) INTO v_second FROM public.claim_trade_broadcasts('telegram', 5);
    ASSERT COALESCE(v_second, 0) = 0, 'a second claim in the same lease must return nothing';

    DELETE FROM public.trades WHERE id = v_trade;
    ASSERT (SELECT count(*) FROM public.trade_broadcasts WHERE trade_id = v_trade AND status <> 'canceled') = 0,
        'a deleted trade must cancel pending and sending rows';

    -- a retry must not revive the canceled row
    PERFORM public.mark_trade_broadcast_attempt(v_ids, 'telegram', 1000, 'retry', false);
    ASSERT (SELECT count(*) FROM public.trade_broadcasts WHERE id = ANY (v_ids) AND status <> 'canceled') = 0,
        'mark_attempt resurrected a canceled row';
END $$;

-- 6. Sent is per channel; a 429 does not consume an attempt; the deadline is terminal.
DO $$
DECLARE
    v_trade uuid;
    v_telegram uuid;
    v_discord uuid;
BEGIN
    TRUNCATE public.trade_broadcasts, public.trades;
    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, realized_pnl, executed_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'NVDA', 'SELL', 1, 900.00, 900.00, 5.00, now())
    RETURNING id INTO v_trade;

    SELECT id INTO v_telegram FROM public.trade_broadcasts WHERE trade_id = v_trade AND channel = 'telegram';
    SELECT id INTO v_discord FROM public.trade_broadcasts WHERE trade_id = v_trade AND channel = 'discord';

    PERFORM public.mark_trade_broadcast_sent(ARRAY[v_telegram], 'telegram', '42');
    ASSERT (SELECT status FROM public.trade_broadcasts WHERE id = v_telegram) = 'sent', 'telegram not sent';
    ASSERT (SELECT status FROM public.trade_broadcasts WHERE id = v_discord) = 'pending', 'discord must be untouched';

    PERFORM public.mark_trade_broadcast_attempt(ARRAY[v_discord], 'discord', 30000, '429', false);
    ASSERT (SELECT send_attempts FROM public.trade_broadcasts WHERE id = v_discord) = 0,
        'a 429 must not charge a send attempt';
    ASSERT (SELECT status FROM public.trade_broadcasts WHERE id = v_discord) = 'pending',
        'a 429 must release the row back to pending';

    UPDATE public.trade_broadcasts SET deliver_by = now() - interval '1 minute' WHERE id = v_discord;
    PERFORM public.expire_trade_broadcasts();
    ASSERT (SELECT status FROM public.trade_broadcasts WHERE id = v_discord) = 'failed',
        'deliver_by must terminate the row';
END $$;

-- 7. A five-attempt row is not claimable and is failed by the sweep.
DO $$
DECLARE
    v_id uuid;
BEGIN
    TRUNCATE public.trade_broadcasts, public.trades;
    INSERT INTO public.trade_broadcasts (trade_id, channel, portfolio_id, owner_id, ticker, signal,
                                         quantity, price, executed_at, send_attempts)
    VALUES (gen_random_uuid(), 'telegram', '11111111-1111-1111-1111-111111111111', 'sys-picks-gpt-6-luna',
            'ZZZ', 'BUY', 1, 1.00, now(), 5)
    RETURNING id INTO v_id;

    ASSERT NOT EXISTS (SELECT 1 FROM public.claim_trade_broadcasts('telegram', 5) WHERE id = v_id),
        'a row at the attempt cap was claimed';

    PERFORM public.expire_trade_broadcasts();
    ASSERT (SELECT status FROM public.trade_broadcasts WHERE id = v_id) = 'failed', 'attempt cap not terminal';
END $$;

-- 8. Send-intent marker: a marked row is never re-claimed and is failed as
--    "delivery unknown" without waiting for deliver_by.
DO $$
DECLARE
    v_trade uuid;
    v_ids uuid[];
    v_marked integer;
    v_status text;
BEGIN
    TRUNCATE public.trade_broadcasts, public.trades;
    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, realized_pnl, executed_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'TSLA', 'SELL', 1, 400.00, 400.00, 2.00, now())
    RETURNING id INTO v_trade;

    SELECT array_agg(id) INTO v_ids FROM public.claim_trade_broadcasts('telegram', 5);
    ASSERT cardinality(v_ids) = 1, 'expected one telegram row';

    v_marked := public.mark_trade_broadcast_sending(v_ids, 'telegram');
    ASSERT v_marked = 1, format('mark_sending should mark 1 row, got %s', v_marked);
    ASSERT public.mark_trade_broadcast_sending(v_ids, 'telegram') = 0, 'a second mark must return 0';

    -- lease expires while the marker is set: must not be re-claimed
    UPDATE public.trade_broadcasts SET claimed_at = now() - interval '2 minutes' WHERE id = ANY (v_ids);
    ASSERT NOT EXISTS (SELECT 1 FROM public.claim_trade_broadcasts('telegram', 5) WHERE id = ANY (v_ids)),
        'a marked row was re-claimed';

    -- and the sweep must fail it without waiting for deliver_by (still +6h)
    ASSERT (SELECT deliver_by > now() FROM public.trade_broadcasts WHERE id = ANY (v_ids)),
        'precondition: the row is still inside the live window';
    PERFORM public.expire_trade_broadcasts();
    SELECT status INTO v_status FROM public.trade_broadcasts WHERE id = ANY (v_ids);
    ASSERT v_status = 'failed', format('marked row should be failed, got %s', v_status);
    ASSERT (SELECT error FROM public.trade_broadcasts WHERE id = ANY (v_ids)) = 'delivery unknown: not re-sent',
        'wrong error text';
END $$;

-- 9. The retry path must clear the marker, or the row can never send again.
DO $$
DECLARE
    v_trade uuid;
    v_ids uuid[];
BEGIN
    TRUNCATE public.trade_broadcasts, public.trades;
    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, realized_pnl, executed_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'META', 'SELL', 1, 500.00, 500.00, 3.00, now())
    RETURNING id INTO v_trade;

    SELECT array_agg(id) INTO v_ids FROM public.claim_trade_broadcasts('telegram', 5);
    PERFORM public.mark_trade_broadcast_sending(v_ids, 'telegram');
    PERFORM public.mark_trade_broadcast_attempt(v_ids, 'telegram', 30000, '429', false);

    ASSERT (SELECT send_started_at IS NULL AND status = 'pending' FROM public.trade_broadcasts WHERE id = ANY (v_ids)),
        'mark_attempt must clear the marker and return the row to pending';

    UPDATE public.trade_broadcasts SET next_attempt_at = now() - interval '1 second' WHERE id = ANY (v_ids);
    SELECT array_agg(id) INTO v_ids FROM public.claim_trade_broadcasts('telegram', 5);
    ASSERT cardinality(v_ids) = 1, 'the retried row must be claimable again';
    ASSERT public.mark_trade_broadcast_sending(v_ids, 'telegram') = 1, 'the retried row must be markable again';
END $$;

-- 10. A release must never touch a row another sender has marked.
DO $$
DECLARE
    v_trade uuid;
    v_ids uuid[];
    v_marked uuid;
    v_other uuid;
BEGIN
    TRUNCATE public.trade_broadcasts, public.trades;
    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, realized_pnl, executed_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'AMD', 'SELL', 1, 150.00, 150.00, 1.00, now())
    RETURNING id INTO v_trade;

    SELECT id INTO v_marked FROM public.trade_broadcasts WHERE trade_id = v_trade AND channel = 'telegram';
    SELECT id INTO v_other FROM public.trade_broadcasts WHERE trade_id = v_trade AND channel = 'discord';

    PERFORM public.claim_trade_broadcasts('telegram', 5);
    PERFORM public.mark_trade_broadcast_sending(ARRAY[v_marked], 'telegram');

    ASSERT public.release_trade_broadcasts(ARRAY[v_marked], 'telegram') = 0, 'release touched a marked row';
    ASSERT (SELECT status FROM public.trade_broadcasts WHERE id = v_marked) = 'sending',
        'a marked row must stay sending';
END $$;

-- 11. A partial mark marks nothing at all.
DO $$
DECLARE
    v_trade uuid;
    v_ids uuid[];
    v_all uuid[];
BEGIN
    TRUNCATE public.trade_broadcasts, public.trades;
    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, realized_pnl, executed_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'NFLX', 'SELL', 1, 600.00, 600.00, 4.00, now())
    RETURNING id INTO v_trade;

    SELECT array_agg(id) INTO v_all FROM public.claim_trade_broadcasts('telegram', 5);
    v_ids := ARRAY[v_all[1], gen_random_uuid()];   -- one claimable row, one that does not exist

    ASSERT public.mark_trade_broadcast_sending(v_ids, 'telegram') = 0, 'partial mark must return 0';
    ASSERT (SELECT send_started_at IS NULL FROM public.trade_broadcasts WHERE id = v_all[1]),
        'a partial mark left a row marked';
END $$;

-- 12. Two-minute live window: an old trade queues nothing, and a queued row that
--     outlives the window is failed as stale without being sent.
DO $$
DECLARE
    v_trade uuid;
    v_rows integer;
    v_status text;
    v_error text;
BEGIN
    TRUNCATE public.trade_broadcasts, public.trades;
    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, realized_pnl, executed_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'IBM', 'SELL', 1, 200.00, 200.00, 1.00, now() - interval '5 minutes')
    RETURNING id INTO v_trade;

    SELECT count(*) INTO v_rows FROM public.trade_broadcasts WHERE trade_id = v_trade;
    ASSERT v_rows = 0, format('a 5-minute-old trade queued %s rows', v_rows);

    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, realized_pnl, executed_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'ORCL', 'SELL', 1, 180.00, 180.00, 2.00, now())
    RETURNING id INTO v_trade;

    ASSERT (SELECT count(*) FROM public.trade_broadcasts WHERE trade_id = v_trade) = 2,
        'a fresh trade must still queue both channels';

    -- push it past the window: claim must refuse it, the sweep must fail it
    UPDATE public.trade_broadcasts SET deliver_by = now() - interval '1 second' WHERE trade_id = v_trade;
    ASSERT NOT EXISTS (SELECT 1 FROM public.claim_trade_broadcasts('telegram', 5) WHERE trade_id = v_trade),
        'a stale row was claimed';

    PERFORM public.expire_trade_broadcasts();
    SELECT status, error INTO v_status, v_error
      FROM public.trade_broadcasts WHERE trade_id = v_trade AND channel = 'telegram';
    ASSERT v_status = 'failed', format('stale row should be failed, got %s', v_status);
    ASSERT v_error = 'stale: executed more than 2 minutes ago', format('wrong stale error: %s', v_error);
END $$;

-- 13. The window is anchored to execution, not to the write.
DO $$
DECLARE
    v_trade uuid;
BEGIN
    INSERT INTO public.trades (portfolio_id, ticker, signal, quantity, price, total_cost, realized_pnl, executed_at)
    VALUES ('11111111-1111-1111-1111-111111111111', 'SAP', 'BUY', 1, 90.00, 90.00, NULL, now())
    RETURNING id INTO v_trade;

    ASSERT (SELECT bool_and(deliver_by - executed_at = interval '2 minutes')
              FROM public.trade_broadcasts WHERE trade_id = v_trade),
        'deliver_by must be executed_at + 2 minutes, not the write clock';
END $$;
