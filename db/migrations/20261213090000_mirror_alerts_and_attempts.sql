-- 20261213090000_mirror_alerts_and_attempts.sql
--
-- 1. Mirror alerts ride the trade outbox: a lane-wide digest is not a trade, so it needs
--    a kind, a pre-rendered body and a leg list the close check can join.
-- 2. ERROR retries reuse the receipt's own client_order_id; a row count cannot see a
--    repeat on the same row, so the attempt counter lives on the row.
--
-- Additive only. No trigger change: enqueue_trade_broadcasts fires on trades inserts and
-- never sees these rows. deliver_by must be set explicitly (4 hours) because the live
-- default is now() + 2 minutes.
--
-- Rollback: DELETE alert rows, then drop the three columns and the attempts column.

ALTER TABLE public.trade_broadcasts
    ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'trade',
    ADD COLUMN IF NOT EXISTS body text,
    ADD COLUMN IF NOT EXISTS meta jsonb;

ALTER TABLE public.trade_broadcasts
    DROP CONSTRAINT IF EXISTS trade_broadcasts_kind_check;
ALTER TABLE public.trade_broadcasts
    ADD CONSTRAINT trade_broadcasts_kind_check CHECK (kind IN ('trade', 'mirror_alert'));

CREATE INDEX IF NOT EXISTS trade_broadcast_mirror_alert_idx
    ON public.trade_broadcasts (executed_at)
    WHERE kind = 'mirror_alert';

ALTER TABLE public.order_attestations
    ADD COLUMN IF NOT EXISTS attempts integer NOT NULL DEFAULT 1;

NOTIFY pgrst, 'reload schema';
