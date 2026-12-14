import { describe, expect, it, vi } from 'vitest';

let mockSupabaseClient: Record<string, unknown> | null = null;
vi.mock('~/lib/db', () => ({
    getDbServerClient: vi.fn(() => mockSupabaseClient),
}));

import { fetchLatestMarketFeeling } from './fetch-barometer';

describe('fetchLatestMarketFeeling', () => {
    it('queries market_feeling table ordered by created_at desc with limit 1', async () => {
        const queriedTables: string[] = [];
        const limitValues: number[] = [];
        const fromSpy = vi.fn().mockImplementation((table: string) => {
            queriedTables.push(table);
            return {
                select: vi.fn().mockReturnThis(),
                order: vi.fn().mockReturnThis(),
                limit: vi.fn().mockImplementation((limit: number) => {
                    limitValues.push(limit);
                    return Promise.resolve({ data: [{ sentiment_label: 'Bullish' }], error: null });
                }),
            };
        });

        mockSupabaseClient = { from: fromSpy };

        const result = await fetchLatestMarketFeeling();
        expect(queriedTables).toEqual(['market_feeling']);
        expect(limitValues).toEqual([1]);
        expect(result).toEqual({ sentiment_label: 'Bullish' });
    });
});
