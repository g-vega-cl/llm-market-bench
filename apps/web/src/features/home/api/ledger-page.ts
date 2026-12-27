export const MAX_LEDGER_PAGE = 10_000;

export type LiveTraderLedgerFilter = 'all' | 'auto-go' | 'Jev' | 'exits';
export type LiveTraderLedgerFilterParam = 'auto-go' | 'jev' | 'exits';

export function normalizeLedgerFilter(raw: unknown): LiveTraderLedgerFilter {
    if (typeof raw !== 'string') return 'all';
    switch (raw.trim().toLowerCase()) {
        case 'auto-go':
            return 'auto-go';
        case 'jev':
            return 'Jev';
        case 'exits':
            return 'exits';
        default:
            return 'all';
    }
}

export function ledgerFilterToParam(
    filter: LiveTraderLedgerFilter,
): LiveTraderLedgerFilterParam | undefined {
    if (filter === 'auto-go') return 'auto-go';
    if (filter === 'Jev') return 'jev';
    if (filter === 'exits') return 'exits';
    return undefined;
}

export function normalizeLedgerPage(raw: unknown): number {
    const value =
        typeof raw === 'number'
            ? raw
            : typeof raw === 'string' && raw.trim() !== ''
              ? Number(raw)
              : Number.NaN;
    if (!Number.isInteger(value) || value < 1) return 1;
    return Math.min(value, MAX_LEDGER_PAGE);
}
