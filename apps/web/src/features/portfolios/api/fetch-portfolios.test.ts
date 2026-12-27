import { expect, test, vi } from 'vitest';

interface PriceHistoryRecord {
    ticker: string;
    price: number;
    fetched_at: string;
}

interface MockSupabaseChain {
    [key: string]: ReturnType<typeof vi.fn>;
}

let mockSupabaseClient: MockSupabaseChain | null = null;

vi.mock('~/lib/db', () => ({
    getDbServerClient: vi.fn(() => mockSupabaseClient),
}));

import {
    COMPARISON_CACHE_TTL_MS,
    clearComparisonPayloadCache,
    fetchAllActivePortfolioPerformance,
    fetchBenchmarkHistory,
    fetchCachedComparisonData,
    fetchLatestBenchmarkQuote,
    fetchPortfolioModelEpoch,
    fetchPortfolios,
    fetchPositions,
    fetchTrades,
} from './fetch-portfolios';

vi.mock('../lib/config', () => ({
    getActiveOwnerIds: vi.fn(() => ['gemini-3.5-flash-lite', 'deepseek-v4-pro']),
    isActiveOwnerId: vi.fn(
        (id) =>
            Boolean(id) &&
            (id.startsWith('sys-') || ['gemini-3.5-flash-lite', 'deepseek-v4-pro'].includes(id)),
    ),
    isAutoresearchPortfolio: vi.fn((id) =>
        ['gemini-3.5-flash-lite', 'deepseek-v4-pro'].includes(id),
    ),
    isSystemPortfolio: vi.fn((id) => (id ? id.startsWith('sys-') : false)),
    isSwarmPortfolio: vi.fn(
        (id, cohort) => cohort === 'swarm' || Boolean(id?.toLowerCase().startsWith('swarm-')),
    ),
    normalizeOwnerId: vi.fn((id) => id.toLowerCase().replace(/\s+/g, '-')),
}));

function createMockSupabaseClient(mockData: PriceHistoryRecord[]): MockSupabaseChain {
    let callCount = 0;
    const chain: MockSupabaseChain = {
        range: vi.fn(() => {
            if (callCount === 0) {
                callCount++;
                return Promise.resolve({ data: mockData, error: null });
            }
            return Promise.resolve({ data: [], error: null });
        }),
        order: vi.fn(() => chain),
        lte: vi.fn(() => chain),
        gte: vi.fn(() => chain),
        in: vi.fn(() => chain),
        select: vi.fn(() => chain),
        from: vi.fn(() => chain),
    };

    return chain;
}

test('fetchBenchmarkHistory deduplicates by date keeping latest price', async () => {
    const mockClient = createMockSupabaseClient([
        { ticker: 'SPY', price: 100.0, fetched_at: '2024-01-01T10:00:00Z' },
        { ticker: 'SPY', price: 101.5, fetched_at: '2024-01-01T14:30:00Z' },
        { ticker: 'SPY', price: 102.0, fetched_at: '2024-01-02T10:00:00Z' },
    ]);
    mockSupabaseClient = mockClient;

    const result = await fetchBenchmarkHistory(['SPY'], '2024-01-01', '2024-01-02');

    expect(mockClient.from).toHaveBeenCalledWith('price_history');

    expect(result.SPY).toHaveLength(2);
    expect(result.SPY[0].date).toBe('2024-01-01');
    // Should keep the later price from the same day
    expect(result.SPY[0].price).toBe(101.5);
    expect(result.SPY[1].date).toBe('2024-01-02');
    expect(result.SPY[1].price).toBe(102.0);
});

test('fetchBenchmarkHistory returns empty object for empty tickers', async () => {
    mockSupabaseClient = createMockSupabaseClient([]);
    const result = await fetchBenchmarkHistory([], '2024-01-01', '2024-01-02');
    expect(result).toEqual({});
});

test('fetchBenchmarkHistory keeps only last price per day for multiple tickers', async () => {
    const mockClient = createMockSupabaseClient([
        { ticker: 'SPY', price: 100.0, fetched_at: '2024-01-01T10:00:00Z' },
        { ticker: 'SPY', price: 101.0, fetched_at: '2024-01-01T15:00:00Z' },
        { ticker: 'QQQ', price: 200.0, fetched_at: '2024-01-01T10:00:00Z' },
        { ticker: 'QQQ', price: 202.0, fetched_at: '2024-01-01T15:00:00Z' },
    ]);
    mockSupabaseClient = mockClient;

    const result = await fetchBenchmarkHistory(['SPY', 'QQQ'], '2024-01-01', '2024-01-01');

    expect(result.SPY).toHaveLength(1);
    expect(result.SPY[0].price).toBe(101.0);
    expect(result.QQQ).toHaveLength(1);
    expect(result.QQQ[0].price).toBe(202.0);
});

test('fetchPortfolios tags portfolios with is_autoresearch correctly', async () => {
    const mockData = [
        { id: '1', owner_id: 'gemini-3.5-flash-lite', total_equity: 10000, cash_balance: 5000 },
        { id: '2', owner_id: 'deepseek-v4-pro', total_equity: 12000, cash_balance: 6000 },
        { id: '3', owner_id: 'gpt-5.4-nano', total_equity: 8000, cash_balance: 4000 },
    ];

    const chain = {
        order: vi.fn(() => Promise.resolve({ data: mockData, error: null })),
        select: vi.fn(() => chain),
        from: vi.fn(() => chain),
    };
    mockSupabaseClient = chain as unknown as MockSupabaseChain;

    const result = await fetchPortfolios();

    expect(result).toHaveLength(3);
    expect(result.find((p) => p.owner_id === 'gemini-3.5-flash-lite')?.is_autoresearch).toBe(true);
    expect(result.find((p) => p.owner_id === 'deepseek-v4-pro')?.is_autoresearch).toBe(true);
    expect(result.find((p) => p.owner_id === 'gpt-5.4-nano')?.is_autoresearch).toBe(false);
});

test('fetchAllActivePortfolioPerformance does not restrict older portfolios when a new portfolio starts today', async () => {
    const mockPortfolios = [
        { id: 'old-id', owner_id: 'gemini-3.5-flash-lite', total_equity: 10000 },
        { id: 'new-id', owner_id: 'deepseek-v4-pro', total_equity: 12000 },
    ];
    const mockPerformance = [
        { portfolio_id: 'old-id', date: '2026-06-05', total_equity: 9000 },
        { portfolio_id: 'old-id', date: '2026-06-08', total_equity: 9500 },
        { portfolio_id: 'old-id', date: '2026-06-12', total_equity: 9800 },
        { portfolio_id: 'old-id', date: '2026-06-15', total_equity: 10000 },
        { portfolio_id: 'new-id', date: '2026-06-15', total_equity: 12000 },
    ];

    // biome-ignore lint/suspicious/noExplicitAny: mock client needs to be typed as any to mock Supabase methods dynamically
    const mockClient: any = {
        from: vi.fn((table) => {
            if (table === 'portfolios') {
                return {
                    select: vi.fn(() => ({
                        order: vi.fn(() => Promise.resolve({ data: mockPortfolios, error: null })),
                    })),
                };
            }
            if (table === 'portfolio_performance') {
                return {
                    select: vi.fn(() => ({
                        in: vi.fn(() => ({
                            order: vi.fn(() =>
                                Promise.resolve({ data: mockPerformance, error: null }),
                            ),
                        })),
                    })),
                };
            }
            return mockClient;
        }),
    };
    mockSupabaseClient = mockClient;

    const mockDate = new Date('2026-06-15T12:00:00Z');
    vi.useFakeTimers();
    vi.setSystemTime(mockDate);

    const result = await fetchAllActivePortfolioPerformance(7); // 7 days window

    vi.useRealTimers();

    expect(result.portfolios).toHaveLength(2);

    const oldPortfolio = result.portfolios.find((p) => p.portfolioId === 'old-id');
    const newPortfolio = result.portfolios.find((p) => p.portfolioId === 'new-id');

    expect(oldPortfolio).toBeDefined();
    expect(newPortfolio).toBeDefined();

    expect(result.startDate).toBe('2026-06-08');
    expect(oldPortfolio?.performance).toHaveLength(3);
    expect(oldPortfolio?.performance[0].date).toBe('2026-06-08');
    expect(newPortfolio?.performance).toHaveLength(1);
});

test('fetchAllActivePortfolioPerformance includes system portfolios starting with sys-', async () => {
    const mockPortfolios = [
        { id: 'old-id', owner_id: 'gemini-3.5-flash-lite', total_equity: 10000 },
        { id: 'sys-id', owner_id: 'sys-daily-spy-deepseek-flash', total_equity: 9815 },
        { id: 'retired-id', owner_id: 'retired-model', total_equity: 5000 },
    ];
    const mockPerformance = [
        { portfolio_id: 'old-id', date: '2026-06-15', total_equity: 10000 },
        { portfolio_id: 'sys-id', date: '2026-06-15', total_equity: 9815 },
    ];

    // biome-ignore lint/suspicious/noExplicitAny: mock client needs to be typed as any
    const mockClient: any = {
        from: vi.fn((table) => {
            if (table === 'portfolios') {
                return {
                    select: vi.fn(() => ({
                        order: vi.fn(() => Promise.resolve({ data: mockPortfolios, error: null })),
                    })),
                };
            }
            if (table === 'portfolio_performance') {
                return {
                    select: vi.fn(() => ({
                        in: vi.fn(() => ({
                            order: vi.fn(() =>
                                Promise.resolve({ data: mockPerformance, error: null }),
                            ),
                        })),
                    })),
                };
            }
            return mockClient;
        }),
    };
    mockSupabaseClient = mockClient;

    const mockDate = new Date('2026-06-15T12:00:00Z');
    vi.useFakeTimers();
    vi.setSystemTime(mockDate);

    const result = await fetchAllActivePortfolioPerformance(7);

    vi.useRealTimers();

    expect(result.portfolios.some((p) => p.portfolioId === 'sys-id')).toBe(true);
});

test('fetchBenchmarkHistory paginates multiple pages when data length is equal to limit', async () => {
    const page1Data: PriceHistoryRecord[] = Array.from({ length: 1000 }, (_, i) => ({
        ticker: 'SPY',
        price: 100.0 + i,
        fetched_at: new Date(
            new Date('2024-01-01T12:00:00Z').getTime() + i * 24 * 60 * 60 * 1000,
        ).toISOString(),
    }));

    const page2Data: PriceHistoryRecord[] = [
        { ticker: 'SPY', price: 2000.0, fetched_at: '2027-01-01T12:00:00Z' },
    ];

    let callCount = 0;
    const chain: MockSupabaseChain = {
        range: vi.fn(() => {
            if (callCount === 0) {
                callCount++;
                return Promise.resolve({ data: page1Data, error: null });
            } else if (callCount === 1) {
                callCount++;
                return Promise.resolve({ data: page2Data, error: null });
            }
            return Promise.resolve({ data: [], error: null });
        }),
        order: vi.fn(() => chain),
        lte: vi.fn(() => chain),
        gte: vi.fn(() => chain),
        in: vi.fn(() => chain),
        select: vi.fn(() => chain),
        from: vi.fn(() => chain),
    };
    mockSupabaseClient = chain;

    const result = await fetchBenchmarkHistory(['SPY'], '2024-01-01', '2027-01-01');

    expect(chain.range).toHaveBeenCalledTimes(2);
    expect(result.SPY).toHaveLength(1001);
    expect(result.SPY[0].price).toBe(100.0);
    expect(result.SPY[1000].price).toBe(2000.0);
});

test('fetchPositions merges long positions and open short trades with correct side and PnL', async () => {
    const mockLongPositions = [
        {
            position_id: 'pos-1',
            portfolio_id: 'pid-1',
            owner_id: 'sys-sector-ls-30d',
            ticker: 'XLK',
            quantity: 10,
            average_cost_basis: 100,
            current_price: 110,
            price_fetched_at: '2026-10-01T12:00:00Z',
            unrealized_pnl_usd: 100,
            unrealized_pnl_pct: 10,
        },
    ];

    const mockShortTrades = [
        {
            id: 'trade-short-1',
            portfolio_id: 'pid-1',
            ticker: 'XLE',
            quantity: 20,
            price: 80,
            signal: 'SHORT',
            realized_pnl: null,
            executed_at: '2026-10-01T13:30:00Z',
        },
    ];

    const mockMarketCache = [
        {
            ticker: 'XLE',
            price: 75,
            fetched_at: '2026-10-02T12:00:00Z',
        },
    ];

    const mockDecisions = [
        {
            ticker: 'XLK',
            model_name: 'sys-sector-ls-30d',
            reasoning: 'Strong tech momentum',
            signal: 'BUY',
            created_at: '2026-10-01T12:00:00Z',
            trade_id: 'trade-long-1',
        },
        {
            ticker: 'XLK',
            model_name: 'other-model',
            reasoning: 'Must not leak from another portfolio',
            signal: 'BUY',
            created_at: '2026-10-01T13:00:00Z',
            trade_id: 'trade-other',
        },
    ];

    const client: MockSupabaseChain = {
        from: vi.fn((table: string) => {
            if (table === 'position_pnl') {
                return {
                    select: vi.fn(() => ({
                        eq: vi.fn(() => ({
                            order: vi.fn(() =>
                                Promise.resolve({ data: mockLongPositions, error: null }),
                            ),
                        })),
                    })),
                };
            }
            if (table === 'trades') {
                return {
                    select: vi.fn(() => ({
                        eq: vi.fn(() => ({
                            in: vi.fn(() => ({
                                order: vi.fn(() =>
                                    Promise.resolve({ data: mockShortTrades, error: null }),
                                ),
                            })),
                            eq: vi.fn(() => ({
                                is: vi.fn(() => ({
                                    order: vi.fn(() =>
                                        Promise.resolve({ data: mockShortTrades, error: null }),
                                    ),
                                })),
                            })),
                        })),
                    })),
                };
            }
            if (table === 'market_data_cache') {
                return {
                    select: vi.fn(() => ({
                        in: vi.fn(() => Promise.resolve({ data: mockMarketCache, error: null })),
                    })),
                };
            }
            if (table === 'decisions') {
                return {
                    select: vi.fn(() => ({
                        in: vi.fn(() => ({
                            order: vi.fn(() => ({
                                limit: vi.fn(() =>
                                    Promise.resolve({ data: mockDecisions, error: null }),
                                ),
                            })),
                        })),
                    })),
                };
            }
            return client;
        }),
    };
    mockSupabaseClient = client;

    const positions = await fetchPositions('pid-1');

    expect(positions).toHaveLength(2);

    const xlk = positions.find((p) => p.ticker === 'XLK');
    expect(xlk).toBeDefined();
    expect(xlk?.side).toBe('LONG');
    expect(xlk?.reasoning).toBe('Strong tech momentum');
    expect(xlk?.unrealized_pnl_usd).toBe(100);

    const xle = positions.find((p) => p.ticker === 'XLE');
    expect(xle).toBeDefined();
    expect(xle?.side).toBe('SHORT');
    // Short entry = 80, current = 75, quantity = 20 -> (80 - 75) * 20 = +100 USD
    expect(xle?.average_cost_basis).toBe(80);
    expect(xle?.current_price).toBe(75);
    expect(xle?.unrealized_pnl_usd).toBe(100);
    expect(xle?.unrealized_pnl_pct).toBe(6.25);
    expect(xle?.reasoning).toBe('Systematic short sector allocation.');
});

test('fetchPositions ignores historical SHORT trades that have matching COVER trades', async () => {
    const mockTrades = [
        {
            id: 'trade-short-historical',
            portfolio_id: 'pid-2',
            ticker: 'SPY',
            quantity: 13,
            price: 768.63,
            signal: 'SHORT',
            realized_pnl: null,
            executed_at: '2026-09-25T13:30:00Z',
        },
        {
            id: 'trade-cover-historical',
            portfolio_id: 'pid-2',
            ticker: 'SPY',
            quantity: 13,
            price: 771.4,
            signal: 'COVER',
            realized_pnl: -36.11,
            executed_at: '2026-09-25T20:00:00Z',
        },
    ];

    const client: MockSupabaseChain = {
        from: vi.fn((table: string) => {
            if (table === 'position_pnl') {
                return {
                    select: vi.fn(() => ({
                        eq: vi.fn(() => ({
                            order: vi.fn(() => Promise.resolve({ data: [], error: null })),
                        })),
                    })),
                };
            }
            if (table === 'trades') {
                return {
                    select: vi.fn(() => ({
                        eq: vi.fn(() => ({
                            eq: vi.fn(() => ({
                                is: vi.fn(() => ({
                                    order: vi.fn(() =>
                                        Promise.resolve({ data: [mockTrades[0]], error: null }),
                                    ),
                                })),
                            })),
                            in: vi.fn(() => ({
                                order: vi.fn(() =>
                                    Promise.resolve({ data: mockTrades, error: null }),
                                ),
                            })),
                        })),
                    })),
                };
            }
            if (table === 'market_data_cache') {
                return {
                    select: vi.fn(() => ({
                        in: vi.fn(() =>
                            Promise.resolve({
                                data: [{ ticker: 'SPY', price: 769.0 }],
                                error: null,
                            }),
                        ),
                    })),
                };
            }
            if (table === 'decisions') {
                return {
                    select: vi.fn(() => ({
                        in: vi.fn(() => ({
                            order: vi.fn(() => ({
                                limit: vi.fn(() => Promise.resolve({ data: [], error: null })),
                            })),
                        })),
                    })),
                };
            }
            return client;
        }),
    };
    mockSupabaseClient = client;

    const positions = await fetchPositions('pid-2');
    expect(positions).toHaveLength(0);
});

test('fetchLatestBenchmarkQuote extracts price and converts UTC timestamp to Eastern Date', async () => {
    mockSupabaseClient = {
        from: vi.fn(() => ({
            select: vi.fn(() => ({
                eq: vi.fn(() => ({
                    maybeSingle: vi.fn(() =>
                        Promise.resolve({
                            data: { price: 747.08, fetched_at: '2026-11-10T18:41:00Z' },
                            error: null,
                        }),
                    ),
                })),
            })),
        })),
    } as unknown as MockSupabaseChain;

    const quote = await fetchLatestBenchmarkQuote('SPY');
    expect(quote).toEqual({
        price: 747.08,
        date: '2026-11-10',
    });
});

test('fetchBenchmarkHistory handles empty endDate string safely without invalid lte query', async () => {
    const mockClient = createMockSupabaseClient([]);
    mockSupabaseClient = mockClient;

    const result = await fetchBenchmarkHistory(['SPY'], '2024-01-01', '');
    expect(result.SPY).toEqual([]);
    expect(mockClient.lte).not.toHaveBeenCalled();
});

test('fetchCachedComparisonData caches payload for 4 hours and serves fallback on transient error', async () => {
    clearComparisonPayloadCache();

    const mockPortfolios = [{ id: 'p-1', owner_id: 'gemini-3.5-flash-lite', total_equity: 10000 }];
    const mockPerformance = [{ portfolio_id: 'p-1', date: '2026-06-15', total_equity: 10000 }];
    const mockPrices = [{ ticker: 'SPY', price: 500, fetched_at: '2026-06-15T12:00:00Z' }];

    let shouldFail = false;
    let portfolioCalls = 0;

    // biome-ignore lint/suspicious/noExplicitAny: mock client needs to be typed as any
    const mockClient: any = {
        from: vi.fn((table) => {
            if (shouldFail) {
                return {
                    select: vi.fn(() => ({
                        order: vi.fn(() =>
                            Promise.resolve({ data: null, error: new Error('DB timeout') }),
                        ),
                    })),
                };
            }
            if (table === 'portfolios') {
                portfolioCalls++;
                return {
                    select: vi.fn(() => ({
                        order: vi.fn(() => Promise.resolve({ data: mockPortfolios, error: null })),
                    })),
                };
            }
            if (table === 'portfolio_performance') {
                return {
                    select: vi.fn(() => ({
                        in: vi.fn(() => ({
                            order: vi.fn(() =>
                                Promise.resolve({ data: mockPerformance, error: null }),
                            ),
                        })),
                    })),
                };
            }
            if (table === 'price_history') {
                const chain: MockSupabaseChain = {
                    range: vi.fn(() => Promise.resolve({ data: mockPrices, error: null })),
                    order: vi.fn(() => chain),
                    lte: vi.fn(() => chain),
                    gte: vi.fn(() => chain),
                    in: vi.fn(() => chain),
                    select: vi.fn(() => chain),
                };
                return chain;
            }
            return mockClient;
        }),
    };
    mockSupabaseClient = mockClient;

    vi.useFakeTimers();
    const baseTime = new Date('2026-06-15T12:00:00Z').getTime();
    vi.setSystemTime(baseTime);

    const first = await fetchCachedComparisonData(['SPY'], 36500);
    expect(first.portfolios).toHaveLength(1);
    expect(portfolioCalls).toBe(1);

    // Within 4h TTL -> served from memory without hitting DB again
    vi.setSystemTime(baseTime + 60 * 60 * 1000);
    const second = await fetchCachedComparisonData(['SPY'], 36500);
    expect(second).toBe(first);
    expect(portfolioCalls).toBe(1);

    // After 4h TTL -> refetches, and if DB fails, returns last known good cached payload
    vi.setSystemTime(baseTime + COMPARISON_CACHE_TTL_MS + 1000);
    shouldFail = true;
    const fallback = await fetchCachedComparisonData(['SPY'], 36500);
    expect(fallback).toBe(first);

    vi.useRealTimers();
    clearComparisonPayloadCache();
});

test('fetchTrades pages through the whole ledger so no audit flag is hidden', async () => {
    const ledger = Array.from({ length: 501 }, (_, i) => ({
        id: `trade-${i}`,
        portfolio_id: 'pid-1',
        ticker: 'SPY',
        executed_at: `2026-11-2${String(i % 10).padStart(2, '0')}T14:30:00Z`,
    }));
    const range = vi.fn((from: number, to: number) =>
        Promise.resolve({ data: ledger.slice(from, to + 1), error: null }),
    );
    const emptyChain = {
        range: vi.fn(() => Promise.resolve({ data: [], error: null })),
        order: vi.fn(() => emptyChain),
        select: vi.fn(() => emptyChain),
        eq: vi.fn(() => emptyChain),
        in: vi.fn(() => emptyChain),
        limit: vi.fn(() => Promise.resolve({ data: [], error: null })),
    };
    const chain = {
        range,
        order: vi.fn(() => chain),
        select: vi.fn(() => chain),
        eq: vi.fn(() => chain),
        in: vi.fn(() => chain),
        limit: vi.fn(() => Promise.resolve({ data: [], error: null })),
        from: vi.fn((table: string) => (table === 'ledger_anchor_items' ? emptyChain : chain)),
    };
    mockSupabaseClient = chain as unknown as MockSupabaseChain;

    const result = await fetchTrades('pid-1');

    expect(result).toHaveLength(501);
    expect(range).toHaveBeenCalledTimes(2);
    expect(range).toHaveBeenNthCalledWith(1, 0, 499);
    expect(range).toHaveBeenNthCalledWith(2, 500, 999);
});

test('fetchTrades prefers trades.reasoning snapshot and falls back by exact id only', async () => {
    const trades = [
        {
            id: 't-snapshot',
            portfolio_id: 'pid-1',
            ticker: 'AAPL',
            signal: 'BUY',
            executed_at: '2026-12-19T14:30:00Z',
            reasoning: 'Frozen trade rationale',
            reasoning_source: 'decision',
            decision_id: 'd-snap',
        },
        {
            id: 't-pick',
            portfolio_id: 'pid-1',
            ticker: 'NVDA',
            signal: 'BUY',
            executed_at: '2026-12-18T14:30:00Z',
            reasoning: null,
            decision_id: 'basket-1',
        },
        {
            id: 't-ops',
            portfolio_id: 'pid-1',
            ticker: 'SPY',
            signal: 'BUY',
            executed_at: '2026-12-17T14:30:00Z',
            reasoning: 'session-entry:cash:9500.00',
            decision_id: null,
        },
    ];
    const makeTableChain = (rows: unknown[]) => {
        const c = {
            select: vi.fn(() => c),
            eq: vi.fn(() => c),
            in: vi.fn(() => c),
            order: vi.fn(() => c),
            range: vi.fn(() => Promise.resolve({ data: rows, error: null })),
            limit: vi.fn(() => Promise.resolve({ data: rows, error: null })),
        };
        return c;
    };
    mockSupabaseClient = {
        from: vi.fn((table: string) => {
            if (table === 'trades') return makeTableChain(trades);
            if (table === 'decisions')
                return makeTableChain([
                    {
                        id: 'd-snap',
                        ticker: 'AAPL',
                        signal: 'BUY',
                        reasoning: 'Updated upstream text',
                        trade_id: 't-snapshot',
                        created_at: '2026-12-19T14:29:00Z',
                        metadata: { execution_trace: [{ step: 'check' }] },
                    },
                    {
                        id: 'd-unrelated',
                        ticker: 'SPY',
                        signal: 'BUY',
                        reasoning: 'Should not fuzzy-match SPY',
                        trade_id: null,
                        created_at: '2026-12-17T14:00:00Z',
                        metadata: null,
                    },
                ]);
            if (table === 'daily_stock_picks')
                return makeTableChain([
                    { basket_id: 'basket-1', ticker: 'NVDA', reasoning: 'Exact pick rationale' },
                ]);
            return makeTableChain([]);
        }),
    } as unknown as MockSupabaseChain;

    const result = await fetchTrades('pid-1');
    const byId = new Map(result.map((r) => [r.id, r]));

    expect(byId.get('t-snapshot')?.reasoning).toBe('Frozen trade rationale');
    expect(byId.get('t-snapshot')?.metadata).toEqual({ execution_trace: [{ step: 'check' }] });
    expect(byId.get('t-pick')?.reasoning).toBe('Exact pick rationale');
    expect(byId.get('t-ops')?.reasoning).toBe(
        'Reasoning not linked to this specific trade record.',
    );
});

test('fetchPortfolioModelEpoch reads the latest epoch with its provider revision', async () => {
    const epoch = {
        model_id: 'gemini-3.5-flash-lite',
        provider_revision: '3.5-flash-lite-07-2026',
        started_at: '2026-10-26T00:00:00+00:00',
        ended_at: null,
    };
    const maybeSingle = vi.fn(() => Promise.resolve({ data: epoch, error: null }));
    const limit = vi.fn(() => ({ maybeSingle }));
    const order = vi.fn(() => ({ limit }));
    const eq = vi.fn(() => ({ order }));
    const select = vi.fn(() => ({ eq }));
    const from = vi.fn(() => ({ select }));
    mockSupabaseClient = { from } as unknown as MockSupabaseChain;

    const result = await fetchPortfolioModelEpoch('port-1');

    expect(from).toHaveBeenCalledWith('portfolio_model_epochs');
    expect(select).toHaveBeenCalledWith('model_id, started_at, ended_at, provider_revision');
    expect(eq).toHaveBeenCalledWith('portfolio_id', 'port-1');
    expect(order).toHaveBeenCalledWith('started_at', { ascending: false });
    expect(limit).toHaveBeenCalledWith(1);
    expect(result).toEqual(epoch);
});

test('fetchPortfolioModelEpoch surfaces PostgREST read errors', async () => {
    const maybeSingle = vi.fn(() =>
        Promise.resolve({ data: null, error: { code: 'PGRST205', message: 'missing cache' } }),
    );
    const limit = vi.fn(() => ({ maybeSingle }));
    const order = vi.fn(() => ({ limit }));
    const eq = vi.fn(() => ({ order }));
    const select = vi.fn(() => ({ eq }));
    const from = vi.fn(() => ({ select }));
    mockSupabaseClient = { from } as unknown as MockSupabaseChain;

    await expect(fetchPortfolioModelEpoch('port-1')).rejects.toEqual({
        code: 'PGRST205',
        message: 'missing cache',
    });
});
