import { beforeEach, describe, expect, it, vi } from 'vitest';

const { getDbServerClientMock } = vi.hoisted(() => ({
    getDbServerClientMock: vi.fn(),
}));

vi.mock('~/lib/db', () => ({
    getDbServerClient: getDbServerClientMock,
}));

import {
    fetchLatestIntradayBars,
    fetchLiveTraderBarHistory,
    fetchLiveTraderChartTrades,
    fetchTodayLiveTraderTrades,
} from './fetch-intraday-tape';

type QueryCall = unknown[];

function createQuery(result: unknown, calls: QueryCall[], awaitOrder = false) {
    const query: Record<string, unknown> = {};
    for (const method of ['select', 'eq', 'not', 'gte', 'lte']) {
        query[method] = vi.fn((...args: unknown[]) => {
            calls.push([method, ...args]);
            return query;
        });
    }
    query.order = vi.fn((...args: unknown[]) => {
        calls.push(['order', ...args]);
        return awaitOrder ? Promise.resolve(result) : query;
    });
    query.limit = vi.fn((limit: number) => {
        calls.push(['limit', limit]);
        return Promise.resolve(result);
    });
    return query;
}

function mockDb(
    handlers: Record<string, { result: unknown; calls: QueryCall[]; awaitOrder?: boolean }>,
) {
    getDbServerClientMock.mockReturnValue({
        from: vi.fn((table: string) => {
            const handler = handlers[table];
            if (!handler) throw new Error(`Unexpected table ${table}`);
            return createQuery(handler.result, handler.calls, handler.awaitOrder);
        }),
    });
}

describe('live trader bar history', () => {
    beforeEach(() => {
        getDbServerClientMock.mockReset();
    });

    it('loads the latest SPY history in ascending time order', async () => {
        const calls: QueryCall[] = [];
        mockDb({
            live_trader_bars: {
                calls,
                result: {
                    error: null,
                    data: [
                        {
                            bar_time: '2026-12-24T16:02:00+00:00',
                            open: 600,
                            high: 601,
                            low: 599,
                            close: 600.5,
                            volume: 20,
                        },
                        {
                            bar_time: '2026-12-24T16:01:00+00:00',
                            open: 599.5,
                            high: 600.5,
                            low: 599,
                            close: 600,
                            volume: 10,
                        },
                    ],
                },
            },
        });

        const bars = await fetchLiveTraderBarHistory('SPY');

        expect(calls).toContainEqual(['eq', 'ticker', 'SPY']);
        expect(calls).toContainEqual(['order', 'bar_time', { ascending: false }]);
        expect(calls).toContainEqual(['limit', 1200]);
        expect(bars.map((bar) => bar.time)).toEqual([
            '2026-12-24T16:01:00+00:00',
            '2026-12-24T16:02:00+00:00',
        ]);
        expect(bars[1]).toMatchObject({ open: 600, close: 600.5, volume: 20 });
    });

    it('loads the latest 1440 BTC bars', async () => {
        const calls: QueryCall[] = [];
        mockDb({
            live_trader_bars: { calls, result: { error: null, data: [] } },
        });

        await fetchLiveTraderBarHistory('BTC/USD');

        expect(calls).toContainEqual(['eq', 'ticker', 'BTC/USD']);
        expect(calls).toContainEqual(['limit', 1440]);
    });

    it('prefers history table bars over the 60-bar market_feeling payload', async () => {
        const historyCalls: QueryCall[] = [];
        mockDb({
            live_trader_bars: {
                calls: historyCalls,
                result: {
                    error: null,
                    data: [
                        {
                            bar_time: '2026-12-24T16:01:00+00:00',
                            open: 600,
                            high: 601,
                            low: 599,
                            close: 600.5,
                            volume: 20,
                        },
                    ],
                },
            },
        });
        const feeling = {
            trades_summary: {
                bars: [
                    {
                        time: '2026-12-24T16:00:00+00:00',
                        open: 599,
                        high: 600,
                        low: 598,
                        close: 599.5,
                        volume: 5,
                    },
                ],
            },
        };

        const bars = await fetchLatestIntradayBars(feeling, 'SPY');

        expect(bars).toHaveLength(1);
        expect(bars[0].time).toBe('2026-12-24T16:01:00+00:00');
        expect(historyCalls).toContainEqual(['limit', 1200]);
    });

    it('falls back to market_feeling payload bars when history is empty', async () => {
        const calls: QueryCall[] = [];
        mockDb({
            live_trader_bars: { calls, result: { error: null, data: [] } },
        });
        const feeling = {
            trades_summary: {
                bars: [
                    {
                        time: '2026-12-24T16:00:00+00:00',
                        open: 599,
                        high: 600,
                        low: 598,
                        close: 599.5,
                        volume: 5,
                    },
                ],
            },
        };

        const bars = await fetchLatestIntradayBars(feeling, 'SPY');

        expect(bars).toHaveLength(1);
        expect(bars[0].close).toBe(599.5);
    });
});

describe('fetchTodayLiveTraderTrades window scoping', () => {
    beforeEach(() => {
        getDbServerClientMock.mockReset();
    });

    it('queries trades inside the visible bar time window', async () => {
        const tradeCalls: QueryCall[] = [];
        mockDb({
            portfolios: { calls: [], result: { data: [{ id: 'p-btc' }], error: null } },
            trades: {
                calls: tradeCalls,
                awaitOrder: true,
                result: {
                    error: null,
                    data: [
                        {
                            id: 't-1',
                            executed_at: '2026-12-26T04:44:10+00:00',
                            signal: 'BUY',
                            price: 97000,
                            quantity: 0.012,
                        },
                    ],
                },
            },
        });
        const window = {
            startIso: '2026-12-25T04:45:00.000Z',
            endIso: '2026-12-26T04:44:59.999Z',
        };

        const trades = await fetchTodayLiveTraderTrades('live-btc-trader', window);

        expect(tradeCalls).toContainEqual(['gte', 'executed_at', window.startIso]);
        expect(tradeCalls).toContainEqual(['lte', 'executed_at', window.endIso]);
        expect(tradeCalls).not.toContainEqual([
            'gte',
            'executed_at',
            expect.stringContaining('T00:00:00-05:00'),
        ]);
        expect(trades).toHaveLength(1);
        expect(trades[0].action).toBe('BUY');
    });

    it('keeps session-date scoping when no window is supplied', async () => {
        const tradeCalls: QueryCall[] = [];
        mockDb({
            portfolios: { calls: [], result: { data: [{ id: 'p-btc' }], error: null } },
            trades: { calls: tradeCalls, awaitOrder: true, result: { error: null, data: [] } },
        });

        await fetchTodayLiveTraderTrades('live-btc-trader', '2026-12-24');

        expect(tradeCalls).toContainEqual(['gte', 'executed_at', '2026-12-24T00:00:00-05:00']);
        expect(tradeCalls.some((call) => call[0] === 'lte')).toBe(false);
    });
});

function createRoutingDb(options: {
    calls: QueryCall[];
    portfoliosByOwner: Record<string, string>;
    tradesByPortfolio: Record<string, unknown[]>;
}) {
    return {
        from: vi.fn((table: string) => {
            const eqs: Record<string, string> = {};
            const result = () => {
                if (table === 'portfolios') {
                    const owner = eqs.owner_id ?? '';
                    const id = options.portfoliosByOwner[owner];
                    return { error: null, data: id ? [{ id }] : [] };
                }
                if (table === 'trades') {
                    const portfolioId = eqs.portfolio_id ?? '';
                    return { error: null, data: options.tradesByPortfolio[portfolioId] ?? [] };
                }
                throw new Error(`Unexpected table ${table}`);
            };
            const query: Record<string, unknown> = {};
            for (const method of ['select', 'gte', 'lte']) {
                query[method] = vi.fn((...args: unknown[]) => {
                    options.calls.push([`${table}.${method}`, ...args]);
                    return query;
                });
            }
            query.eq = vi.fn((...args: unknown[]) => {
                options.calls.push([`${table}.eq`, ...args]);
                const [column, value] = args as [string, string];
                eqs[column] = value;
                return query;
            });
            query.limit = vi.fn((limit: number) => {
                options.calls.push([`${table}.limit`, limit]);
                return Promise.resolve(result());
            });
            query.order = vi.fn((...args: unknown[]) => {
                options.calls.push([`${table}.order`, ...args]);
                return Promise.resolve(result());
            });
            return query;
        }),
    };
}

describe('fetchLiveTraderChartTrades', () => {
    beforeEach(() => {
        getDbServerClientMock.mockReset();
    });

    it('merges auto-go and Jev BTC trades chronologically with agent tags', async () => {
        const calls: QueryCall[] = [];
        getDbServerClientMock.mockReturnValue(
            createRoutingDb({
                calls,
                portfoliosByOwner: {
                    'live-btc-trader': 'p-auto',
                    'live-btc-jev': 'p-jev',
                },
                tradesByPortfolio: {
                    'p-auto': [
                        {
                            id: 't-auto',
                            executed_at: '2026-12-26T04:44:10+00:00',
                            signal: 'BUY',
                            price: 97000,
                            quantity: 0.012,
                        },
                    ],
                    'p-jev': [
                        {
                            id: 't-jev',
                            executed_at: '2026-12-26T04:40:10+00:00',
                            signal: 'SELL',
                            price: 97500.5,
                            quantity: 0.02,
                        },
                    ],
                },
            }),
        );
        const window = {
            startIso: '2026-12-25T04:45:00.000Z',
            endIso: '2026-12-26T04:44:59.999Z',
        };

        const trades = await fetchLiveTraderChartTrades('BTC/USD', window);

        expect(calls).toContainEqual(['portfolios.eq', 'owner_id', 'live-btc-trader']);
        expect(calls).toContainEqual(['portfolios.eq', 'owner_id', 'live-btc-jev']);
        expect(trades.map((trade) => trade.id)).toEqual(['t-jev', 't-auto']);
        expect(trades.map((trade) => trade.agent)).toEqual(['Jev', 'auto-go']);
    });

    it('queries only live-spy-trader for SPY', async () => {
        const calls: QueryCall[] = [];
        getDbServerClientMock.mockReturnValue(
            createRoutingDb({
                calls,
                portfoliosByOwner: { 'live-spy-trader': 'p-spy' },
                tradesByPortfolio: {
                    'p-spy': [
                        {
                            id: 't-spy',
                            executed_at: '2026-12-26T15:00:00+00:00',
                            signal: 'BUY',
                            price: 600,
                            quantity: 1,
                        },
                    ],
                },
            }),
        );

        const trades = await fetchLiveTraderChartTrades('SPY', undefined);

        const ownerFilters = calls
            .filter((call) => call[0] === 'portfolios.eq' && call[1] === 'owner_id')
            .map((call) => call[2]);
        expect(ownerFilters).toEqual(['live-spy-trader']);
        expect(trades).toHaveLength(1);
        expect(trades[0].agent).toBe('auto-go');
    });
});
