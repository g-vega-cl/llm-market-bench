-- Pre-materialized offline reconciliation receipts shown on /audits.
--
-- apps/engine/scripts/publish_ledger_receipts.py re-derives each receipt from the
-- recorded ledgers (strategy_recipes, recipe_execution_queue backtests,
-- daily_predictions) and upserts one row per (dataset_source, subject_key). The web
-- layer only reads and renders these rows; it never recomputes anything.

CREATE TABLE IF NOT EXISTS public.ledger_reconciliation_receipts (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dataset_source  TEXT NOT NULL CHECK (dataset_source IN ('live_recipe_paper', 'recipe_backtest', 'daily_predictions')),
    subject_key     TEXT NOT NULL,
    subject_label   TEXT NOT NULL DEFAULT '',
    oracle_engine   TEXT NOT NULL,
    date_window     TEXT NOT NULL DEFAULT 'NA',
    sample_size     INTEGER NOT NULL DEFAULT 0,
    slippage_bps    NUMERIC,
    return_basis    TEXT NOT NULL DEFAULT 'NA',
    hold_handling   TEXT NOT NULL DEFAULT 'NA',
    -- NULL for IC receipts, which report a statistic rather than a pass/fail check.
    passed          BOOLEAN,
    metrics         JSONB NOT NULL DEFAULT '{}'::jsonb,
    audited_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (dataset_source, subject_key)
);

COMMENT ON TABLE public.ledger_reconciliation_receipts IS
    'Offline ledger reconciliation and IC receipts, written only by the engine publisher; read-only on the public surface.';

CREATE INDEX IF NOT EXISTS idx_ledger_receipts_audited
    ON public.ledger_reconciliation_receipts (audited_at DESC);

ALTER TABLE public.ledger_reconciliation_receipts ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS ledger_receipts_public_read ON public.ledger_reconciliation_receipts;
CREATE POLICY ledger_receipts_public_read
    ON public.ledger_reconciliation_receipts FOR SELECT
    TO anon, authenticated
    USING (true);

DROP POLICY IF EXISTS ledger_receipts_service_write ON public.ledger_reconciliation_receipts;
CREATE POLICY ledger_receipts_service_write
    ON public.ledger_reconciliation_receipts FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

GRANT SELECT ON public.ledger_reconciliation_receipts TO anon, authenticated;
GRANT ALL ON public.ledger_reconciliation_receipts TO service_role;
