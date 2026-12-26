import { describe, expect, it } from 'vitest';
import type { CandlestickBar } from '../components/SPYCandlestickChart';
import {
    buildAgentState,
    deriveTradeWindow,
    filterLastBars,
    isNyseHoliday,
    isRegularMarketHours,
    LIVE_TRADER_HISTORY_LIMITS,
    mergeBarSnapshot,
    mergeIncomingBar,
} from './fetch-intraday-tape';

describe('fetch-intraday-tape utilities', () => {
    it('filters strictly the last maxBars items', () => {
        const dummyBars: CandlestickBar[] = Array.from({ length: 80 }, (_, i) => ({
            time: `2026-10-29T15:${i.toString().padStart(2, '0')}:00Z`,
            open: 767.0 + i * 0.05,
            high: 767.5 + i * 0.05,
            low: 766.8 + i * 0.05,
            close: 767.2 + i * 0.05,
            volume: 1000 + i * 50,
        }));

        const filtered = filterLastBars(dummyBars, 60);
        expect(filtered).toHaveLength(60);
        expect(filtered[filtered.length - 1].close).toBe(dummyBars[dummyBars.length - 1].close);
    });

    it('returns empty array when bars is null or empty', () => {
        expect(filterLastBars(null)).toEqual([]);
        expect(filterLastBars(undefined)).toEqual([]);
        expect(filterLastBars([])).toEqual([]);
    });

    it('identifies market hours correctly', () => {
        // Wednesday 15:00 UTC (11:00 AM ET) -> open
        const openTime = new Date('2026-10-28T15:00:00Z');
        expect(isRegularMarketHours(openTime)).toBe(true);

        // Saturday 15:00 UTC -> closed
        const weekendTime = new Date('2026-10-31T15:00:00Z');
        expect(isRegularMarketHours(weekendTime)).toBe(false);

        // Wednesday 02:00 UTC -> closed
        const nightTime = new Date('2026-10-28T02:00:00Z');
        expect(isRegularMarketHours(nightTime)).toBe(false);

        // EST regular hours: Thursday 2026-12-24 11:00 AM EST (16:00 UTC) -> open
        expect(isRegularMarketHours(new Date('2026-12-24T16:00:00Z'))).toBe(true);
        // EST before open: Thursday 2026-12-24 09:00 AM EST (14:00 UTC) -> closed
        expect(isRegularMarketHours(new Date('2026-12-24T14:00:00Z'))).toBe(false);
        // EST after 4:00 PM close: Tuesday 2026-12-22 4:05 PM EST (21:05 UTC) -> closed
        expect(isRegularMarketHours(new Date('2026-12-22T21:05:00Z'))).toBe(false);

        // NYSE holidays -> closed
        expect(isRegularMarketHours(new Date('2026-12-25T16:39:00Z'))).toBe(false);
        expect(isNyseHoliday('2026-01-01')).toBe(true);
        expect(isNyseHoliday('2026-04-03')).toBe(true);
        expect(isNyseHoliday('2026-11-26')).toBe(true);
        expect(isNyseHoliday('2026-12-25')).toBe(true);
        expect(isNyseHoliday('2026-12-24')).toBe(false);
    });

    it('builds live agent state from feeling and trades payload', () => {
        const feeling = {
            confidence_score: 88,
            why_explanation: 'Holding support above 20 EMA',
            market_direction: 'BULLISH',
            sentiment_label: 'Momentum Breakout',
            model_used: 'Strata Orca',
            created_at: '2026-10-29T19:30:00Z',
        };
        const payload = {
            action: 'BUY' as const,
            technicals: { vwap: 582.5, rsi_14: 61.2, trend: 'BULLISH' },
            memories_consulted: ['Memory 1'],
        };

        const state = buildAgentState(feeling, payload);
        expect(state.action).toBe('BUY');
        expect(state.conviction).toBe(88);
        expect(state.marketDirection).toBe('BULLISH');
        expect(state.sentimentLabel).toBe('Momentum Breakout');
        expect(state.technicals?.vwap).toBe(582.5);
        expect(state.timestamp).toBe('2026-10-29T19:30:00Z');
        expect(state.lastUpdated).toContain('ET');
    });

    it('never fabricates technicals when the payload has none', () => {
        const state = buildAgentState({ created_at: '2026-10-29T19:30:00Z' }, null);
        expect(state.technicals).toBeUndefined();
    });

    it('passes through portfolio telemetry in buildAgentState', () => {
        const payload = {
            action: 'BUY' as const,
            portfolio: {
                total_equity: 10000,
                cash_balance: 8000,
                position_shares: 4,
                position_cost_basis: 500,
                position_market_value: 2000,
                unrealized_pnl: 0,
                realized_pnl: 0,
            },
        };
        const state = buildAgentState(null, payload);
        expect(state.portfolio?.total_equity).toBe(10000);
        expect(state.portfolio?.position_shares).toBe(4);
    });

    describe('mergeIncomingBar', () => {
        const baseBar: CandlestickBar = {
            time: '2026-10-30T16:00:00Z',
            open: 580.0,
            high: 581.0,
            low: 579.5,
            close: 580.5,
            volume: 1000,
        };

        it('initializes array with incoming bar when current tape is empty', () => {
            expect(mergeIncomingBar([], baseBar)).toEqual([baseBar]);
            expect(mergeIncomingBar(null, baseBar)).toEqual([baseBar]);
            expect(mergeIncomingBar([baseBar], null)).toEqual([baseBar]);
        });

        it('mutates forming bar in place when timestamp matches last bar', () => {
            const updatedTick: CandlestickBar = {
                time: '2026-10-30T16:00:00Z',
                open: 580.0,
                high: 582.0, // higher
                low: 579.0, // lower
                close: 581.5, // new close
                volume: 2500, // expanded volume
            };

            const result = mergeIncomingBar([baseBar], updatedTick);
            expect(result).toHaveLength(1);
            expect(result[0].open).toBe(580.0);
            expect(result[0].high).toBe(582.0);
            expect(result[0].low).toBe(579.0);
            expect(result[0].close).toBe(581.5);
            expect(result[0].volume).toBe(2500);
        });

        it('appends and shifts window when a new minute rolls over', () => {
            const nextMinuteBar: CandlestickBar = {
                time: '2026-10-30T16:01:00Z',
                open: 581.5,
                high: 582.5,
                low: 581.0,
                close: 582.2,
                volume: 1200,
            };

            const result = mergeIncomingBar([baseBar], nextMinuteBar, 2);
            expect(result).toHaveLength(2);
            expect(result[0]).toEqual(baseBar);
            expect(result[1]).toEqual(nextMinuteBar);

            // Roll over 3rd bar with maxBars = 2 -> shifts oldest out
            const thirdBar: CandlestickBar = {
                time: '2026-10-30T16:02:00Z',
                open: 582.2,
                high: 583.0,
                low: 582.0,
                close: 582.8,
                volume: 1100,
            };
            const rolled = mergeIncomingBar(result, thirdBar, 2);
            expect(rolled).toHaveLength(2);
            expect(rolled[0]).toEqual(nextMinuteBar);
            expect(rolled[1]).toEqual(thirdBar);
        });

        it('ignores out-of-order or stale bar timestamps', () => {
            const staleBar: CandlestickBar = {
                time: '2026-10-30T15:59:00Z',
                open: 578.0,
                high: 579.0,
                low: 577.5,
                close: 578.5,
                volume: 800,
            };
            const result = mergeIncomingBar([baseBar], staleBar);
            expect(result).toEqual([baseBar]);
        });
    });

    describe('mergeBarSnapshot', () => {
        const historyBars: CandlestickBar[] = Array.from({ length: 120 }, (_, i) => ({
            time: `2026-12-24T${String(14 + Math.floor(i / 60)).padStart(2, '0')}:${String(i % 60).padStart(2, '0')}:00Z`,
            open: 580 + i * 0.01,
            high: 581 + i * 0.01,
            low: 579 + i * 0.01,
            close: 580.5 + i * 0.01,
            volume: 1000 + i,
        }));

        it('keeps older history and overlays fresh snapshot bars', () => {
            const latest = historyBars[historyBars.length - 1];
            const updatedLatest: CandlestickBar = {
                ...latest,
                high: latest.high + 1,
                close: latest.close + 0.5,
            };
            const merged = mergeBarSnapshot(historyBars, [updatedLatest], 1440);

            expect(merged).toHaveLength(120);
            expect(merged[0]).toEqual(historyBars[0]);
            expect(merged[merged.length - 1].close).toBe(updatedLatest.close);
            expect(merged[merged.length - 1].high).toBe(updatedLatest.high);
        });

        it('truncates to maxBars after merging and keeps snapshot-only bars', () => {
            const freshBars: CandlestickBar[] = Array.from({ length: 5 }, (_, i) => ({
                time: `2026-12-26T04:${String(40 + i).padStart(2, '0')}:00Z`,
                open: 100,
                high: 101,
                low: 99,
                close: 100.5,
                volume: 10,
            }));
            const merged = mergeBarSnapshot(historyBars, freshBars, 60);

            expect(merged).toHaveLength(60);
            expect(merged[merged.length - 1].time).toBe('2026-12-26T04:44:00Z');
        });

        it('returns filtered current bars when snapshot is empty', () => {
            expect(mergeBarSnapshot(historyBars, [], 30)).toHaveLength(30);
            expect(mergeBarSnapshot(null, null, 30)).toEqual([]);
        });
    });

    describe('deriveTradeWindow', () => {
        it('spans from earliest bar through the last bar minute', () => {
            const bars: CandlestickBar[] = [
                {
                    time: '2026-12-24T14:30:00+00:00',
                    open: 1,
                    high: 1,
                    low: 1,
                    close: 1,
                    volume: 1,
                },
                {
                    time: '2026-12-24T20:59:00+00:00',
                    open: 1,
                    high: 1,
                    low: 1,
                    close: 1,
                    volume: 1,
                },
            ];
            const window = deriveTradeWindow(bars);

            expect(window).toEqual({
                startIso: '2026-12-24T14:30:00.000Z',
                endIso: '2026-12-24T20:59:59.999Z',
            });
        });

        it('returns null without usable bars', () => {
            expect(deriveTradeWindow([])).toBeNull();
            expect(deriveTradeWindow(null)).toBeNull();
            expect(
                deriveTradeWindow([{ time: 'bad', open: 0, high: 0, low: 0, close: 0, volume: 0 }]),
            ).toBeNull();
        });

        it('exposes chart history caps for both assets', () => {
            expect(LIVE_TRADER_HISTORY_LIMITS.SPY).toBe(1200);
            expect(LIVE_TRADER_HISTORY_LIMITS['BTC/USD']).toBe(1440);
        });
    });
});
