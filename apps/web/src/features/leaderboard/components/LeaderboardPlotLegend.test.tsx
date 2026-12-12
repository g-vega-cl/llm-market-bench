import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { LeaderboardPlotLegend } from './LeaderboardPlotLegend';

const series = [
    {
        portfolioId: 'p-1',
        name: 'Jev Latest',
        returnPct: 5.84,
        colorClass: 'bg-sky-500',
    },
    {
        portfolioId: 'p-2',
        name: 'Sys Daily Spy Deepseek Flash',
        returnPct: 3.65,
        colorClass: 'bg-emerald-500',
    },
];

function renderLegend(overrides: Partial<React.ComponentProps<typeof LeaderboardPlotLegend>> = {}) {
    const onToggle = vi.fn();
    const utils = render(
        <LeaderboardPlotLegend
            series={series}
            benchmarkTicker="SPY"
            benchmarkLabel="S&P 500"
            benchmarkReturnPct={-6.18}
            onToggle={onToggle}
            {...overrides}
        />,
    );
    return { onToggle, ...utils };
}

describe('LeaderboardPlotLegend', () => {
    it('prints the benchmark chip with its window return', () => {
        renderLegend();

        expect(screen.getByText('S&P 500 (SPY)')).toBeTruthy();
        expect(screen.getByText('-6.18%')).toBeTruthy();
    });

    it('prints each chip’s standings return, not the curve end', () => {
        renderLegend();

        expect(screen.getByText('Jev Latest')).toBeTruthy();
        expect(screen.getByText('+5.84%')).toBeTruthy();
        expect(screen.getByText('+3.65%')).toBeTruthy();
    });

    it('toggles exactly the series the chip names', () => {
        const { onToggle } = renderLegend();

        fireEvent.click(screen.getByRole('button', { name: /Remove Jev Latest from the chart/ }));

        expect(onToggle).toHaveBeenCalledWith('p-1');
        expect(onToggle).toHaveBeenCalledTimes(1);
    });

    it('paints each chip with the swatch it was handed', () => {
        renderLegend();

        const chip = screen.getByRole('button', { name: /Remove Sys Daily Spy Deepseek Flash/ });
        expect(chip.innerHTML).toContain('bg-emerald-500');
        expect(chip.innerHTML).not.toContain('bg-sky-500');
    });

    it('explains itself when nothing is plotted', () => {
        renderLegend({ series: [] });

        expect(screen.getByText(/No curves plotted/)).toBeTruthy();
    });

    it('says the cohort has nothing plottable instead of inviting a click', () => {
        renderLegend({ series: [], hasPlottableRows: false });

        expect(screen.getByText(/No plottable curve in this cohort/)).toBeTruthy();
        expect(screen.queryByText(/tap Plot on a card/)).toBeNull();
    });

    it('states that chip values are standings returns and curves normalize', () => {
        renderLegend();

        expect(screen.getByText(/Chip values are the standings return/)).toBeTruthy();
        expect(screen.getByText(/top three by trustworthiness/)).toBeTruthy();
        expect(screen.getByText(/benchmark chip measures the whole window slice/)).toBeTruthy();
    });

    it('lays legend items in an equal-width fluid grid so portfolio cards match in width', () => {
        const { container } = renderLegend();
        const trough = container.querySelector('.voxel-trough') as HTMLElement;
        expect(trough.className).toContain('grid');
        expect(trough.className).toContain('minmax(min(100%,12rem),1fr)');
    });

    it('degrades a missing benchmark reading to a dash', () => {
        renderLegend({ benchmarkReturnPct: null });

        expect(screen.getByText('—')).toBeTruthy();
    });
});
