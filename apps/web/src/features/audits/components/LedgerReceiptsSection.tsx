import type { LedgerReceipt } from '../api/fetch-ledger-receipts';

type Metrics = LedgerReceipt['metrics'];

function num(metrics: Metrics, key: string, digits: number): string {
    const value = metrics[key];
    return typeof value === 'number' ? value.toFixed(digits) : 'NA';
}

function statusOf(receipt: LedgerReceipt): { label: string; className: string } {
    if (receipt.passed === true) return { label: 'PASS', className: 'text-success' };
    if (receipt.passed === false) return { label: 'FAIL', className: 'text-danger' };
    return { label: 'INFO', className: 'text-info' };
}

function statsOf(receipt: LedgerReceipt): string[] {
    const m = receipt.metrics;
    if (receipt.dataset_source === 'daily_predictions') {
        return [
            `IC ${num(m, 'signal_ic_pearson', 4)}`,
            `Rank-IC ${num(m, 'signal_rank_ic_spearman', 4)}`,
            `Expected Rank-IC ${num(m, 'expected_return_rank_ic_spearman', 4)}`,
        ];
    }
    return [
        `Engine ${num(m, 'engine_return_pct', 2)}%`,
        `Oracle ${num(m, 'oracle_return_pct', 2)}%`,
        `Drift ${num(m, 'final_equity_drift_bps', 2)} bps`,
    ];
}

function slippageOf(receipt: LedgerReceipt): string {
    return receipt.slippage_bps === null ? 'NA' : `${receipt.slippage_bps} bps`;
}

/**
 * In-flow, read-only list of pre-materialized reconciliation and IC receipts. All numbers
 * come from the engine publisher; nothing is computed here.
 */
export function LedgerReceiptsSection({ receipts }: { receipts: LedgerReceipt[] }) {
    if (receipts.length === 0) {
        return <p className="text-xs font-normal text-voxel-muted">No receipts published yet.</p>;
    }

    return (
        <ul className="flex flex-col gap-4 min-w-0">
            {receipts.map((receipt) => {
                const status = statusOf(receipt);
                return (
                    <li key={receipt.id} className="voxel-trough flex flex-col gap-2 p-4 min-w-0">
                        <div className="flex flex-wrap items-baseline justify-between gap-2 min-w-0">
                            <span className="text-sm font-bold text-voxel-ink break-words min-w-0">
                                {receipt.subject_label}
                            </span>
                            <span
                                className={`text-sm font-bold whitespace-nowrap ${status.className}`}
                            >
                                {status.label}
                            </span>
                        </div>
                        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-xs font-normal text-voxel-muted min-w-0">
                            <span className="whitespace-nowrap">{receipt.dataset_source}</span>
                            <span className="whitespace-nowrap">{receipt.oracle_engine}</span>
                            <span className="whitespace-nowrap">{receipt.date_window}</span>
                            <span className="whitespace-nowrap">N={receipt.sample_size}</span>
                            <span className="whitespace-nowrap">{slippageOf(receipt)}</span>
                            <span className="break-all">{receipt.return_basis}</span>
                        </div>
                        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-xs font-normal text-voxel-ink min-w-0">
                            {statsOf(receipt).map((stat) => (
                                <span key={stat} className="whitespace-nowrap">
                                    {stat}
                                </span>
                            ))}
                        </div>
                    </li>
                );
            })}
        </ul>
    );
}
