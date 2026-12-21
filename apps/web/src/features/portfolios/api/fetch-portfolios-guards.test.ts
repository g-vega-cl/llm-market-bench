import { expect, test, vi } from 'vitest';

interface MockSupabaseChain {
    [key: string]: ReturnType<typeof vi.fn>;
}

let mockSupabaseClient: MockSupabaseChain | null = null;

vi.mock('~/lib/db', () => ({
    getDbServerClient: vi.fn(() => mockSupabaseClient),
}));

import { fetchAllActivePortfolioPerformance, fetchTrades } from './fetch-portfolios';

test('fetchAllActivePortfolioPerformance computes endDate as max date across all books', async () => {
    const mockPortfolios = [
        { id: 'short-book', owner_id: 'gemini-3.5-flash-lite', total_equity: 15000 },
        { id: 'fresh-book', owner_id: 'deepseek-flash', total_equity: 10000 },
    ];
    const mockPerformance = [
        { portfolio_id: 'short-book', date: '2026-06-10', total_equity: 15000 },
        { portfolio_id: 'fresh-book', date: '2026-06-15', total_equity: 10000 },
    ];

    // biome-ignore lint/suspicious/noExplicitAny: mock client needs to be typed as any
    const mockClient: any = {
        from: vi.fn((table: string) => {
            if (table === 'portfolios') {
                return {
                    select: vi.fn(() => ({
                        order: vi.fn(() => Promise.resolve({ data: mockPortfolios, error: null })),
                    })),
                };
            }
            return {
                select: vi.fn(() => ({
                    in: vi.fn(() => ({
                        order: vi.fn(() => Promise.resolve({ data: mockPerformance, error: null })),
                    })),
                })),
            };
        }),
    };
    mockSupabaseClient = mockClient;

    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-06-15T12:00:00Z'));
    const result = await fetchAllActivePortfolioPerformance(30);
    vi.useRealTimers();

    expect(result.endDate).toBe('2026-06-15');
});

test('fetchTrades projects explicit columns without reasoning_trace and queries decisions by id/trade_id only', async () => {
    let tradesSelect = '';
    const decisionInCols: string[] = [];
    const makeTableChain = (table: string, rows: unknown[]) => {
        const c = {
            select: vi.fn((cols: string) => {
                if (table === 'trades') tradesSelect = cols;
                return c;
            }),
            eq: vi.fn(() => c),
            in: vi.fn((col: string) => {
                if (table === 'decisions') decisionInCols.push(col);
                return c;
            }),
            order: vi.fn(() => c),
            range: vi.fn(() => Promise.resolve({ data: rows, error: null })),
            limit: vi.fn(() => Promise.resolve({ data: rows, error: null })),
        };
        return c;
    };
    mockSupabaseClient = {
        from: vi.fn((table: string) => {
            if (table === 'trades') {
                return makeTableChain(table, [
                    {
                        id: 't-1',
                        portfolio_id: 'pid-1',
                        ticker: 'MSFT',
                        signal: 'BUY',
                        executed_at: '2026-12-19T14:30:00Z',
                        reasoning: null,
                        decision_id: 'd-1',
                    },
                ]);
            }
            if (table === 'decisions') {
                return makeTableChain(table, [
                    {
                        id: 'd-1',
                        ticker: 'MSFT',
                        signal: 'BUY',
                        reasoning: 'Exact decision join',
                        trade_id: 't-1',
                        created_at: '2026-12-19T14:29:00Z',
                        metadata: null,
                    },
                ]);
            }
            return makeTableChain(table, []);
        }),
    } as unknown as MockSupabaseChain;

    const result = await fetchTrades('pid-1');
    expect(tradesSelect).not.toBe('*');
    expect(tradesSelect).not.toContain('reasoning_trace');
    expect(decisionInCols).not.toContain('ticker');
    expect(decisionInCols).toContain('id');
    expect(decisionInCols).toContain('trade_id');
    expect(result[0]?.reasoning).toBe('Exact decision join');
    expect(result[0]?.reasoning_trace).toBeNull();
});
