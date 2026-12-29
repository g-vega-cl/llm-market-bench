import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchArenaPayload } from './fetch-arena-data';

const mockFrom = vi.fn();

vi.mock('~/lib/db', () => ({
    getDbServerClient: () => ({
        from: mockFrom,
    }),
}));

function makeQueryChain(resolved: { data: unknown; error: unknown }) {
    const chain = {
        select: vi.fn().mockReturnThis(),
        lte: vi.fn().mockReturnThis(),
        gte: vi.fn().mockReturnThis(),
        in: vi.fn().mockReturnThis(),
        order: vi.fn().mockReturnThis(),
        limit: vi.fn().mockReturnThis(),
        range: vi.fn().mockReturnThis(),
        // biome-ignore lint/suspicious/noThenProperty: Supabase query builders are thenables
        then: (onFulfilled: (v: unknown) => unknown) => Promise.resolve(resolved).then(onFulfilled),
    };
    return chain;
}

describe('fetchArenaPayload trade pagination', () => {
    beforeEach(() => {
        vi.clearAllMocks();
    });

    it('paginates non-live fills across the full window instead of truncating at 1200 rows', async () => {
        const allTradeRows = Array.from({ length: 1250 }, (_, i) => ({
            id: `tr-${String(i).padStart(4, '0')}`,
            portfolio_id: 'p1',
            ticker: 'SPY',
            signal: 'BUY',
            quantity: 1,
            price: 500,
            executed_at: new Date(Date.UTC(2026, 9, 2, 15, 0, 0) - i * 60_000).toISOString(),
            alpaca_status: 'FILLED',
            alpaca_order_id: `alp-${i}`,
            decision_id: null,
        }));
        const tradeRangeCalls: Array<[number, number]> = [];

        mockFrom.mockImplementation((table: string) => {
            if (table === 'trades') {
                let sliceStart = 0;
                let sliceEnd = allTradeRows.length;
                const chain = makeQueryChain({ data: [], error: null });
                chain.select = vi.fn(() => chain);
                chain.in = vi.fn(() => chain);
                chain.gte = vi.fn(() => chain);
                chain.order = vi.fn(() => chain);
                chain.limit = vi.fn((n: number) => {
                    sliceStart = 0;
                    sliceEnd = n;
                    return chain;
                });
                chain.range = vi.fn((from: number, to: number) => {
                    sliceStart = from;
                    sliceEnd = to + 1;
                    tradeRangeCalls.push([from, to]);
                    return chain;
                });
                // biome-ignore lint/suspicious/noThenProperty: Supabase query builders are thenables
                chain.then = (onFulfilled: (v: unknown) => unknown) =>
                    Promise.resolve({
                        data: allTradeRows.slice(sliceStart, sliceEnd),
                        error: null,
                    }).then(onFulfilled);
                return chain;
            }
            if (table === 'portfolios') {
                return makeQueryChain({
                    data: [{ id: 'p1', owner_id: 'google/gemini-flash-lite' }],
                    error: null,
                });
            }
            return makeQueryChain({ data: [], error: null });
        });

        const payload = await fetchArenaPayload({
            comparison: {
                portfolios: [
                    {
                        portfolioId: 'p1',
                        ownerId: 'google/gemini-flash-lite',
                        performance: [
                            { date: '2026-10-01', value: 0, totalEquity: 10000 },
                            { date: '2026-10-02', value: 3, totalEquity: 10300 },
                        ],
                    },
                ],
                startDate: '2026-10-01',
                endDate: '2026-10-02',
                benchmarkData: {
                    SPY: [
                        { date: '2026-10-01', price: 500 },
                        { date: '2026-10-02', price: 505 },
                    ],
                },
            },
            trustAudits: {},
        });

        expect(payload.trades).toHaveLength(1250);
        expect(payload.trades[1249]?.id).toBe('tr-1249');
        expect(tradeRangeCalls.length).toBeGreaterThan(1);
    });
});
