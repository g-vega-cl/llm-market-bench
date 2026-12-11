import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { CompactComparisonChart } from './CompactComparisonChart';

const range: [Date, Date] = [new Date('2026-11-10T00:00:00Z'), new Date('2026-12-10T00:00:00Z')];

const series = [
    {
        portfolioId: 'p-1',
        performance: [
            { date: '2026-11-10', value: 0 },
            { date: '2026-11-20', value: 2.5 },
            { date: '2026-12-10', value: 5.84 },
        ],
    },
    {
        portfolioId: 'p-2',
        performance: [
            { date: '2026-11-10', value: 0 },
            { date: '2026-12-10', value: 3.65 },
        ],
    },
];

const colors = { 'p-1': '#0ea5e9', 'p-2': '#10b981' };

describe('CompactComparisonChart', () => {
    it('draws one path per series in the wide frame’s colours', () => {
        const { container } = render(
            <CompactComparisonChart series={series} colors={colors} dateRange={range} />,
        );

        const strokes = [...container.querySelectorAll('path')].map((p) =>
            p.getAttribute('stroke'),
        );
        expect(strokes).toContain('#0ea5e9');
        expect(strokes).toContain('#10b981');
    });

    it('draws the benchmark as a dashed amber line', () => {
        const { container } = render(
            <CompactComparisonChart
                series={series}
                colors={colors}
                benchmarkTicker="SPY"
                benchmarkPoints={[
                    { date: '2026-11-10', price: 600 },
                    { date: '2026-12-10', price: 562.8 },
                ]}
                dateRange={range}
            />,
        );

        const spy = [...container.querySelectorAll('path')].find(
            (p) => p.getAttribute('stroke') === '#f59e0b',
        );
        expect(spy?.getAttribute('stroke-dasharray')).toBe('5 4');
    });

    it('keeps its axis labels on the 12px tier, not the 4px one', () => {
        const { container } = render(
            <CompactComparisonChart series={series} colors={colors} dateRange={range} />,
        );

        const sizes = [...container.querySelectorAll('text')].map((t) =>
            Number(t.getAttribute('font-size')),
        );
        expect(sizes.length).toBeGreaterThan(2);
        for (const size of sizes) expect(size).toBeGreaterThanOrEqual(12);
    });

    it('renders an axis with dates and percent ticks', () => {
        const { container } = render(
            <CompactComparisonChart series={series} colors={colors} dateRange={range} />,
        );

        const text = container.textContent ?? '';
        expect(text).toMatch(/Nov 1\d/);
        expect(text).toMatch(/[+-]?\d+%/);
    });

    it('says so instead of drawing an empty box', () => {
        const { container } = render(
            <CompactComparisonChart series={[]} colors={colors} dateRange={range} />,
        );

        expect(container.textContent).toContain('No curves plotted');
        expect(container.querySelectorAll('path')).toHaveLength(0);
    });

    it('is only shown below the swap width, by a rule that exists', () => {
        const css = readFileSync(resolve(process.cwd(), 'src/styles/app.css'), 'utf8');

        expect(css).toMatch(/\.chart-swap\s*\{[^}]*container-type:\s*inline-size/);
        expect(css).toMatch(/\.chart-swap > \.chart-compact\s*\{[^}]*display:\s*none/);
        expect(css).toMatch(
            /@container \(max-width: 34rem\)\s*\{\s*\.chart-swap > \.chart-wide\s*\{\s*display:\s*none/,
        );
    });
});
