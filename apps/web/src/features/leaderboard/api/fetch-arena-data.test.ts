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

describe('fetchArenaPayload', () => {
    beforeEach(() => {
        vi.clearAllMocks();
    });

    it('loads daily Top-5 history and trimmed trades with decisions and Base anchors', async () => {
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolio_trust_audit_history') {
                return makeQueryChain({
                    data: [
                        {
                            session_date: '2026-10-02',
                            portfolio_id: 'p1',
                            trust_rank: 1,
                            verdict: 'COLLECTING DATA',
                            live_days: 22,
                            days_needed: 160,
                            total_trades: 12,
                            excess_return_pct: 5.5,
                            p_seq: 0.72,
                            q_bh: 0.61,
                            alpaca_match_pct: 100,
                            alpaca_all_time_match_pct: 100,
                        },
                        {
                            session_date: '2026-10-01',
                            portfolio_id: 'p1',
                            trust_rank: 1,
                            verdict: 'COLLECTING DATA',
                            live_days: 21,
                            days_needed: 165,
                            total_trades: 11,
                            excess_return_pct: 4.1,
                            p_seq: 0.76,
                            q_bh: 0.64,
                            alpaca_match_pct: 100,
                            alpaca_all_time_match_pct: 100,
                        },
                    ],
                    error: null,
                });
            }
            if (table === 'trades') {
                return makeQueryChain({
                    data: [
                        {
                            id: 'tr-1',
                            portfolio_id: 'p1',
                            ticker: 'SPY',
                            signal: 'BUY',
                            quantity: 25,
                            price: 595.5,
                            executed_at: '2026-10-02T15:58:00-04:00',
                            alpaca_status: 'FILLED',
                            alpaca_order_id: 'alp-999',
                            decision_id: 'dec-1',
                        },
                    ],
                    error: null,
                });
            }
            if (table === 'decisions') {
                return makeQueryChain({
                    data: [
                        {
                            id: 'dec-1',
                            trade_id: 'tr-1',
                            ticker: 'SPY',
                            signal: 'BUY',
                            reasoning: 'Macro breadth tilt   with tight risk cap.',
                            created_at: '2026-10-02T15:57:00-04:00',
                        },
                    ],
                    error: null,
                });
            }
            if (table === 'ledger_anchor_items') {
                return makeQueryChain({
                    data: [{ trade_id: 'tr-1', tx_hash: '0xdeadbeef', anchor_lag_seconds: 14 }],
                    error: null,
                });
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

        expect(payload.sessions).toEqual(['2026-10-01', '2026-10-02']);
        expect(payload.excessSeries.p1).toEqual([
            { date: '2026-10-01', excessPct: 0 },
            { date: '2026-10-02', excessPct: 2 },
        ]);
        expect(payload.trades).toHaveLength(1);
        expect(payload.trades[0]).toMatchObject({
            id: 'tr-1',
            ticker: 'SPY',
            base_tx_hash: '0xdeadbeef',
            anchor_lag_seconds: 14,
            reasoning_excerpt: 'Macro breadth tilt with tight risk cap.',
        });
    });

    it('falls back gracefully when trust history table is empty', async () => {
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolios') {
                return makeQueryChain({
                    data: [{ id: 'p1', owner_id: 'sys-sector-uncorr-7d' }],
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
                        ownerId: 'sys-sector-uncorr-7d',
                        performance: [
                            { date: '2026-10-01', value: 0, totalEquity: 10000 },
                            { date: '2026-10-02', value: 2, totalEquity: 10200 },
                        ],
                    },
                ],
                startDate: '2026-10-01',
                endDate: '2026-10-02',
                benchmarkData: {
                    SPY: [
                        { date: '2026-10-01', price: 500 },
                        { date: '2026-10-02', price: 500 },
                    ],
                },
            },
            trustAudits: {
                p1: {
                    portfolio_id: 'p1',
                    as_of_date: '2026-10-02',
                    computed_at: '2026-10-02T21:00:00Z',
                    verdict: 'NO EDGE',
                    verdict_reason: '',
                    live_days: 73,
                    days_needed: 210,
                    total_trades: 41,
                    last_trade_at: '2026-10-02T15:50:00Z',
                    portfolio_return_pct: 6,
                    spy_return_pct: 1.5,
                    excess_return_pct: 4.5,
                    max_drawdown_pct: 3,
                    info_ratio: 0.7,
                    capm_alpha_annualized: 5,
                    capm_beta: 0.9,
                    p_hac: 0.3,
                    p_boot: 0.3,
                    p_seq: 0.412,
                    q_bh: 0.584,
                    p_holm: 0.9,
                    cohort_size: 43,
                    is_decaying: false,
                    cusum_z: 0,
                    rolling_60d_excess_pct: 4.5,
                    up_day_excess_bps: 4,
                    down_day_excess_bps: 2,
                    alpaca_match_pct: 98,
                    alpaca_all_time_match_pct: 98,
                    auditor_passed: true,
                    auditor_checked_at: null,
                },
                pIneligible: {
                    portfolio_id: 'pIneligible',
                    as_of_date: '2026-10-02',
                    computed_at: '2026-10-02T21:00:00Z',
                    verdict: 'COLLECTING DATA',
                    verdict_reason: '',
                    live_days: 42,
                    days_needed: 163,
                    total_trades: 28,
                    last_trade_at: '2026-10-02T15:50:00Z',
                    portfolio_return_pct: 15,
                    spy_return_pct: 1.5,
                    excess_return_pct: 13.5,
                    max_drawdown_pct: 3,
                    info_ratio: 1.5,
                    capm_alpha_annualized: 18,
                    capm_beta: 0.9,
                    p_hac: 0.2,
                    p_boot: 0.2,
                    p_seq: 0.796,
                    q_bh: 0.584,
                    p_holm: 0.9,
                    cohort_size: 43,
                    is_decaying: false,
                    cusum_z: 0,
                    rolling_60d_excess_pct: 13.5,
                    up_day_excess_bps: 10,
                    down_day_excess_bps: 2,
                    alpaca_match_pct: 100,
                    alpaca_all_time_match_pct: 100,
                    auditor_passed: true,
                    auditor_checked_at: null,
                },
            },
        });

        expect(payload.sessions).toEqual(['2026-10-01', '2026-10-02']);
        expect(payload.dailyTop5['2026-10-02']?.map((r) => r.portfolio_id)).toEqual(['p1']);
    });

    it('includes all trust history rows regardless of Arena eligibility and ranks by excess return desc', async () => {
        const historyRows = Array.from({ length: 110 }, (_, idx) => {
            const d = new Date(Date.UTC(2026, 7, 1 + idx)).toISOString().slice(0, 10);
            return [
                {
                    session_date: d,
                    portfolio_id: 'p-short',
                    trust_rank: 1,
                    verdict: 'COLLECTING DATA',
                    live_days: 40,
                    days_needed: 160,
                    total_trades: 25,
                    excess_return_pct: 12,
                    p_seq: 0.6,
                    q_bh: 0.5,
                    alpaca_match_pct: 100,
                    alpaca_all_time_match_pct: 100,
                },
                {
                    session_date: d,
                    portfolio_id: 'p-mature',
                    trust_rank: 6,
                    verdict: 'NO EDGE',
                    live_days: 65,
                    days_needed: 200,
                    total_trades: 30,
                    excess_return_pct: 4.5,
                    p_seq: 0.4,
                    q_bh: 0.5,
                    alpaca_match_pct: 99,
                    alpaca_all_time_match_pct: 99,
                },
            ];
        }).flat();

        let capturedLimit: number | undefined;
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolio_trust_audit_history') {
                const chain = makeQueryChain({ data: historyRows, error: null });
                chain.limit = vi.fn((n: number) => {
                    capturedLimit = n;
                    return chain;
                });
                return chain;
            }
            if (table === 'portfolios') {
                return makeQueryChain({
                    data: [
                        { id: 'p-short', owner_id: 'sys-short' },
                        { id: 'p-mature', owner_id: 'sys-mature' },
                    ],
                    error: null,
                });
            }
            return makeQueryChain({ data: [], error: null });
        });

        const baseAudit = {
            as_of_date: '2026-11-18',
            computed_at: '2026-11-18T21:00:00Z',
            verdict_reason: '',
            days_needed: 200,
            last_trade_at: '2026-11-18T15:50:00Z',
            portfolio_return_pct: 6,
            spy_return_pct: 1.5,
            excess_return_pct: 4.5,
            max_drawdown_pct: 3,
            info_ratio: 0.7,
            capm_alpha_annualized: 5,
            capm_beta: 0.9,
            p_hac: 0.3,
            p_boot: 0.3,
            p_seq: 0.4,
            q_bh: 0.5,
            p_holm: 0.9,
            cohort_size: 43,
            is_decaying: false,
            cusum_z: 0,
            rolling_60d_excess_pct: 4.5,
            up_day_excess_bps: 4,
            down_day_excess_bps: 2,
            alpaca_match_pct: 99,
            alpaca_all_time_match_pct: 99,
            auditor_passed: true,
            auditor_checked_at: null,
        } as const;

        const payload = await fetchArenaPayload({
            comparison: undefined,
            trustAudits: {
                'p-short': {
                    ...baseAudit,
                    portfolio_id: 'p-short',
                    verdict: 'COLLECTING DATA',
                    live_days: 40,
                    total_trades: 25,
                },
                'p-mature': {
                    ...baseAudit,
                    portfolio_id: 'p-mature',
                    verdict: 'NO EDGE',
                    live_days: 65,
                    total_trades: 30,
                },
            },
        });

        expect(capturedLimit).toBeGreaterThanOrEqual(1000);
        expect(payload.sessions).toHaveLength(110);
        expect(payload.dailyTop5['2026-11-18']?.map((r) => [r.portfolio_id, r.trust_rank])).toEqual(
            [
                ['p-short', 1],
                ['p-mature', 2],
            ],
        );
    });

    it('never attributes another model decision reasoning to an unrelated portfolio trade', async () => {
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolio_trust_audit_history') {
                return makeQueryChain({
                    data: [
                        {
                            session_date: '2026-10-02',
                            portfolio_id: 'p-sys',
                            trust_rank: 1,
                            verdict: 'COLLECTING DATA',
                            live_days: 20,
                            days_needed: 160,
                            total_trades: 10,
                            excess_return_pct: 5,
                            p_seq: 0.7,
                            q_bh: 0.6,
                            alpaca_match_pct: 100,
                            alpaca_all_time_match_pct: 100,
                        },
                    ],
                    error: null,
                });
            }
            if (table === 'trades') {
                return makeQueryChain({
                    data: [
                        {
                            id: 'tr-sys',
                            portfolio_id: 'p-sys',
                            ticker: 'SPY',
                            signal: 'SELL',
                            quantity: 14,
                            price: 700,
                            executed_at: '2026-10-02T15:50:00-04:00',
                            alpaca_status: 'FILLED',
                            alpaca_order_id: 'alp-sys',
                            decision_id: null,
                        },
                    ],
                    error: null,
                });
            }
            if (table === 'decisions') {
                return makeQueryChain({
                    data: [
                        {
                            id: 'dec-other',
                            trade_id: 'tr-other',
                            ticker: 'SPY',
                            signal: 'SELL',
                            model_name: 'other-llm-model',
                            reasoning: 'Unrelated model thesis that must not leak.',
                            created_at: '2026-10-02T15:00:00-04:00',
                        },
                    ],
                    error: null,
                });
            }
            if (table === 'portfolios') {
                return makeQueryChain({
                    data: [{ id: 'p-sys', owner_id: 'sys-daily-spy-close-jev' }],
                    error: null,
                });
            }
            return makeQueryChain({ data: [], error: null });
        });

        const payload = await fetchArenaPayload({
            comparison: {
                portfolios: [
                    {
                        portfolioId: 'p-sys',
                        ownerId: 'sys-daily-spy-close-jev',
                        performance: [{ date: '2026-10-02', value: 0, totalEquity: 10000 }],
                    },
                ],
                startDate: '2026-10-02',
                endDate: '2026-10-02',
                benchmarkData: { SPY: [{ date: '2026-10-02', price: 700 }] },
            },
            trustAudits: {},
        });

        expect(payload.trades[0]?.reasoning_excerpt).not.toContain('Unrelated model thesis');
    });

    it('ranks historical snapshots by excess return descending when comparison series are absent', async () => {
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolio_trust_audit_history') {
                return makeQueryChain({
                    data: [
                        {
                            session_date: '2026-10-02',
                            portfolio_id: 'p-decay',
                            trust_rank: 4,
                            verdict: 'DECAYING',
                            live_days: 65,
                            days_needed: 180,
                            total_trades: 30,
                            excess_return_pct: 9,
                            p_seq: 0.01,
                            q_bh: 0.2,
                            alpaca_match_pct: 99,
                            alpaca_all_time_match_pct: 99,
                        },
                        {
                            session_date: '2026-10-02',
                            portfolio_id: 'p-noedge',
                            trust_rank: 3,
                            verdict: 'NO EDGE',
                            live_days: 65,
                            days_needed: 210,
                            total_trades: 30,
                            excess_return_pct: 4,
                            p_seq: 0.3,
                            q_bh: 0.5,
                            alpaca_match_pct: 99,
                            alpaca_all_time_match_pct: 99,
                        },
                        {
                            session_date: '2026-10-02',
                            portfolio_id: 'p-collect',
                            trust_rank: 2,
                            verdict: 'COLLECTING DATA',
                            live_days: 40,
                            days_needed: 190,
                            total_trades: 20,
                            excess_return_pct: 5,
                            p_seq: 0.7,
                            q_bh: 0.6,
                            alpaca_match_pct: 99,
                            alpaca_all_time_match_pct: 99,
                        },
                    ],
                    error: null,
                });
            }
            if (table === 'portfolios') {
                return makeQueryChain({
                    data: [
                        { id: 'p-decay', owner_id: 'sys-decay' },
                        { id: 'p-noedge', owner_id: 'sys-noedge' },
                        { id: 'p-collect', owner_id: 'sys-collect' },
                    ],
                    error: null,
                });
            }
            return makeQueryChain({ data: [], error: null });
        });

        const baseAudit = {
            as_of_date: '2026-11-18',
            computed_at: '2026-11-18T21:00:00Z',
            verdict: 'NO EDGE' as const,
            verdict_reason: '',
            live_days: 70,
            days_needed: 200,
            total_trades: 35,
            last_trade_at: '2026-11-18T15:50:00Z',
            portfolio_return_pct: 6,
            spy_return_pct: 1.5,
            excess_return_pct: 4.5,
            max_drawdown_pct: 3,
            info_ratio: 0.7,
            capm_alpha_annualized: 5,
            capm_beta: 0.9,
            p_hac: 0.3,
            p_boot: 0.3,
            p_seq: 0.4,
            q_bh: 0.5,
            p_holm: 0.9,
            cohort_size: 43,
            is_decaying: false,
            cusum_z: 0,
            rolling_60d_excess_pct: 4.5,
            up_day_excess_bps: 4,
            down_day_excess_bps: 2,
            alpaca_match_pct: 99,
            alpaca_all_time_match_pct: 99,
            auditor_passed: true,
            auditor_checked_at: null,
        };

        const payload = await fetchArenaPayload({
            comparison: undefined,
            trustAudits: {
                'p-decay': { ...baseAudit, portfolio_id: 'p-decay' },
                'p-noedge': { ...baseAudit, portfolio_id: 'p-noedge' },
                'p-collect': { ...baseAudit, portfolio_id: 'p-collect' },
            },
        });

        expect(payload.dailyTop5['2026-10-02']?.map((r) => [r.portfolio_id, r.trust_rank])).toEqual(
            [
                ['p-decay', 1],
                ['p-collect', 2],
                ['p-noedge', 3],
            ],
        );
    });

    it('projects trades.reasoning and prefers write-once snapshot in Arena receipts', async () => {
        let tradesSelect = '';
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolio_trust_audit_history') {
                return makeQueryChain({
                    data: [
                        {
                            session_date: '2026-10-02',
                            portfolio_id: 'p1',
                            trust_rank: 1,
                            verdict: 'COLLECTING DATA',
                            live_days: 22,
                            days_needed: 160,
                            total_trades: 12,
                            excess_return_pct: 5.5,
                            p_seq: 0.72,
                            q_bh: 0.61,
                            alpaca_match_pct: 100,
                            alpaca_all_time_match_pct: 100,
                        },
                    ],
                    error: null,
                });
            }
            if (table === 'trades') {
                const chain = makeQueryChain({
                    data: [
                        {
                            id: 'tr-snap',
                            portfolio_id: 'p1',
                            ticker: 'NVDA',
                            signal: 'BUY',
                            quantity: 5,
                            price: 120,
                            executed_at: '2026-10-02T15:58:00-04:00',
                            alpaca_status: 'FILLED',
                            alpaca_order_id: 'alp-1',
                            decision_id: 'dec-1',
                            reasoning: 'Snapshot written at fill time.',
                        },
                    ],
                    error: null,
                });
                chain.select = vi.fn((cols: string) => {
                    tradesSelect = cols;
                    return chain;
                });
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
            comparison: undefined,
            trustAudits: {},
        });

        expect(tradesSelect).toContain('reasoning');
        expect(payload.trades[0]?.reasoning_excerpt).toBe('Snapshot written at fill time.');
    });

    it('queries live and non-live portfolios separately with independent limits and merges receipts', async () => {
        const tradeFilters: string[][] = [];
        const tradeRanges: Array<{ ids: string[]; from: number; to: number }> = [];
        const tradeRows = [
            {
                id: 'tr-llm',
                portfolio_id: 'p-llm',
                ticker: 'SPY',
                signal: 'BUY',
                quantity: 2,
                price: 500,
                executed_at: '2026-10-02T15:00:00-04:00',
                alpaca_status: 'FILLED',
                alpaca_order_id: 'alp-llm',
                decision_id: null,
            },
            {
                id: 'tr-live',
                portfolio_id: 'p-live',
                ticker: 'BTC/USD',
                signal: 'BUY',
                quantity: 0.05,
                price: 48000,
                executed_at: '2026-10-02T15:01:00-04:00',
                alpaca_status: 'FILLED',
                alpaca_order_id: 'alp-live',
                decision_id: null,
            },
        ];
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolio_trust_audit_history') {
                return makeQueryChain({
                    data: [
                        {
                            session_date: '2026-10-02',
                            portfolio_id: 'p-llm',
                            trust_rank: 1,
                            verdict: 'COLLECTING DATA',
                            live_days: 22,
                            days_needed: 160,
                            total_trades: 12,
                            excess_return_pct: 5.5,
                            p_seq: 0.72,
                            q_bh: 0.61,
                            alpaca_match_pct: 100,
                        },
                        {
                            session_date: '2026-10-02',
                            portfolio_id: 'p-live',
                            trust_rank: 2,
                            verdict: 'COLLECTING DATA',
                            live_days: 22,
                            days_needed: 160,
                            total_trades: 900,
                            excess_return_pct: 4.5,
                            p_seq: 0.72,
                            q_bh: 0.61,
                            alpaca_match_pct: 100,
                        },
                    ],
                    error: null,
                });
            }
            if (table === 'portfolios') {
                return makeQueryChain({
                    data: [
                        { id: 'p-llm', owner_id: 'google/gemini-flash-lite' },
                        { id: 'p-live', owner_id: 'live-btc-trader' },
                    ],
                    error: null,
                });
            }
            if (table === 'trades') {
                let filterIds: string[] = [];
                let rangeFrom = 0;
                let rangeTo = Number.POSITIVE_INFINITY;
                const chain = makeQueryChain({ data: [], error: null });
                chain.select = vi.fn(() => chain);
                chain.in = vi.fn((_col: string, ids: string[]) => {
                    filterIds = ids;
                    tradeFilters.push(ids);
                    return chain;
                });
                chain.gte = vi.fn(() => chain);
                chain.order = vi.fn(() => chain);
                chain.range = vi.fn((from: number, to: number) => {
                    rangeFrom = from;
                    rangeTo = to;
                    tradeRanges.push({ ids: filterIds, from, to });
                    return chain;
                });
                // biome-ignore lint/suspicious/noThenProperty: Supabase query builders are thenables
                chain.then = (onFulfilled: (v: unknown) => unknown) =>
                    Promise.resolve({
                        data: tradeRows
                            .filter((row) => filterIds.includes(row.portfolio_id))
                            .slice(rangeFrom, rangeTo + 1),
                        error: null,
                    }).then(onFulfilled);
                return chain;
            }
            return makeQueryChain({ data: [], error: null });
        });

        const payload = await fetchArenaPayload({
            comparison: {
                portfolios: [
                    {
                        portfolioId: 'p-llm',
                        ownerId: 'google/gemini-flash-lite',
                        performance: [{ date: '2026-10-02', value: 0, totalEquity: 10000 }],
                    },
                    {
                        portfolioId: 'p-live',
                        ownerId: 'live-btc-trader',
                        performance: [{ date: '2026-10-02', value: 1, totalEquity: 10100 }],
                    },
                ],
                startDate: '2026-10-02',
                endDate: '2026-10-02',
                benchmarkData: { SPY: [{ date: '2026-10-02', price: 500 }] },
            },
            trustAudits: {},
        });

        expect(tradeFilters).toContainEqual(['p-llm']);
        expect(tradeFilters).toContainEqual(['p-live']);
        expect(tradeRanges).toContainEqual({ ids: ['p-llm'], from: 0, to: 999 });
        expect(tradeRanges).toContainEqual({ ids: ['p-live'], from: 0, to: 399 });
        expect(payload.trades.map((t) => t.id).sort()).toEqual(['tr-live', 'tr-llm']);
    });
});
