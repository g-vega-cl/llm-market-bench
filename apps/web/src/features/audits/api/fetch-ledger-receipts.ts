import { getDbBrowserClient } from '~/lib/db';

const RECEIPT_LIMIT = 200;

export type LedgerReceiptSource = 'live_recipe_paper' | 'recipe_backtest' | 'daily_predictions';

export interface LedgerReceipt {
    id: string;
    dataset_source: LedgerReceiptSource;
    subject_key: string;
    subject_label: string;
    oracle_engine: string;
    date_window: string;
    sample_size: number;
    slippage_bps: number | null;
    return_basis: string;
    hold_handling: string;
    /** null for IC receipts, which report a statistic rather than a pass/fail check. */
    passed: boolean | null;
    metrics: Record<string, number | string | boolean | null>;
    audited_at: string;
}

/** Read pre-materialized receipts written by apps/engine/scripts/publish_ledger_receipts.py. */
export async function fetchLedgerReceipts(): Promise<LedgerReceipt[]> {
    const supabase = getDbBrowserClient();
    const { data, error } = await supabase
        .from('ledger_reconciliation_receipts')
        .select('*')
        .order('audited_at', { ascending: false })
        .limit(RECEIPT_LIMIT);

    if (error) throw error;
    return (data ?? []) as unknown as LedgerReceipt[];
}
