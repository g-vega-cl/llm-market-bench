import type { HomepageHeaderStat } from '@llm-market-bench/database';
import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { HomepageHeaderBar } from './HomepageHeaderBar';

function makeStat(
    over: Partial<HomepageHeaderStat> & { windowDays: HomepageHeaderStat['windowDays'] },
): HomepageHeaderStat {
    return {
        anchorDate: '2026-12-16',
        asOf: '2026-12-16',
        cohortSize: 6,
        bestExcessPct: null,
        avgExcessPct: null,
        medExcessPct: null,
        spyPct: null,
        ...over,
    };
}

const STATS: HomepageHeaderStat[] = [
    makeStat({
        windowDays: 1,
        cohortSize: 4,
        bestExcessPct: -0.54,
        avgExcessPct: -1.52,
        medExcessPct: -1.5,
        spyPct: 2.5,
    }),
    makeStat({
        windowDays: 7,
        cohortSize: 5,
        bestExcessPct: 7.32,
        avgExcessPct: 3.97,
        medExcessPct: 3.91,
        spyPct: -3.89,
    }),
    makeStat({
        windowDays: 30,
        cohortSize: 6,
        bestExcessPct: 13.62,
        avgExcessPct: 6.49,
        medExcessPct: 6.6,
        spyPct: -5.86,
    }),
    makeStat({
        windowDays: 90,
        cohortSize: 3,
        bestExcessPct: 16.25,
        avgExcessPct: -0.04,
        medExcessPct: 0,
        spyPct: 3.8,
    }),
    makeStat({
        windowDays: 0,
        cohortSize: 6,
        bestExcessPct: 18.78,
        avgExcessPct: 5.52,
        medExcessPct: 1.2,
        spyPct: null,
    }),
];

function rowCells(rowName: string): string[] {
    const row = screen.getByRole('rowheader', { name: rowName }).closest('tr') as HTMLElement;
    return within(row)
        .getAllByRole('cell')
        .map((cell) => cell.textContent ?? '');
}

describe('HomepageHeaderBar', () => {
    it('hides the hero title visually and renders the portfolio metric-rows table', () => {
        render(<HomepageHeaderBar stats={STATS} />);

        expect(screen.queryByText('Can AI outperform the market?')).toBeNull();
        expect(screen.queryByText(/Live Audit Edition/i)).toBeNull();
        expect(screen.queryByText(/Live autonomous portfolios/i)).toBeNull();
        expect(screen.queryByText(/^As of /i)).toBeNull();

        const heading = screen.getByRole('heading', { level: 1 });
        expect(heading).toHaveClass('sr-only');
        expect(heading).toHaveTextContent('Benchify Live Portfolio Arena');

        const title = screen.getByText('vs SPY');
        expect(title).toHaveClass('type-title');
        const vsSpyTh = screen.getByRole('columnheader', { name: 'vs SPY' });
        expect(vsSpyTh).toBeInTheDocument();
        expect(vsSpyTh.className).not.toContain('sm:');

        expect(screen.queryByRole('button')).toBeNull();
        expect(screen.queryByRole('link')).toBeNull();
        expect(screen.queryByRole('group', { name: 'Time window' })).toBeNull();
        expect(screen.queryByText(/books/i)).toBeNull();
        expect(screen.queryByText(/portfolios/i)).toBeNull();
        expect(screen.queryByText('Excess vs SPY')).toBeNull();
        expect(screen.queryByText(/Inspect books/i)).toBeNull();

        const table = screen.getByRole('table', { name: 'vs SPY' });
        expect(
            within(table)
                .getAllByRole('columnheader')
                .map((header) => header.textContent),
        ).toEqual(['vs SPY', '1D', '7D', '30D', '90D', 'All']);
        expect(
            within(table)
                .getAllByRole('rowheader')
                .map((header) => header.textContent),
        ).toEqual(['Best', 'Avg', 'Median']);

        expect(rowCells('Best')).toEqual(['-0.5%', '+7.3%', '+13.6%', '+16.3%', '+18.8%']);
        expect(rowCells('Avg')).toEqual(['-1.5%', '+4.0%', '+6.5%', '0.0%', '+5.5%']);
        expect(rowCells('Median')).toEqual(['-1.5%', '+3.9%', '+6.6%', '0.0%', '+1.2%']);

        expect(screen.getByText('+13.6%')).toHaveClass('text-success');
        expect(screen.getByText('-0.5%')).toHaveClass('text-danger');
        expect(screen.getAllByText('0.0%')[0]).toHaveClass('text-muted');
    });

    it('uses a single unbranded vs SPY header column', () => {
        render(<HomepageHeaderBar stats={STATS} />);

        const text = screen.getByTestId('homepage-header-bar').textContent ?? '';
        expect(screen.getByRole('columnheader', { name: 'vs SPY' })).toBeInTheDocument();
        expect(text.match(/vs SPY/gi)).toHaveLength(1);
        expect(text).not.toContain('Benchmark');
        expect(text).not.toContain('portfolios');
        expect(text).not.toContain('books');
        expect(text).not.toContain('SPY: ');
        expect(text).not.toContain('-5.86%');
    });

    it('renders em dashes (never 0.0%) for missing windows and empty stats', () => {
        render(<HomepageHeaderBar stats={[]} />);

        expect(screen.getByRole('columnheader', { name: 'vs SPY' })).toBeInTheDocument();
        expect(screen.queryByRole('link')).toBeNull();
        const table = screen.getByRole('table', { name: 'vs SPY' });
        expect(
            within(table)
                .getAllByRole('columnheader')
                .map((header) => header.textContent),
        ).toEqual(['vs SPY', '1D', '7D', '30D', '90D', 'All']);
        expect(rowCells('Best')).toEqual(['—', '—', '—', '—', '—']);
        expect(rowCells('Avg')).toEqual(['—', '—', '—', '—', '—']);
        expect(rowCells('Median')).toEqual(['—', '—', '—', '—', '—']);
        expect(screen.getByTestId('homepage-header-bar')).not.toHaveTextContent('0.0%');
    });

    it('renders a partial payload with missing 90D/All rows as em dashes', () => {
        render(<HomepageHeaderBar stats={STATS.slice(0, 3)} />);

        expect(screen.getByRole('columnheader', { name: 'vs SPY' })).toBeInTheDocument();
        expect(rowCells('Best')).toEqual(['-0.5%', '+7.3%', '+13.6%', '—', '—']);
        expect(rowCells('Avg')).toEqual(['-1.5%', '+4.0%', '+6.5%', '—', '—']);
        expect(rowCells('Median')).toEqual(['-1.5%', '+3.9%', '+6.6%', '—', '—']);
    });

    it('keeps the shared vs SPY header across sparse and full payloads', () => {
        const { rerender } = render(
            <HomepageHeaderBar stats={[makeStat({ windowDays: 30, cohortSize: 1 })]} />,
        );
        expect(screen.getByRole('columnheader', { name: 'vs SPY' })).toBeInTheDocument();

        rerender(<HomepageHeaderBar stats={STATS} />);
        expect(screen.getByRole('columnheader', { name: 'vs SPY' })).toBeInTheDocument();
        expect(screen.getByTestId('homepage-header-bar')).not.toHaveTextContent('portfolios');
    });
});
