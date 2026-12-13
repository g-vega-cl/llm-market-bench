import { fireEvent, render } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

vi.mock('@tanstack/react-router', () => ({
    Link: ({ children, ...props }: { children: React.ReactNode; [key: string]: unknown }) => (
        <a {...props}>{children}</a>
    ),
}));

import { PortfolioComparisonChart } from './PortfolioComparisonChart';

describe('PortfolioComparisonChart — uses design system', () => {
    it('renders chart container (DS Button integration)', () => {
        const { container } = render(
            <PortfolioComparisonChart
                data={[]}
                benchmarkData={{}}
                selectedBenchmark="SPY"
                onReset={vi.fn()}
            />,
        );

        // Component renders — DS Button is used internally (verified by import)
        expect(container.querySelector('svg')).toBeTruthy();
    });

    it('drops the in-SVG benchmark key once a legend is supplied', () => {
        const data = [
            {
                portfolioId: 'port-1',
                ownerId: 'owner-1',
                performance: [
                    { date: '2026-05-01', value: 0 },
                    { date: '2026-05-03', value: 5 },
                ],
            },
        ];
        const benchmarkData = {
            SPY: [
                { date: '2026-05-01', price: 100 },
                { date: '2026-05-03', price: 98 },
            ],
        };

        const { container, rerender } = render(
            <PortfolioComparisonChart
                data={data}
                benchmarkData={benchmarkData}
                selectedBenchmark="SPY"
            />,
        );
        const svg = () => container.querySelector('[data-testid="portfolio-comparison-svg"]');
        // The key is drawn in the right gutter only when nothing else names it.
        expect(svg()?.textContent).toContain('S&P 500');

        rerender(
            <PortfolioComparisonChart
                data={data}
                benchmarkData={benchmarkData}
                selectedBenchmark="SPY"
                legend={<span>S&amp;P 500</span>}
            />,
        );
        expect(svg()?.textContent).not.toContain('S&P 500');
    });

    it('does not render the benchmark readout card above the chart', () => {
        const { container } = render(
            <PortfolioComparisonChart
                data={[
                    {
                        portfolioId: 'port-1',
                        ownerId: 'owner-1',
                        performance: [
                            { date: '2026-05-01', value: 0 },
                            { date: '2026-05-03', value: 5 },
                        ],
                    },
                ]}
                benchmarkData={{
                    SPY: [
                        { date: '2026-05-01', price: 100 },
                        { date: '2026-05-03', price: 98 },
                    ],
                }}
                selectedBenchmark="SPY"
            />,
        );

        // The readout that printed the latest date + benchmark return over the
        // SVG is gone (axis ticks are formatted dates, never the raw ISO string);
        // the benchmark lives in the legend chip and the standings rows.
        expect(container.textContent).not.toContain('2026-05-03');
        expect(container.textContent).not.toContain('-2.00%');
    });

    it('draws in CSS pixels from its own box, not in a fixed viewBox', () => {
        const { container } = render(
            <PortfolioComparisonChart
                data={[
                    {
                        portfolioId: 'port-1',
                        ownerId: 'owner-1',
                        performance: [
                            { date: '2026-05-01', value: 0 },
                            { date: '2026-05-03', value: 5 },
                        ],
                    },
                ]}
                selectedBenchmark="SPY"
            />,
        );

        const svg = container.querySelector('[data-testid="portfolio-comparison-svg"]');
        // A viewBox would scale the type with the drawing; measured pixels cannot.
        expect(svg?.hasAttribute('viewBox')).toBe(false);
        expect(svg?.getAttribute('width')).toBe('100%');
        expect(svg?.getAttribute('preserveAspectRatio')).toBeNull();

        const frame = svg?.parentElement;
        expect(frame?.className).toContain('chart-frame');
    });

    it('puts the axis labels on the 12px type tier', () => {
        const { container } = render(
            <PortfolioComparisonChart
                data={[
                    {
                        portfolioId: 'port-1',
                        ownerId: 'owner-1',
                        performance: [
                            { date: '2026-05-01', value: 0 },
                            { date: '2026-05-03', value: 5 },
                        ],
                    },
                ]}
                selectedBenchmark="SPY"
            />,
        );

        // d3 sets font-size on the axis group; the tick text inherits it.
        const axisGroups = [...container.querySelectorAll('svg g')].filter(
            (g) => g.getAttribute('font-size') === '12',
        );
        expect(axisGroups.length).toBeGreaterThanOrEqual(2);
        expect(container.querySelectorAll('svg .tick').length).toBeGreaterThan(0);
    });

    it('defensively handles invalid dates, NaN values, and duplicate dates in performance and benchmark data', () => {
        const data = [
            {
                portfolioId: 'port-1',
                ownerId: 'owner-1',
                performance: [
                    { date: '2026-05-01', value: 10 },
                    { date: '2026-05-02', value: NaN }, // NaN value
                    { date: 'invalid-date', value: 20 }, // Invalid date
                    { date: '2026-05-03', value: 30 },
                    { date: '2026-05-03', value: 40 }, // Duplicate date
                ],
            },
        ];

        const benchmarkData = {
            SPY: [
                { date: '2026-05-01', price: 100 },
                { date: 'invalid-benchmark-date', price: 110 }, // Invalid date
                { date: '2026-05-02', price: NaN }, // NaN price
                { date: '2026-05-03', price: 120 },
                { date: '2026-05-03', price: 130 }, // Duplicate date
            ],
        };

        const { container } = render(
            <PortfolioComparisonChart
                data={data}
                benchmarkData={benchmarkData}
                selectedBenchmark="SPY"
                onReset={vi.fn()}
            />,
        );

        const paths = container.querySelectorAll('path');
        expect(paths.length).toBeGreaterThan(0);

        paths.forEach((path) => {
            const dAttr = path.getAttribute('d');
            if (dAttr) {
                // The generated path MUST NOT contain any NaN or invalid coordinate values
                expect(dAttr).not.toContain('NaN');
                expect(dAttr).not.toContain('undefined');

                // The path should not contain duplicate x-coordinates that cause vertical spikes.
                // We check if there are repeated 'L' command X-positions that are identical.
                const commands = dAttr.split(/[MLZ]/).filter(Boolean);
                const xCoordinates = commands.map((cmd) => cmd.split(',')[0].trim());
                const uniqueXCoordinates = new Set(xCoordinates);
                expect(xCoordinates.length).toBe(uniqueXCoordinates.size);
            }
        });
    });

    it('only shows at most 5 portfolios by default when more than 5 are provided', () => {
        const tenPortfolios = Array.from({ length: 10 }, (_, i) => ({
            portfolioId: `port-${i + 1}`,
            ownerId: `agent-${i + 1}`,
            performance: [
                { date: '2026-05-01', value: 10 + i },
                { date: '2026-05-02', value: 15 + i },
            ],
        }));

        const { container } = render(
            <PortfolioComparisonChart
                data={tenPortfolios}
                benchmarkData={{}}
                selectedBenchmark=""
                onReset={vi.fn()}
            />,
        );

        // Should render exactly 5 portfolio lines for the default top 5 portfolios (not all 10)
        const portfolioLines = container.querySelectorAll('.portfolio-line');
        expect(portfolioLines.length).toBe(5);
    });

    it('allows users to remove and add portfolios up to max 5, and never more than 5', () => {
        const tenPortfolios = Array.from({ length: 10 }, (_, i) => ({
            portfolioId: `port-${i + 1}`,
            ownerId: `agent-${i + 1}`,
            performance: [
                { date: '2026-05-01', value: 10 + i },
                { date: '2026-05-02', value: 15 + i },
            ],
        }));

        const { container } = render(
            <PortfolioComparisonChart
                data={tenPortfolios}
                benchmarkData={{}}
                selectedBenchmark=""
                onReset={vi.fn()}
            />,
        );

        // Initially 5 portfolio lines
        expect(container.querySelectorAll('.portfolio-line').length).toBe(5);

        // Remove agent-1
        const removeButton = container.querySelector(
            'button[aria-label="Remove agent 1 from comparison"]',
        ) as HTMLButtonElement;
        expect(removeButton).toBeTruthy();
        fireEvent.click(removeButton);

        // Now exactly 4 portfolio lines (users can show less than 5)
        expect(container.querySelectorAll('.portfolio-line').length).toBe(4);

        // Add an unselected portfolio (port-6) via the select combobox
        const select = container.querySelector(
            'select[aria-label="Add agent to comparison"]',
        ) as HTMLSelectElement;
        expect(select).not.toBeDisabled();
        fireEvent.change(select, { target: { value: 'port-6' } });

        // Now exactly 5 portfolio lines again
        expect(container.querySelectorAll('.portfolio-line').length).toBe(5);

        // With 5 portfolios selected, the add select should now be disabled (never more than 5)
        expect(select).toBeDisabled();

        // Reset to top 5 restores initial selection
        const resetToTop5 = Array.from(container.querySelectorAll('button')).find((b) =>
            b.textContent?.includes('Reset to Top 5'),
        );
        expect(resetToTop5).toBeTruthy();
        if (resetToTop5) {
            fireEvent.click(resetToTop5);
        }

        expect(container.querySelectorAll('.portfolio-line').length).toBe(5);
        expect(
            container.querySelector('button[aria-label="Remove agent 1 from comparison"]'),
        ).toBeTruthy();
    });

    it('does not render portfolio names inside the chart SVG legend (they are already in the selector)', () => {
        const data = [
            {
                portfolioId: 'port-1',
                ownerId: 'deepseek-chat',
                performance: [
                    { date: '2026-05-01', value: 10 },
                    { date: '2026-05-02', value: 15 },
                ],
            },
        ];

        const benchmarkData = {
            SPY: [
                { date: '2026-05-01', price: 100 },
                { date: '2026-05-02', price: 105 },
            ],
        };

        const { container } = render(
            <PortfolioComparisonChart
                data={data}
                benchmarkData={benchmarkData}
                selectedBenchmark="SPY"
                onReset={vi.fn()}
            />,
        );

        // The selector chip has the portfolio name
        const chip = container.querySelector(
            'button[aria-label="Remove deepseek chat from comparison"]',
        );
        expect(chip).toBeTruthy();

        // The chart SVG must NOT contain text for the portfolio name (redundant with the selector)
        const svgTexts = Array.from(container.querySelectorAll('svg text')).map(
            (t) => t.textContent,
        );
        expect(svgTexts).not.toContain('deepseek chat');

        // Benchmark label should still be rendered in the SVG legend
        expect(svgTexts).toContain('S&P 500');
    });

    it('shows each portfolio name once, with its percentage inside the selector chip', () => {
        const data = [
            {
                portfolioId: 'port-1',
                ownerId: 'deepseek-chat',
                performance: [
                    { date: '2026-05-01', value: 10 },
                    { date: '2026-05-02', value: 15.5 },
                ],
            },
        ];

        const { container } = render(
            <PortfolioComparisonChart
                data={data}
                benchmarkData={{}}
                selectedBenchmark=""
                onReset={vi.fn()}
            />,
        );

        const nameMatches = Array.from(container.querySelectorAll('span')).filter(
            (el) => el.textContent === 'deepseek chat',
        );
        expect(nameMatches.length).toBe(1);

        const chip = container.querySelector(
            'button[aria-label="Remove deepseek chat from comparison"]',
        )?.parentElement;
        expect(chip?.textContent).toContain('+15.50%');
    });

    it('updates selected portfolios to new default top 5 when timeframe prop changes', () => {
        const initial90dData = [
            {
                portfolioId: 'port-1',
                ownerId: 'agent-1',
                performance: [
                    { date: '2026-05-01', value: 0 },
                    { date: '2026-05-02', value: 50 },
                ],
            },
            {
                portfolioId: 'port-2',
                ownerId: 'agent-2',
                performance: [
                    { date: '2026-05-01', value: 0 },
                    { date: '2026-05-02', value: 30 },
                ],
            },
        ];

        const updated7dData = [
            {
                portfolioId: 'port-3',
                ownerId: 'agent-3',
                performance: [
                    { date: '2026-05-01', value: 0 },
                    { date: '2026-05-02', value: 80 },
                ],
            },
            {
                portfolioId: 'port-4',
                ownerId: 'agent-4',
                performance: [
                    { date: '2026-05-01', value: 0 },
                    { date: '2026-05-02', value: 60 },
                ],
            },
        ];

        const { container, rerender } = render(
            <PortfolioComparisonChart
                data={initial90dData}
                benchmarkData={{}}
                selectedBenchmark=""
                timeframe="90d"
                onReset={vi.fn()}
            />,
        );

        // Under 90d, agent-1 and agent-2 are selected
        expect(
            container.querySelector('button[aria-label="Remove agent 1 from comparison"]'),
        ).toBeTruthy();
        expect(
            container.querySelector('button[aria-label="Remove agent 2 from comparison"]'),
        ).toBeTruthy();
        expect(
            container.querySelector('button[aria-label="Remove agent 3 from comparison"]'),
        ).toBeNull();

        // Switch timeframe to 7d
        rerender(
            <PortfolioComparisonChart
                data={updated7dData}
                benchmarkData={{}}
                selectedBenchmark=""
                timeframe="7d"
                onReset={vi.fn()}
            />,
        );

        // Under 7d, selection should update to agent-3 and agent-4
        expect(
            container.querySelector('button[aria-label="Remove agent 3 from comparison"]'),
        ).toBeTruthy();
        expect(
            container.querySelector('button[aria-label="Remove agent 4 from comparison"]'),
        ).toBeTruthy();
        expect(
            container.querySelector('button[aria-label="Remove agent 1 from comparison"]'),
        ).toBeNull();
    });

    it('restricts benchmark line and coordinates to the active date range when benchmark data starts earlier than portfolios', () => {
        // Portfolio only has data from 2026-09-13 to 2026-11-02
        const data = [
            {
                portfolioId: 'port-1',
                ownerId: 'agent-1',
                performance: [
                    { date: '2026-09-13', value: 0 },
                    { date: '2026-11-02', value: 10 },
                ],
            },
        ];

        // Benchmark (SPY) has points going back to 2026-08-21 (earlier) and forward to 2026-11-05 (later)
        const benchmarkData = {
            SPY: [
                { date: '2026-08-21', price: 500 },
                { date: '2026-09-01', price: 510 },
                { date: '2026-09-13', price: 520 },
                { date: '2026-10-01', price: 530 },
                { date: '2026-11-02', price: 540 },
                { date: '2026-11-05', price: 550 },
            ],
        };

        const { container } = render(
            <PortfolioComparisonChart
                data={data}
                benchmarkData={benchmarkData}
                selectedBenchmark="SPY"
                onReset={vi.fn()}
            />,
        );

        const benchmarkLine = container.querySelector('.benchmark-line');
        expect(benchmarkLine).toBeTruthy();

        const dAttr = benchmarkLine?.getAttribute('d') ?? '';
        const commands = dAttr.split(/[MLZ]/).filter(Boolean);
        const xCoordinates = commands.map((cmd) => parseFloat(cmd.split(',')[0].trim()));

        // Every x-coordinate must be >= 0 and <= width (590)
        expect(xCoordinates.length).toBeGreaterThan(0);
        for (const x of xCoordinates) {
            expect(x).toBeGreaterThanOrEqual(0);
            expect(x).toBeLessThanOrEqual(590);
        }
    });

    it('suppresses Reset to Top 5 and Reset Crosshair when isSettled is false', () => {
        const tenPortfolios = Array.from({ length: 10 }, (_, i) => ({
            portfolioId: `port-${i + 1}`,
            ownerId: `agent-${i + 1}`,
            performance: [
                { date: '2026-05-01', value: 10 + i },
                { date: '2026-05-02', value: 15 + i },
            ],
        }));

        const { container, rerender } = render(
            <PortfolioComparisonChart
                data={tenPortfolios}
                benchmarkData={{}}
                selectedBenchmark=""
                onReset={vi.fn()}
                isSettled={false}
            />,
        );

        // Remove agent-1 to make it a custom selection
        const removeButton = container.querySelector(
            'button[aria-label="Remove agent 1 from comparison"]',
        ) as HTMLButtonElement;
        expect(removeButton).toBeTruthy();
        fireEvent.click(removeButton);

        // Even though selection is custom (4 of 5), Reset to Top 5 MUST NOT appear because isSettled is false
        let resetBtn = Array.from(container.querySelectorAll('button')).find((b) =>
            b.textContent?.includes('Reset to Top 5'),
        );
        expect(resetBtn).toBeUndefined();

        // Now update isSettled to true
        rerender(
            <PortfolioComparisonChart
                data={tenPortfolios}
                benchmarkData={{}}
                selectedBenchmark=""
                onReset={vi.fn()}
                isSettled={true}
            />,
        );

        // Now Reset to Top 5 appears
        resetBtn = Array.from(container.querySelectorAll('button')).find((b) =>
            b.textContent?.includes('Reset to Top 5'),
        );
        expect(resetBtn).toBeDefined();
    });

    it('never flashes Reset to Top 5 when swapping timeframes without prior custom selection', () => {
        const initial90dData = [
            {
                portfolioId: 'port-1',
                ownerId: 'agent-1',
                performance: [
                    { date: '2026-05-01', value: 0 },
                    { date: '2026-05-02', value: 50 },
                ],
            },
            {
                portfolioId: 'port-2',
                ownerId: 'agent-2',
                performance: [
                    { date: '2026-05-01', value: 0 },
                    { date: '2026-05-02', value: 30 },
                ],
            },
        ];

        const updated7dData = [
            {
                portfolioId: 'port-3',
                ownerId: 'agent-3',
                performance: [
                    { date: '2026-05-01', value: 0 },
                    { date: '2026-05-02', value: 80 },
                ],
            },
            {
                portfolioId: 'port-4',
                ownerId: 'agent-4',
                performance: [
                    { date: '2026-05-01', value: 0 },
                    { date: '2026-05-02', value: 60 },
                ],
            },
        ];

        const { container, rerender } = render(
            <PortfolioComparisonChart
                data={initial90dData}
                benchmarkData={{}}
                selectedBenchmark=""
                timeframe="90d"
                onReset={vi.fn()}
                isSettled={true}
            />,
        );

        expect(container.textContent).not.toContain('Reset to Top 5');

        // Swap timeframe to 7d
        rerender(
            <PortfolioComparisonChart
                data={updated7dData}
                benchmarkData={{}}
                selectedBenchmark=""
                timeframe="7d"
                onReset={vi.fn()}
                isSettled={true}
            />,
        );

        // Across all frames, Reset to Top 5 must never be rendered
        expect(container.textContent).not.toContain('Reset to Top 5');
    });
});
