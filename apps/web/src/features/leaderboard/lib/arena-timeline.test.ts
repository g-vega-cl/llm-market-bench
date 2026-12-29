import type { ArenaPayload, PortfolioTrustAudit } from '@llm-market-bench/database';
import { describe, expect, it } from 'vitest';
import {
    assignArenaColors,
    buildAlignedSpyReturnSeries,
    buildArenaFrame,
    buildExcessReturnSeries,
    buildFallbackArenaPayload,
    compareExcessDesc,
    filterSessionsToCalendarWindow,
    isArenaEligible,
    MUTED_SERIES_COLOR,
    rankTrustAudits,
    VERDICT_LABEL,
} from './arena-timeline';

const BASE_PAYLOAD: ArenaPayload = {
    sessions: ['2026-10-01', '2026-10-02', '2026-10-03'],
    dailyTop5: {
        '2026-10-01': [
            {
                session_date: '2026-10-01',
                portfolio_id: 'p1',
                trust_rank: 1,
                verdict: 'COLLECTING DATA',
                live_days: 20,
                days_needed: 160,
                total_trades: 12,
                excess_return_pct: 4.0,
                p_seq: 0.72,
                q_bh: 0.65,
                alpaca_match_pct: 100,
            },
            {
                session_date: '2026-10-01',
                portfolio_id: 'p2',
                trust_rank: 2,
                verdict: 'NO EDGE',
                live_days: 65,
                days_needed: 210,
                total_trades: 25,
                excess_return_pct: 2.0,
                p_seq: 0.55,
                q_bh: 0.61,
                alpaca_match_pct: 95,
            },
        ],
        '2026-10-02': [
            {
                session_date: '2026-10-02',
                portfolio_id: 'p1',
                trust_rank: 1,
                verdict: 'COLLECTING DATA',
                live_days: 21,
                days_needed: 155,
                total_trades: 13,
                excess_return_pct: 5.2,
                p_seq: 0.7,
                q_bh: 0.62,
                alpaca_match_pct: 100,
            },
            {
                session_date: '2026-10-02',
                portfolio_id: 'p3',
                trust_rank: 2,
                verdict: 'COLLECTING DATA',
                live_days: 15,
                days_needed: 180,
                total_trades: 10,
                excess_return_pct: 3.1,
                p_seq: 0.78,
                q_bh: 0.68,
                alpaca_match_pct: 100,
            },
        ],
        '2026-10-03': [
            {
                session_date: '2026-10-03',
                portfolio_id: 'p1',
                trust_rank: 1,
                verdict: 'COLLECTING DATA',
                live_days: 22,
                days_needed: 150,
                total_trades: 14,
                excess_return_pct: 6.4,
                p_seq: 0.68,
                q_bh: 0.59,
                alpaca_match_pct: 100,
            },
            {
                session_date: '2026-10-03',
                portfolio_id: 'p3',
                trust_rank: 2,
                verdict: 'COLLECTING DATA',
                live_days: 16,
                days_needed: 175,
                total_trades: 11,
                excess_return_pct: 4.5,
                p_seq: 0.74,
                q_bh: 0.64,
                alpaca_match_pct: 100,
            },
        ],
    },
    excessSeries: {
        p1: [
            { date: '2026-10-01', excessPct: 0 },
            { date: '2026-10-02', excessPct: 1.2 },
            { date: '2026-10-03', excessPct: 2.4 },
        ],
        p2: [
            { date: '2026-10-01', excessPct: 0 },
            { date: '2026-10-02', excessPct: -0.4 },
            { date: '2026-10-03', excessPct: -0.9 },
        ],
        p3: [
            { date: '2026-10-02', excessPct: 0 },
            { date: '2026-10-03', excessPct: 1.4 },
        ],
    },
    trades: [
        {
            id: 't-future',
            portfolio_id: 'p1',
            ticker: 'MSFT',
            signal: 'BUY',
            quantity: 10,
            price: 440,
            executed_at: '2026-10-03T15:55:00-04:00',
            alpaca_status: 'FILLED',
            alpaca_order_id: 'alp-3',
            base_tx_hash: '0xabc3',
            anchor_lag_seconds: 12,
            reasoning_excerpt: 'Cloud earnings momentum.',
        },
        {
            id: 't-day1-p1',
            portfolio_id: 'p1',
            ticker: 'SPY',
            signal: 'BUY',
            quantity: 20,
            price: 590,
            executed_at: '2026-10-01T15:50:00-04:00',
            alpaca_status: 'FILLED',
            alpaca_order_id: 'alp-1',
            base_tx_hash: '0xabc1',
            anchor_lag_seconds: 8,
            reasoning_excerpt: 'Macro breadth confirmed.',
        },
        {
            id: 't-day1-p2',
            portfolio_id: 'p2',
            ticker: 'XLV',
            signal: 'SELL',
            quantity: 15,
            price: 145,
            executed_at: '2026-10-01T14:10:00-04:00',
            alpaca_status: 'REJECTED',
            alpaca_order_id: 'alp-2',
            base_tx_hash: null,
            anchor_lag_seconds: null,
            reasoning_excerpt: 'Healthcare rotation exit.',
        },
    ],
    portfolios: {
        p1: {
            portfolio_id: 'p1',
            owner_id: 'google/gemini-flash-lite',
            name: 'Gemini 3.5 Flash Lite',
            entity_type: 'llm',
            category_label: 'LLM',
        },
        p2: {
            portfolio_id: 'p2',
            owner_id: 'sys-sector-uncorr-7d',
            name: 'Sys Sector Uncorr 7d',
            entity_type: 'system',
            category_label: 'System',
        },
        p3: {
            portfolio_id: 'p3',
            owner_id: 'deepseek/deepseek-v4',
            name: 'DeepSeek V4',
            entity_type: 'llm',
            category_label: 'LLM',
        },
    },
};

describe('arena-timeline', () => {
    it('tracks entering and exiting models when Top-5 membership changes across sessions', () => {
        const frame = buildArenaFrame(BASE_PAYLOAD, 1, 'playhead', null);

        expect(frame.currentDate).toBe('2026-10-02');
        expect(frame.activeTop5.map((r) => r.portfolio_id)).toEqual(['p1', 'p3']);
        expect(frame.enteringIds).toEqual(['p3']);
        expect(frame.exitingIds).toEqual(['p2']);

        const exitingCurve = frame.curves.find((c) => c.portfolioId === 'p2');
        expect(exitingCurve?.status).toBe('exiting');
        const enteringCurve = frame.curves.find((c) => c.portfolioId === 'p3');
        expect(enteringCurve?.status).toBe('entering');
        expect(enteringCurve?.points).toEqual([{ date: '2026-10-02', excessPct: 0 }]);
    });

    it('enforces zero lookahead in playhead mode and carries forward prior fills on quiet days', () => {
        const frame = buildArenaFrame(BASE_PAYLOAD, 1, 'playhead', null);

        // Day 2 has no fills itself, so playhead carries forward p1's Day 1 fill,
        // excludes p2 (dropped out of Top 5 on Day 2), and excludes p1's Day 3 future fill.
        expect(frame.visibleTrades.map((t) => t.id)).toEqual(['t-day1-p1']);
        expect(frame.hasExactSessionFills).toBe(false);

        const latestFrame = buildArenaFrame(BASE_PAYLOAD, 1, 'latest', null);
        expect(latestFrame.visibleTrades.map((t) => t.id)).toEqual(['t-future', 't-day1-p1']);
    });

    it('filters visible trades when a specific model is selected', () => {
        const frame = buildArenaFrame(BASE_PAYLOAD, 2, 'playhead', 'p3');
        expect(frame.visibleTrades).toEqual([]);
    });

    it('computes active excess return curves vs SPY starting at 0% on each model inception', () => {
        const series = buildExcessReturnSeries(
            [
                { date: '2026-10-02', totalEquity: 10000 },
                { date: '2026-10-03', totalEquity: 10500 },
            ],
            [
                { date: '2026-10-01', price: 500 },
                { date: '2026-10-02', price: 500 },
                { date: '2026-10-03', price: 510 },
            ],
        );
        // Portfolio +5%, SPY +2% -> excess +3%
        expect(series).toEqual([
            { date: '2026-10-02', excessPct: 0 },
            { date: '2026-10-03', excessPct: 3 },
        ]);
    });

    it('aligns continuous 24/7 books to SPY sessions so weekend P&L counts from inception', () => {
        const series = buildExcessReturnSeries(
            [
                { date: '2026-12-25', totalEquity: 10000 },
                { date: '2026-12-26', totalEquity: 10050 },
                { date: '2026-12-27', totalEquity: 10100 },
                { date: '2026-12-28', totalEquity: 10200 },
            ],
            [
                { date: '2026-12-24', price: 500 },
                { date: '2026-12-28', price: 505 },
            ],
            true,
        );
        // Portfolio +2% since first mark, SPY +1% since the prior close -> excess +1%
        expect(series).toEqual([{ date: '2026-12-28', excessPct: 1 }]);
    });

    it('keeps the continuous series anchored at 0% when inception is a SPY session', () => {
        const series = buildExcessReturnSeries(
            [
                { date: '2026-12-28', totalEquity: 10000 },
                { date: '2026-12-29', totalEquity: 10200 },
            ],
            [
                { date: '2026-12-24', price: 500 },
                { date: '2026-12-28', price: 505 },
                { date: '2026-12-29', price: 510.05 },
            ],
            true,
        );
        expect(series).toEqual([
            { date: '2026-12-28', excessPct: 0 },
            { date: '2026-12-29', excessPct: 1 },
        ]);
    });

    it('ranks audits canonically and builds a graceful fallback payload when history is empty', () => {
        const makeAudit = (overrides: Partial<PortfolioTrustAudit>): PortfolioTrustAudit => ({
            portfolio_id: 'p1',
            as_of_date: '2026-10-03',
            computed_at: '2026-10-03T21:00:00Z',
            verdict: 'COLLECTING DATA',
            verdict_reason: '',
            live_days: 30,
            days_needed: 160,
            total_trades: 12,
            last_trade_at: '2026-10-03T15:50:00Z',
            portfolio_return_pct: 5,
            spy_return_pct: 1,
            excess_return_pct: 4,
            max_drawdown_pct: 2,
            info_ratio: 1,
            capm_alpha_annualized: 10,
            capm_beta: 0.8,
            p_hac: 0.2,
            p_boot: 0.2,
            p_seq: 0.7,
            q_bh: 0.6,
            p_holm: 0.8,
            cohort_size: 2,
            is_decaying: false,
            cusum_z: 0,
            rolling_60d_excess_pct: 4,
            up_day_excess_bps: 10,
            down_day_excess_bps: 5,
            alpaca_match_pct: 100,
            alpaca_all_time_match_pct: 100,
            auditor_passed: true,
            auditor_checked_at: null,
            ...overrides,
        });

        const ranked = rankTrustAudits([
            makeAudit({ portfolio_id: 'no-edge', verdict: 'NO EDGE', p_seq: 0.4 }),
            makeAudit({ portfolio_id: 'promoted', verdict: 'PROMOTED', p_seq: 0.02 }),
            makeAudit({ portfolio_id: 'collecting', verdict: 'COLLECTING DATA', p_seq: 0.8 }),
        ]);
        expect(ranked.map((r) => r.portfolio_id)).toEqual(['promoted', 'collecting', 'no-edge']);

        const fallback = buildFallbackArenaPayload({
            comparison: {
                portfolios: [
                    {
                        portfolioId: 'promoted',
                        ownerId: 'google/gemini-flash-lite',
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
                        { date: '2026-10-02', price: 505 },
                    ],
                },
            },
            trustAudits: {
                promoted: makeAudit({
                    portfolio_id: 'promoted',
                    verdict: 'PROMOTED',
                    live_days: 75,
                    total_trades: 24,
                    alpaca_match_pct: 99,
                    alpaca_all_time_match_pct: 99,
                    p_seq: 0.02,
                }),
                immature: makeAudit({
                    portfolio_id: 'immature',
                    verdict: 'COLLECTING DATA',
                    live_days: 45,
                    total_trades: 30,
                    alpaca_match_pct: 100,
                    alpaca_all_time_match_pct: 100,
                }),
            },
            trades: [],
        });
        expect(fallback.sessions).toEqual(['2026-10-01', '2026-10-02']);
        expect(fallback.dailyTop5['2026-10-02']?.map((r) => r.portfolio_id)).toEqual(['promoted']);
        expect(fallback.excessSeries.promoted).toEqual([
            { date: '2026-10-01', excessPct: 0 },
            { date: '2026-10-02', excessPct: 1 },
        ]);
    });

    it('includes a 24/7 BTC book in the fallback arena with weekend P&L', () => {
        const btcAudit: PortfolioTrustAudit = {
            portfolio_id: 'btc-jev',
            as_of_date: '2026-12-28',
            computed_at: '2026-12-28T21:00:00Z',
            verdict: 'COLLECTING DATA',
            verdict_reason: '',
            live_days: 1,
            days_needed: 180,
            total_trades: 47,
            last_trade_at: '2026-12-27T12:00:00Z',
            portfolio_return_pct: 2,
            spy_return_pct: 1,
            excess_return_pct: 1,
            max_drawdown_pct: 0.5,
            info_ratio: 0,
            capm_alpha_annualized: 0,
            capm_beta: 0,
            p_hac: 1,
            p_boot: 1,
            p_seq: 1,
            q_bh: 1,
            p_holm: 1,
            cohort_size: 34,
            is_decaying: false,
            cusum_z: 0,
            rolling_60d_excess_pct: 1,
            up_day_excess_bps: 0,
            down_day_excess_bps: 0,
            alpaca_match_pct: 100,
            alpaca_all_time_match_pct: 100,
            auditor_passed: true,
            auditor_checked_at: null,
        };
        const fallback = buildFallbackArenaPayload({
            comparison: {
                portfolios: [
                    {
                        portfolioId: 'btc-jev',
                        ownerId: 'live-btc-jev',
                        performance: [
                            { date: '2026-12-25', value: 0, totalEquity: 10000 },
                            { date: '2026-12-26', value: 0.5, totalEquity: 10050 },
                            { date: '2026-12-27', value: 1, totalEquity: 10100 },
                            { date: '2026-12-28', value: 2, totalEquity: 10200 },
                        ],
                    },
                ],
                startDate: '2026-12-25',
                endDate: '2026-12-28',
                benchmarkData: {
                    SPY: [
                        { date: '2026-12-24', price: 500 },
                        { date: '2026-12-28', price: 505 },
                    ],
                },
            },
            trustAudits: { 'btc-jev': btcAudit },
            trades: [],
        });

        expect(fallback.excessSeries['btc-jev']).toEqual([{ date: '2026-12-28', excessPct: 1 }]);
        expect(fallback.portfolios['btc-jev']?.name).toBe('Live BTC Jev');
        expect(fallback.dailyTop5['2026-12-28']?.map((r) => r.portfolio_id)).toContain('btc-jev');
    });

    it('enforces the Arena trustworthiness eligibility bar and 180D calendar window', () => {
        const baseAudit: PortfolioTrustAudit = {
            portfolio_id: 'eligible',
            as_of_date: '2026-12-14',
            computed_at: '2026-12-14T21:00:00Z',
            verdict: 'NO EDGE',
            verdict_reason: '',
            live_days: 60,
            days_needed: 180,
            total_trades: 10,
            last_trade_at: '2026-12-14T15:50:00Z',
            portfolio_return_pct: 5,
            spy_return_pct: 2,
            excess_return_pct: 3,
            max_drawdown_pct: 3,
            info_ratio: 0.6,
            capm_alpha_annualized: 4,
            capm_beta: 0.9,
            p_hac: 0.3,
            p_boot: 0.3,
            p_seq: 0.4,
            q_bh: 0.5,
            p_holm: 0.8,
            cohort_size: 43,
            is_decaying: false,
            cusum_z: 0,
            rolling_60d_excess_pct: 3,
            up_day_excess_bps: 3,
            down_day_excess_bps: 2,
            alpaca_match_pct: 95,
            alpaca_all_time_match_pct: 95,
            auditor_passed: true,
            auditor_checked_at: null,
        };

        expect(isArenaEligible(baseAudit)).toBe(true);
        expect(isArenaEligible({ ...baseAudit, live_days: 59 })).toBe(false);
        expect(isArenaEligible({ ...baseAudit, total_trades: 9 })).toBe(false);
        expect(isArenaEligible({ ...baseAudit, alpaca_match_pct: 94.9 })).toBe(false);
        expect(isArenaEligible({ ...baseAudit, auditor_passed: false })).toBe(false);
        expect(isArenaEligible({ ...baseAudit, verdict: 'COLLECTING DATA' })).toBe(false);
        expect(isArenaEligible({ ...baseAudit, verdict: 'DECAYING' })).toBe(false);

        const sessions = filterSessionsToCalendarWindow([
            '2026-06-01',
            '2026-06-18',
            '2026-08-21',
            '2026-12-14',
        ]);
        expect(sessions).toEqual(['2026-06-18', '2026-08-21', '2026-12-14']);

        expect(
            buildAlignedSpyReturnSeries(
                ['2026-08-21', '2026-10-01', '2026-12-14'],
                [
                    { date: '2026-08-01', price: 480 },
                    { date: '2026-08-21', price: 500 },
                    { date: '2026-10-01', price: 515 },
                    { date: '2026-12-14', price: 550 },
                ],
            ),
        ).toEqual([
            { date: '2026-08-21', price: 500, cumReturnPct: 0 },
            { date: '2026-10-01', price: 515, cumReturnPct: 3 },
            { date: '2026-12-14', price: 550, cumReturnPct: 10 },
        ]);
    });

    it('ranks chart series by excess return descending and mutes rank 6+ colors', () => {
        const ordered = [
            { portfolio_id: 'a', excess_return_pct: 2.0, p_seq: 0.1 },
            { portfolio_id: 'b', excess_return_pct: 8.5, p_seq: 0.8 },
            { portfolio_id: 'c', excess_return_pct: 8.5, p_seq: 0.2 },
        ].sort(compareExcessDesc);
        expect(ordered.map((r) => r.portfolio_id)).toEqual(['c', 'b', 'a']);

        const ids = ['p1', 'p2', 'p3', 'p4', 'p5', 'p6'];
        const colors = assignArenaColors({
            sessions: ['2026-10-01'],
            dailyTop5: {
                '2026-10-01': ids.map((id, idx) => ({
                    session_date: '2026-10-01',
                    portfolio_id: id,
                    trust_rank: idx + 1,
                    verdict: 'COLLECTING DATA' as const,
                    live_days: 10,
                    days_needed: null,
                    total_trades: 5,
                    excess_return_pct: 10 - idx,
                    p_seq: 0.5,
                    q_bh: 0.5,
                    alpaca_match_pct: 0,
                })),
            },
            excessSeries: {},
            trades: [],
            portfolios: {},
        });
        expect(colors.p1.stroke).not.toBe(MUTED_SERIES_COLOR.stroke);
        expect(colors.p5.stroke).not.toBe(MUTED_SERIES_COLOR.stroke);
        expect(colors.p6).toEqual(MUTED_SERIES_COLOR);
    });

    it('renders the NO EDGE verdict with the UNPROVEN display label', () => {
        expect(VERDICT_LABEL).toEqual({
            PROMOTED: 'PROMOTED',
            'COLLECTING DATA': 'COLLECTING DATA',
            'NO EDGE': 'UNPROVEN',
            DECAYING: 'DECAYING',
        });
    });

    it('hides live-trader fills by default, reveals them on demand, and favors live selection', () => {
        const livePortfolio = {
            portfolio_id: 'p-live',
            owner_id: 'live-btc-trader',
            name: 'Live BTC Auto-Go',
            entity_type: 'system' as const,
            category_label: 'System' as const,
        };
        const liveTrades = Array.from({ length: 12 }, (_, idx) => ({
            ...BASE_PAYLOAD.trades[0],
            id: `t-live-${idx}`,
            portfolio_id: 'p-live',
            ticker: 'BTC/USD',
            executed_at: `2026-10-01T15:${String(50 - idx).padStart(2, '0')}:00-04:00`,
        }));
        const nonLiveTrade = {
            ...BASE_PAYLOAD.trades[1],
            id: 't-non-live',
            portfolio_id: 'p1',
            executed_at: '2026-10-01T14:00:00-04:00',
        };
        const payload: ArenaPayload = {
            ...BASE_PAYLOAD,
            sessions: ['2026-10-01'],
            dailyTop5: {
                '2026-10-01': [
                    {
                        ...BASE_PAYLOAD.dailyTop5['2026-10-01'][0],
                        portfolio_id: 'p1',
                        trust_rank: 1,
                    },
                    {
                        ...BASE_PAYLOAD.dailyTop5['2026-10-01'][0],
                        portfolio_id: 'p-live',
                        trust_rank: 2,
                    },
                ],
            },
            excessSeries: {
                p1: [{ date: '2026-10-01', excessPct: 1 }],
                'p-live': [{ date: '2026-10-01', excessPct: 2 }],
            },
            trades: [...liveTrades, nonLiveTrade],
            portfolios: { ...BASE_PAYLOAD.portfolios, 'p-live': livePortfolio },
        };

        const hiddenFrame = buildArenaFrame(payload, 0, 'playhead', null);
        expect(hiddenFrame.visibleTrades.map((t) => t.id)).toEqual(['t-non-live']);

        const shownFrame = buildArenaFrame(payload, 0, 'playhead', null, true);
        expect(shownFrame.visibleTrades).toHaveLength(12);
        expect(shownFrame.visibleTrades[0]?.id).toBe('t-live-0');

        const selectedFrame = buildArenaFrame(payload, 0, 'playhead', 'p-live');
        expect(selectedFrame.visibleTrades).toHaveLength(12);
        expect(selectedFrame.visibleTrades.every((t) => t.portfolio_id === 'p-live')).toBe(true);
    });
});
