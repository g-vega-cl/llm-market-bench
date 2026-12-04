import { describe, expect, it, vi } from 'vitest';

const mockFrom = vi.fn();

vi.mock('~/lib/db', () => ({
    getDbBrowserClient: () => ({ from: mockFrom }),
}));

const { fetchLedgerReceipts } = await import('./fetch-ledger-receipts');

function chainResolving(result: { data: unknown; error: unknown }) {
    const chain = Promise.resolve(result) as unknown as Record<string, unknown>;
    for (const method of ['select', 'order', 'limit']) {
        chain[method] = vi.fn(() => chain);
    }
    return chain;
}

describe('fetchLedgerReceipts', () => {
    it('reads the pre-materialized table newest first with a hard limit', async () => {
        const chain = chainResolving({
            data: [{ id: 'r1', dataset_source: 'live_recipe_paper' }],
            error: null,
        });
        mockFrom.mockReturnValue(chain);

        const rows = await fetchLedgerReceipts();

        expect(mockFrom).toHaveBeenCalledWith('ledger_reconciliation_receipts');
        expect(chain.order).toHaveBeenCalledWith('audited_at', { ascending: false });
        expect(chain.limit).toHaveBeenCalledWith(200);
        expect(rows).toHaveLength(1);
    });

    it('returns an empty list when the table is empty or null', async () => {
        mockFrom.mockReturnValue(chainResolving({ data: null, error: null }));
        expect(await fetchLedgerReceipts()).toEqual([]);
    });

    it('throws the database error so the page can show its own failure state', async () => {
        mockFrom.mockReturnValue(chainResolving({ data: null, error: new Error('boom') }));
        await expect(fetchLedgerReceipts()).rejects.toThrow('boom');
    });
});
