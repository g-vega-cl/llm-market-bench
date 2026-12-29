import type { PortfolioTrustAudit } from '@llm-market-bench/database';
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

function makeArenaAudit(
    portfolio_id: string,
    over: Partial<PortfolioTrustAudit> = {},
): PortfolioTrustAudit {
    return {
        portfolio_id,
        as_of_date: '2026-11-18',
        computed_at: '2026-11-18T21:00:00Z',
        verdict: 'NO EDGE',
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
        cohort_size: 32,
        is_decaying: false,
        cusum_z: 0,
        rolling_60d_excess_pct: 4.5,
        up_day_excess_bps: 4,
        down_day_excess_bps: 2,
        alpaca_match_pct: 99,
        alpaca_all_time_match_pct: 99,
        auditor_passed: true,
        auditor_checked_at: null,
        ...over,
    };
}

describe('fetchArenaPayload archived filtering', () => {
    beforeEach(() => {
        vi.clearAllMocks();
    });

    it('excludes an archived owner from eligibility, top-5, meta, series and trades', async () => {
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolio_trust_audit_history') {
                return makeQueryChain({
                    data: [
                        {
                            session_date: '2026-10-02',
                            portfolio_id: 'p-arch',
                            trust_rank: 1,
                            verdict: 'NO EDGE',
                            live_days: 70,
                            days_needed: 200,
                            total_trades: 35,
                            excess_return_pct: 9,
                            p_seq: 0.01,
                            q_bh: 0.2,
                            alpaca_match_pct: 99,
                            alpaca_all_time_match_pct: 99,
                        },
                        {
                            session_date: '2026-10-02',
                            portfolio_id: 'p-active',
                            trust_rank: 2,
                            verdict: 'NO EDGE',
                            live_days: 70,
                            days_needed: 200,
                            total_trades: 35,
                            excess_return_pct: 4,
                            p_seq: 0.3,
                            q_bh: 0.5,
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
                        { id: 'p-arch', owner_id: 'deepseek-v4-flash' },
                        { id: 'p-active', owner_id: 'sys-sector-uncorr-7d' },
                    ],
                    error: null,
                });
            }
            if (table === 'trades') {
                return makeQueryChain({
                    data: [
                        {
                            id: 'tr-arch',
                            portfolio_id: 'p-arch',
                            ticker: 'SPY',
                            signal: 'BUY',
                            quantity: 1,
                            price: 500,
                            executed_at: '2026-10-02T15:50:00Z',
                            alpaca_status: 'FILLED',
                            alpaca_order_id: 'alp-1',
                            decision_id: null,
                        },
                        {
                            id: 'tr-active',
                            portfolio_id: 'p-active',
                            ticker: 'SPY',
                            signal: 'BUY',
                            quantity: 1,
                            price: 500,
                            executed_at: '2026-10-02T15:50:00Z',
                            alpaca_status: 'FILLED',
                            alpaca_order_id: 'alp-2',
                            decision_id: null,
                        },
                    ],
                    error: null,
                });
            }
            return makeQueryChain({ data: [], error: null });
        });

        const payload = await fetchArenaPayload({
            comparison: undefined,
            trustAudits: {
                'p-arch': makeArenaAudit('p-arch', { verdict: 'NO EDGE', p_seq: 0.01 }),
                'p-active': makeArenaAudit('p-active', { verdict: 'NO EDGE', p_seq: 0.3 }),
            },
        });

        expect(payload.dailyTop5['2026-10-02']?.map((r) => r.portfolio_id)).toEqual(['p-active']);
        expect(payload.excessSeries['p-arch']).toBeUndefined();
        expect(payload.portfolios['p-arch']).toBeUndefined();
        expect(payload.portfolios['p-active']?.owner_id).toBe('sys-sector-uncorr-7d');
        expect(payload.trades.map((t) => t.portfolio_id)).toEqual(['p-active']);
    });

    it('keeps meta for every active audit, incl. ineligible ones, and none for archived ids', async () => {
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolios') {
                return makeQueryChain({
                    data: [
                        { id: 'p-elig', owner_id: 'sys-max-pain' },
                        { id: 'p-inelig', owner_id: 'live-spy-trader' },
                        { id: 'p-arch', owner_id: 'deepseek-v4-flash' },
                        { id: 'p-inelig-arch', owner_id: 'sys-daily-spy-deepseek-v4-flash' },
                    ],
                    error: null,
                });
            }
            return makeQueryChain({ data: [], error: null });
        });

        const payload = await fetchArenaPayload({
            comparison: undefined,
            trustAudits: {
                'p-elig': makeArenaAudit('p-elig'),
                'p-inelig': makeArenaAudit('p-inelig', {
                    verdict: 'COLLECTING DATA',
                    live_days: 40,
                    total_trades: 12,
                }),
                'p-arch': makeArenaAudit('p-arch', {
                    verdict: 'COLLECTING DATA',
                    live_days: 40,
                }),
                'p-inelig-arch': makeArenaAudit('p-inelig-arch', {
                    verdict: 'COLLECTING DATA',
                    live_days: 40,
                }),
            },
        });

        expect(Object.keys(payload.portfolios).sort()).toEqual(['p-elig', 'p-inelig']);
        expect(payload.portfolios['p-inelig']?.category_label).toBe('System');
        expect(payload.portfolios['p-elig']?.category_label).toBe('System');
    });

    it('keeps full active meta in the empty-eligible early return', async () => {
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolios') {
                return makeQueryChain({
                    data: [
                        { id: 'p-inelig', owner_id: 'live-spy-trader' },
                        { id: 'p-arch', owner_id: 'deepseek-v4-flash' },
                    ],
                    error: null,
                });
            }
            return makeQueryChain({ data: [], error: null });
        });

        const payload = await fetchArenaPayload({
            comparison: undefined,
            trustAudits: {
                'p-inelig': makeArenaAudit('p-inelig', {
                    verdict: 'COLLECTING DATA',
                    live_days: 40,
                    total_trades: 12,
                }),
                'p-arch': makeArenaAudit('p-arch', {
                    verdict: 'COLLECTING DATA',
                    live_days: 40,
                }),
            },
        });

        expect(payload.sessions).toEqual([]);
        expect(Object.keys(payload.portfolios)).toEqual(['p-inelig']);
        expect(payload.portfolios['p-inelig']?.owner_id).toBe('live-spy-trader');
    });

    it('filters archived rows in the degraded no-audit fallback (hasAuditGate=false)', async () => {
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolio_trust_audit_history') {
                return makeQueryChain({
                    data: [
                        {
                            session_date: '2026-10-02',
                            portfolio_id: 'p-arch',
                            trust_rank: 1,
                            verdict: 'NO EDGE',
                            live_days: 70,
                            days_needed: 200,
                            total_trades: 35,
                            excess_return_pct: 9,
                            p_seq: 0.01,
                            q_bh: 0.2,
                            alpaca_match_pct: 99,
                            alpaca_all_time_match_pct: 99,
                        },
                        {
                            session_date: '2026-10-02',
                            portfolio_id: 'p-active',
                            trust_rank: 2,
                            verdict: 'NO EDGE',
                            live_days: 70,
                            days_needed: 200,
                            total_trades: 35,
                            excess_return_pct: 4,
                            p_seq: 0.3,
                            q_bh: 0.5,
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
                        { id: 'p-arch', owner_id: 'deepseek-v4-flash' },
                        { id: 'p-active', owner_id: 'sys-max-pain' },
                    ],
                    error: null,
                });
            }
            if (table === 'trades') {
                return makeQueryChain({
                    data: [
                        {
                            id: 'tr-active',
                            portfolio_id: 'p-active',
                            ticker: 'SPY',
                            signal: 'BUY',
                            quantity: 1,
                            price: 500,
                            executed_at: '2026-10-02T15:50:00Z',
                            alpaca_status: 'FILLED',
                            alpaca_order_id: 'alp-1',
                            decision_id: null,
                        },
                    ],
                    error: null,
                });
            }
            return makeQueryChain({ data: [], error: null });
        });

        const payload = await fetchArenaPayload({
            comparison: undefined,
            trustAudits: {},
        });

        expect(payload.dailyTop5['2026-10-02']?.map((r) => r.portfolio_id)).toEqual(['p-active']);
        expect(payload.excessSeries['p-arch']).toBeUndefined();
        expect(payload.trades.every((t) => t.portfolio_id !== 'p-arch')).toBe(true);
    });

    it('fails closed when the owner lookup fails', async () => {
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolio_trust_audit_history') {
                return makeQueryChain({
                    data: [
                        {
                            session_date: '2026-10-02',
                            portfolio_id: 'p-arch',
                            trust_rank: 1,
                            verdict: 'NO EDGE',
                            live_days: 70,
                            days_needed: 200,
                            total_trades: 35,
                            excess_return_pct: 9,
                            p_seq: 0.01,
                            q_bh: 0.2,
                            alpaca_match_pct: 99,
                            alpaca_all_time_match_pct: 99,
                        },
                    ],
                    error: null,
                });
            }
            if (table === 'portfolios') {
                return makeQueryChain({ data: null, error: { message: 'boom' } });
            }
            return makeQueryChain({ data: [], error: null });
        });

        const noAuditGate = await fetchArenaPayload({ comparison: undefined, trustAudits: {} });
        expect(noAuditGate).toEqual({
            sessions: [],
            dailyTop5: {},
            excessSeries: {},
            trades: [],
            portfolios: {},
        });

        const withAuditGate = await fetchArenaPayload({
            comparison: undefined,
            trustAudits: { p1: makeArenaAudit('p1') },
        });
        expect(withAuditGate).toEqual({
            sessions: [],
            dailyTop5: {},
            excessSeries: {},
            trades: [],
            portfolios: {},
        });
    });

    it('fails closed on the primary comparison path when DB owner is missing or archived', async () => {
        mockFrom.mockImplementation((table: string) => {
            if (table === 'portfolios') {
                return makeQueryChain({
                    data: [
                        { id: 'p-active', owner_id: 'sys-max-pain' },
                        { id: 'p-stale-arch', owner_id: 'deepseek-v4-flash' },
                    ],
                    error: null,
                });
            }
            return makeQueryChain({ data: [], error: null });
        });

        const payload = await fetchArenaPayload({
            comparison: {
                portfolios: [
                    {
                        portfolioId: 'p-active',
                        ownerId: 'sys-max-pain',
                        performance: [
                            { date: '2026-10-01', value: 0, totalEquity: 10000 },
                            { date: '2026-10-02', value: 2, totalEquity: 10200 },
                        ],
                    },
                    {
                        portfolioId: 'p-missing',
                        ownerId: 'sys-ghost',
                        performance: [
                            { date: '2026-10-01', value: 0, totalEquity: 10000 },
                            { date: '2026-10-02', value: 50, totalEquity: 15000 },
                        ],
                    },
                    {
                        portfolioId: 'p-stale-arch',
                        ownerId: 'sys-spoofed-active',
                        performance: [
                            { date: '2026-10-01', value: 0, totalEquity: 10000 },
                            { date: '2026-10-02', value: 80, totalEquity: 18000 },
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
            trustAudits: {},
        });

        expect(payload.dailyTop5['2026-10-02']?.map((r) => r.portfolio_id)).toEqual(['p-active']);
        expect(Object.keys(payload.excessSeries)).toEqual(['p-active']);
        expect(Object.keys(payload.portfolios)).toEqual(['p-active']);
    });
});
