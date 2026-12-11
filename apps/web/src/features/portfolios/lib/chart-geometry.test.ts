import { describe, expect, it } from 'vitest';
import { buildChartGeometry } from './chart-geometry';

const range: [Date, Date] = [new Date('2026-11-10T00:00:00Z'), new Date('2026-12-10T00:00:00Z')];
const base = {
    dateRange: range,
    width: 260,
    height: 138,
};

const series = (points: { date: string; value: number }[]) => [
    { portfolioId: 'p-1', color: '#111111', points },
];

describe('buildChartGeometry', () => {
    it('returns an empty frame when there is nothing to draw', () => {
        const geometry = buildChartGeometry({ ...base, series: [] });

        expect(geometry.domain).toBeNull();
        expect(geometry.series).toHaveLength(0);
        expect(geometry.benchmark).toBeNull();
    });

    it('measures the benchmark in percent, not in price level', () => {
        // A 6.2 % fall from 600 to 562.8 must not drag the domain to 562.
        const geometry = buildChartGeometry({
            ...base,
            series: series([
                { date: '2026-11-10', value: 0 },
                { date: '2026-12-10', value: 5 },
            ]),
            benchmark: {
                ticker: 'SPY',
                points: [
                    { date: '2026-11-10', price: 600 },
                    { date: '2026-12-10', price: 562.8 },
                ],
            },
        });

        expect(geometry.domain?.max).toBeLessThan(10);
        expect(geometry.domain?.min).toBeGreaterThan(-10);
        expect(geometry.benchmark?.path).toContain('L');
    });

    it('pads the domain by 10 % of the spread, snapped to nice ticks', () => {
        const geometry = buildChartGeometry({
            ...base,
            series: series([
                { date: '2026-11-10', value: 0 },
                { date: '2026-12-10', value: 5 },
            ]),
        });

        // spread 5 -> padding 1 -> [ -1, 6 ] -> nice to [ -2, 6 ] or wider.
        expect(geometry.domain?.min).toBeLessThanOrEqual(-1);
        expect(geometry.domain?.max).toBeGreaterThanOrEqual(6);
    });

    it('drops points outside the window instead of overshooting the axis', () => {
        const geometry = buildChartGeometry({
            ...base,
            series: series([
                { date: '2026-10-01', value: 40 },
                { date: '2026-11-15', value: 1 },
                { date: '2026-12-20', value: 90 },
            ]),
        });

        // Only the in-range point survives, so a single-point series has no line
        // segment and cannot pull the domain to 40 or 90.
        expect(geometry.domain?.max).toBeLessThan(30);
        expect(geometry.series[0]?.path).not.toContain('90');
    });

    it('takes its colour from the caller and marks the last point', () => {
        const geometry = buildChartGeometry({
            ...base,
            series: series([
                { date: '2026-11-10', value: 0 },
                { date: '2026-12-10', value: 4 },
            ]),
        });

        expect(geometry.series[0]?.color).toBe('#111111');
        expect(geometry.series[0]?.last?.x).toBeCloseTo(260, 0);
    });

    it('labels ticks with a sign and a percent sign', () => {
        const geometry = buildChartGeometry({
            ...base,
            series: series([
                { date: '2026-11-10', value: -2 },
                { date: '2026-12-10', value: 6 },
            ]),
        });

        expect(geometry.yTicks.length).toBeGreaterThan(1);
        for (const tick of geometry.yTicks) expect(tick.label).toMatch(/^[+-]?\d+(\.\d)?%$/);
        expect(geometry.xTicks.length).toBeGreaterThan(1);
    });

    it('prints whole percent when the caller asks for it', () => {
        const geometry = buildChartGeometry({
            ...base,
            series: series([
                { date: '2026-11-10', value: -2 },
                { date: '2026-12-10', value: 6 },
            ]),
            yTickDecimals: 0,
        });

        for (const tick of geometry.yTicks) expect(tick.label).toMatch(/^[+-]?\d+%$/);
    });
});
