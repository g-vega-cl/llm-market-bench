import { describe, expect, it, vi } from 'vitest';

vi.mock('~/lib/db', () => ({
    getDbServerClient: vi.fn(),
}));

import { getDbServerClient } from '~/lib/db';
import {
    fetchLiveTraderLedgerPage,
    LIVE_TRADER_LEDGER_PAGE_SIZE,
    normalizeLedgerFilter,
    normalizeLedgerPage,
} from './fetch-live-trader-ledger';

interface RecordedCall {
    table: string;
    select?: string;
    count?: string;
    head?: boolean;
    filterIn?: [string, string[]];
    filterIns?: [string, string[]][];
    filterNot?: [string, string, unknown];
    orders?: [string, { ascending: boolean }][];
    range?: [number, number];
}

function createMockDb({
    portfolios,
    tradePages,
    tradeCount,
    tradeCountError,
}: {
    portfolios: { data: unknown; error: unknown };
    tradePages: { data: unknown; error: unknown; count?: number | null }[];
    tradeCount?: number;
    tradeCountError?: unknown;
}) {
    const calls: RecordedCall[] = [];
    let tradePageIndex = 0;

    const db = {
        from(table: string) {
            const call: RecordedCall = { table };
            calls.push(call);
            const builder = {
                select(cols: string, options?: { count?: string; head?: boolean }) {
                    call.select = cols;
                    if (options?.count) call.count = options.count;
                    if (options?.head) call.head = true;
                    return builder;
                },
                in(col: string, values: string[]) {
                    if (!call.filterIn) call.filterIn = [col, values];
                    call.filterIns = [...(call.filterIns ?? []), [col, values]];
                    return builder;
                },
                not(col: string, operator: string, value: unknown) {
                    call.filterNot = [col, operator, value];
                    return builder;
                },
                order(col: string, options: { ascending: boolean }) {
                    call.orders = [...(call.orders ?? []), [col, options]];
                    return builder;
                },
                range(from: number, to: number) {
                    call.range = [from, to];
                    return builder;
                },
                // biome-ignore lint/suspicious/noThenProperty: mock Supabase query builder is awaited.
                then(resolve: (value: unknown) => unknown, reject: (reason: unknown) => unknown) {
                    let result: { data: unknown; error: unknown; count?: number | null };
                    if (table === 'portfolios') {
                        result = portfolios;
                    } else if (call.head) {
                        result = tradeCountError
                            ? { data: null, error: tradeCountError, count: null }
                            : { data: null, error: null, count: tradeCount ?? null };
                    } else {
                        result = tradePages[tradePageIndex++] ?? {
                            data: [],
                            error: null,
                            count: 0,
                        };
                    }
                    return Promise.resolve(result).then(resolve, reject);
                },
            };
            return builder;
        },
    };
    return { db, calls };
}

function tradeRow(overrides: Record<string, unknown> = {}) {
    return {
        id: 'trade-1',
        portfolio_id: 'p-spy',
        executed_at: '2026-12-22T20:48:54.373705+00:00',
        signal: 'SELL',
        quantity: 2,
        price: 727.09,
        realized_pnl: 1.78,
        realized_pnl_pct: 0.12,
        reasoning: 'Below VWAP; liquidate into weakness.',
        ...overrides,
    };
}

const spyPortfolio = { id: 'p-spy', owner_id: 'live-spy-trader' };

describe('normalizeLedgerPage', () => {
    it('accepts positive integers and defaults invalid values to page 1', () => {
        expect(normalizeLedgerPage(1)).toBe(1);
        expect(normalizeLedgerPage(4)).toBe(4);
        expect(normalizeLedgerPage('3')).toBe(3);
        expect(normalizeLedgerPage(0)).toBe(1);
        expect(normalizeLedgerPage(-2)).toBe(1);
        expect(normalizeLedgerPage(1.5)).toBe(1);
        expect(normalizeLedgerPage('nope')).toBe(1);
        expect(normalizeLedgerPage(undefined)).toBe(1);
    });
});

describe('normalizeLedgerFilter', () => {
    it('maps URL values onto ledger filters and defaults invalid values to all', () => {
        expect(normalizeLedgerFilter('auto')).toBe('auto');
        expect(normalizeLedgerFilter('Jev')).toBe('Jev');
        expect(normalizeLedgerFilter('jev')).toBe('Jev');
        expect(normalizeLedgerFilter('EXITS')).toBe('exits');
        expect(normalizeLedgerFilter('all')).toBe('all');
        expect(normalizeLedgerFilter('unknown')).toBe('all');
        expect(normalizeLedgerFilter(undefined)).toBe('all');
    });
});

describe('fetchLiveTraderLedgerPage', () => {
    it('maps SPY trades newest-first with stored PnL and rationale', async () => {
        const { db, calls } = createMockDb({
            portfolios: { data: [spyPortfolio], error: null },
            tradePages: [
                {
                    data: [
                        tradeRow(),
                        tradeRow({
                            id: 'trade-2',
                            executed_at: '2026-12-22T19:48:54+00:00',
                            signal: 'BUY',
                            price: 726.23,
                            realized_pnl: null,
                            realized_pnl_pct: null,
                            reasoning: 'Opening under the 20% cap.',
                        }),
                    ],
                    error: null,
                    count: 23,
                },
            ],
        });
        vi.mocked(getDbServerClient).mockReturnValue(db as never);

        const result = await fetchLiveTraderLedgerPage('spy', 1);

        expect(result).toEqual({
            asset: 'spy',
            page: 1,
            pageSize: LIVE_TRADER_LEDGER_PAGE_SIZE,
            totalTrades: 23,
            totalPages: 3,
            filter: 'all',
            allTrades: 23,
            unavailable: false,
            trades: [
                {
                    id: 'trade-1',
                    executedAt: '2026-12-22T20:48:54.373705+00:00',
                    side: 'SELL',
                    agent: 'auto',
                    quantity: 2,
                    price: 727.09,
                    realizedPnl: 1.78,
                    realizedPnlPct: 0.12,
                    rationale: 'Below VWAP; liquidate into weakness.',
                },
                {
                    id: 'trade-2',
                    executedAt: '2026-12-22T19:48:54+00:00',
                    side: 'BUY',
                    agent: 'auto',
                    quantity: 2,
                    price: 726.23,
                    realizedPnl: null,
                    realizedPnlPct: null,
                    rationale: 'Opening under the 20% cap.',
                },
            ],
        });
        expect(calls[0]).toMatchObject({
            table: 'portfolios',
            select: 'id, owner_id',
            filterIn: ['owner_id', ['live-spy-trader']],
        });
        expect(calls[1]).toMatchObject({
            table: 'trades',
            select: 'id, portfolio_id, executed_at, signal, quantity, price, realized_pnl, realized_pnl_pct, reasoning',
            count: 'exact',
            filterIn: ['portfolio_id', ['p-spy']],
            orders: [
                ['executed_at', { ascending: false }],
                ['id', { ascending: false }],
            ],
            range: [0, 9],
        });
    });

    it('includes both BTC owners and drops rows whose portfolio is not in the lookup', async () => {
        const { db, calls } = createMockDb({
            portfolios: {
                data: [
                    { id: 'p-auto', owner_id: 'live-btc-trader' },
                    { id: 'p-jev', owner_id: 'live-btc-jev' },
                    { id: 'p-other', owner_id: 'some-other-portfolio' },
                ],
                error: null,
            },
            tradePages: [
                {
                    data: [
                        tradeRow({
                            id: 'btc-auto',
                            portfolio_id: 'p-auto',
                            signal: 'BUY',
                            quantity: '0.04080432',
                            price: '49350.525',
                            realized_pnl: null,
                            realized_pnl_pct: null,
                            reasoning: null,
                        }),
                        tradeRow({
                            id: 'btc-jev',
                            portfolio_id: 'p-jev',
                            signal: 'SELL',
                            quantity: 0.0002,
                            price: 49312.41,
                            realized_pnl: -0.7,
                            realized_pnl_pct: '-0.53',
                            reasoning: 'Jev classifies momentum as weak.',
                        }),
                        tradeRow({ id: 'unknown', portfolio_id: 'p-other' }),
                    ],
                    error: null,
                    count: 28,
                },
            ],
        });
        vi.mocked(getDbServerClient).mockReturnValue(db as never);

        const result = await fetchLiveTraderLedgerPage('btc', 1);

        expect(calls[0].filterIn).toEqual(['owner_id', ['live-btc-trader', 'live-btc-jev']]);
        expect(calls[1].filterIn).toEqual(['portfolio_id', ['p-auto', 'p-jev']]);
        expect(result.totalTrades).toBe(28);
        expect(result.trades).toHaveLength(2);
        expect(result.trades[0]).toMatchObject({
            id: 'btc-auto',
            agent: 'auto',
            quantity: 0.04080432,
            price: 49350.525,
            rationale: '',
        });
        expect(result.trades[1]).toMatchObject({
            id: 'btc-jev',
            agent: 'Jev',
            realizedPnl: -0.7,
            realizedPnlPct: -0.53,
        });
    });

    it('returns an empty success when an asset has no matching portfolio', async () => {
        const { db, calls } = createMockDb({
            portfolios: { data: [], error: null },
            tradePages: [],
        });
        vi.mocked(getDbServerClient).mockReturnValue(db as never);

        const result = await fetchLiveTraderLedgerPage('spy', 1);

        expect(result).toEqual({
            asset: 'spy',
            page: 1,
            pageSize: LIVE_TRADER_LEDGER_PAGE_SIZE,
            totalTrades: 0,
            totalPages: 1,
            filter: 'all',
            allTrades: 0,
            unavailable: false,
            trades: [],
        });
        expect(calls).toHaveLength(1);
    });

    it('filters BTC trades by agent while keeping the asset-wide total', async () => {
        const { db, calls } = createMockDb({
            portfolios: {
                data: [
                    { id: 'p-auto', owner_id: 'live-btc-trader' },
                    { id: 'p-jev', owner_id: 'live-btc-jev' },
                ],
                error: null,
            },
            tradeCount: 28,
            tradePages: [
                {
                    data: [tradeRow({ id: 'btc-auto', portfolio_id: 'p-auto' })],
                    error: null,
                    count: 9,
                },
            ],
        });
        vi.mocked(getDbServerClient).mockReturnValue(db as never);

        const result = await fetchLiveTraderLedgerPage('btc', 1, 'auto');

        expect(result).toMatchObject({
            asset: 'btc',
            filter: 'auto',
            totalTrades: 9,
            totalPages: 1,
            allTrades: 28,
        });
        const tradeCalls = calls.filter((call) => call.table === 'trades');
        expect(tradeCalls).toHaveLength(2);
        expect(tradeCalls[0]).toMatchObject({
            head: true,
            filterIn: ['portfolio_id', ['p-auto', 'p-jev']],
        });
        expect(tradeCalls[0].filterNot).toBeUndefined();
        expect(tradeCalls[1]).toMatchObject({
            filterIn: ['portfolio_id', ['p-auto']],
            range: [0, 9],
        });
    });

    it('filters exits by realized P&L while keeping the asset-wide total', async () => {
        const { db, calls } = createMockDb({
            portfolios: { data: [spyPortfolio], error: null },
            tradeCount: 23,
            tradePages: [
                {
                    data: [tradeRow({ id: 'exit-1' })],
                    error: null,
                    count: 12,
                },
            ],
        });
        vi.mocked(getDbServerClient).mockReturnValue(db as never);

        const result = await fetchLiveTraderLedgerPage('spy', 1, 'exits');

        expect(result).toMatchObject({
            filter: 'exits',
            totalTrades: 12,
            totalPages: 2,
            allTrades: 23,
        });
        const tradeCalls = calls.filter((call) => call.table === 'trades');
        expect(tradeCalls[0]).toMatchObject({
            head: true,
            filterIn: ['portfolio_id', ['p-spy']],
        });
        expect(tradeCalls[0].filterNot).toBeUndefined();
        expect(tradeCalls[1]).toMatchObject({
            filterIn: ['portfolio_id', ['p-spy']],
            filterIns: [
                ['portfolio_id', ['p-spy']],
                ['signal', ['SELL', 'COVER']],
            ],
            filterNot: ['realized_pnl', 'is', null],
            range: [0, 9],
        });
    });

    it('hides duplicate realized P&L on closed SHORT entries while keeping it on COVER exits', async () => {
        const { db } = createMockDb({
            portfolios: { data: [spyPortfolio], error: null },
            tradePages: [
                {
                    data: [
                        tradeRow({
                            id: 'cover-1',
                            signal: 'COVER',
                            realized_pnl: 42.5,
                            realized_pnl_pct: 1.7,
                        }),
                        tradeRow({
                            id: 'short-1',
                            signal: 'SHORT',
                            realized_pnl: 42.5,
                            realized_pnl_pct: 1.7,
                        }),
                    ],
                    error: null,
                    count: 2,
                },
            ],
        });
        vi.mocked(getDbServerClient).mockReturnValue(db as never);

        const result = await fetchLiveTraderLedgerPage('spy', 1);

        expect(result.trades[0]).toMatchObject({
            id: 'cover-1',
            side: 'COVER',
            realizedPnl: 42.5,
            realizedPnlPct: 1.7,
        });
        expect(result.trades[1]).toMatchObject({
            id: 'short-1',
            side: 'SHORT',
            realizedPnl: null,
            realizedPnlPct: null,
        });
    });

    it('returns an empty filtered page when an agent has no portfolio', async () => {
        const { db, calls } = createMockDb({
            portfolios: {
                data: [{ id: 'p-auto', owner_id: 'live-btc-trader' }],
                error: null,
            },
            tradeCount: 14,
            tradePages: [],
        });
        vi.mocked(getDbServerClient).mockReturnValue(db as never);

        const result = await fetchLiveTraderLedgerPage('btc', 1, 'Jev');

        expect(result).toMatchObject({
            filter: 'Jev',
            totalTrades: 0,
            totalPages: 1,
            allTrades: 14,
            unavailable: false,
            trades: [],
        });
        const tradeCalls = calls.filter((call) => call.table === 'trades');
        expect(tradeCalls).toHaveLength(1);
        expect(tradeCalls[0]).toMatchObject({
            head: true,
            filterIn: ['portfolio_id', ['p-auto']],
        });
    });

    it('normalizes the BTC-only Jev filter to all on SPY', async () => {
        const { db } = createMockDb({
            portfolios: { data: [spyPortfolio], error: null },
            tradePages: [{ data: [tradeRow()], error: null, count: 23 }],
        });
        vi.mocked(getDbServerClient).mockReturnValue(db as never);

        const result = await fetchLiveTraderLedgerPage('spy', 1, 'Jev');

        expect(result).toMatchObject({
            filter: 'all',
            totalTrades: 23,
            allTrades: 23,
        });
    });

    it('fetches the last page when PostgREST rejects an out-of-range page (PGRST103)', async () => {
        const { db, calls } = createMockDb({
            portfolios: { data: [spyPortfolio], error: null },
            tradeCount: 12,
            tradePages: [
                {
                    data: null,
                    error: { code: 'PGRST103', message: 'Requested range not satisfiable' },
                    count: null,
                },
                { data: [tradeRow({ id: 'last' })], error: null, count: 12 },
            ],
        });
        vi.mocked(getDbServerClient).mockReturnValue(db as never);

        const result = await fetchLiveTraderLedgerPage('spy', 9);

        expect(result.unavailable).toBe(false);
        expect(result.page).toBe(2);
        expect(result.totalPages).toBe(2);
        expect(result.trades.map((t) => t.id)).toEqual(['last']);
        const tradeCalls = calls.filter((c) => c.table === 'trades');
        expect(tradeCalls.filter((c) => c.range).map((c) => c.range)).toEqual([
            [80, 89],
            [10, 19],
        ]);
        expect(tradeCalls.find((c) => c.head)).toMatchObject({
            select: 'id',
            count: 'exact',
            head: true,
            filterIn: ['portfolio_id', ['p-spy']],
        });
    });

    it('keeps the filtered page when the asset-wide count fails', async () => {
        const { db } = createMockDb({
            portfolios: {
                data: [
                    { id: 'p-auto', owner_id: 'live-btc-trader' },
                    { id: 'p-jev', owner_id: 'live-btc-jev' },
                ],
                error: null,
            },
            tradeCountError: { message: 'count failed' },
            tradePages: [
                {
                    data: [tradeRow({ id: 'btc-auto', portfolio_id: 'p-auto' })],
                    error: null,
                    count: 9,
                },
            ],
        });
        vi.mocked(getDbServerClient).mockReturnValue(db as never);

        const result = await fetchLiveTraderLedgerPage('btc', 1, 'auto');

        expect(result).toMatchObject({
            asset: 'btc',
            filter: 'auto',
            totalTrades: 9,
            totalPages: 1,
            allTrades: 9,
            unavailable: false,
        });
        expect(result.trades.map((trade) => trade.id)).toEqual(['btc-auto']);
    });

    it('fails soft on portfolio or trade errors', async () => {
        const portfolioError = createMockDb({
            portfolios: { data: null, error: { message: 'portfolio lookup failed' } },
            tradePages: [],
        });
        vi.mocked(getDbServerClient).mockReturnValue(portfolioError.db as never);
        expect(await fetchLiveTraderLedgerPage('spy', 1)).toMatchObject({
            unavailable: true,
            trades: [],
            totalTrades: 0,
            page: 1,
        });

        const tradeError = createMockDb({
            portfolios: { data: [spyPortfolio], error: null },
            tradePages: [{ data: null, error: { message: 'trades failed' }, count: 0 }],
        });
        vi.mocked(getDbServerClient).mockReturnValue(tradeError.db as never);
        expect(await fetchLiveTraderLedgerPage('spy', 2)).toMatchObject({
            unavailable: true,
            trades: [],
            totalTrades: 0,
            page: 1,
        });
    });

    it('fails soft and logs when the database client cannot be created', async () => {
        const errSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
        vi.mocked(getDbServerClient).mockImplementation(() => {
            throw new Error('missing credentials');
        });
        try {
            const result = await fetchLiveTraderLedgerPage('btc', 3);
            expect(result.unavailable).toBe(true);
            expect(result.trades).toEqual([]);
            expect(result.page).toBe(1);
            expect(errSpy).toHaveBeenCalledWith(
                '[fetchLiveTraderLedgerPage] Failed to load trade ledger:',
                expect.any(Error),
            );
        } finally {
            errSpy.mockRestore();
        }
    });

    it('clamps single-page totalTrades to zero and warns when every row is malformed', async () => {
        const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {});
        const { db } = createMockDb({
            portfolios: { data: [spyPortfolio], error: null },
            tradePages: [
                {
                    data: [
                        tradeRow({ id: null as unknown as string, portfolio_id: 'p-spy' }),
                        tradeRow({ id: 'bad-price', portfolio_id: 'p-spy', price: 'NaN' }),
                    ],
                    error: null,
                    count: 2,
                },
            ],
        });
        vi.mocked(getDbServerClient).mockReturnValue(db as never);
        try {
            const result = await fetchLiveTraderLedgerPage('spy', 1);
            expect(result.unavailable).toBe(false);
            expect(result.trades).toEqual([]);
            expect(result.totalTrades).toBe(0);
            expect(warnSpy).toHaveBeenCalledWith(
                '[fetchLiveTraderLedgerPage] Dropped 2 malformed trade row(s) on page 1',
            );
        } finally {
            warnSpy.mockRestore();
        }
    });
});
