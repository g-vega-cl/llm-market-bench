export const MAX_LEDGER_PAGE = 10_000;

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
