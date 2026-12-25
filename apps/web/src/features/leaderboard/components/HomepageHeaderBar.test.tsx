import type { HomepageHeaderStat } from '@llm-market-bench/database';
import { fireEvent, render, screen } from '@testing-library/react';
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
];

const EMPTY_1D_STATS: HomepageHeaderStat[] = [
    makeStat({ windowDays: 1, spyPct: null, cohortSize: 0 }),
    STATS[1],
    STATS[2],
];

describe('HomepageHeaderBar', () => {
    it('hides the hero title visually, uses an sr-only h1, and defaults to 30D', () => {
        render(<HomepageHeaderBar stats={STATS} />);

        expect(screen.queryByText('Can AI outperform the market?')).toBeNull();
        const heading = screen.getByRole('heading', { level: 1 });
        expect(heading).toHaveClass('sr-only');
        expect(screen.queryByText(/Live Audit Edition/i)).toBeNull();
        expect(screen.queryByText(/Live autonomous portfolios/i)).toBeNull();
        expect(screen.queryByText(/^As of /i)).toBeNull();
        expect(screen.getByRole('button', { name: '30D' })).toHaveAttribute('aria-pressed', 'true');
        expect(screen.getByRole('button', { name: '1D' })).toHaveAttribute('aria-pressed', 'false');

        const bar = screen.getByTestId('homepage-header-bar');
        expect(bar).toHaveTextContent("Active portfolios: 6 books' excess vs SPY:");
        expect(bar).not.toHaveTextContent('books vs SPY');
        expect(bar).toHaveTextContent('Best +13.62%');
        expect(bar).toHaveTextContent('Avg +6.49%');
        expect(bar).toHaveTextContent('Med +6.60%');
        expect(bar).not.toHaveTextContent('Benchmark');
        expect(bar).not.toHaveTextContent('-5.86%');
        expect(screen.getByText('+13.62%')).toHaveClass('text-success');
    });

    it('uses the singular possessive for a one-book cohort', () => {
        render(
            <HomepageHeaderBar
                stats={[
                    makeStat({
                        windowDays: 30,
                        cohortSize: 1,
                        bestExcessPct: 1.2,
                        avgExcessPct: 1.2,
                        medExcessPct: 1.2,
                        spyPct: 2,
                    }),
                ]}
            />,
        );

        expect(screen.getByTestId('homepage-header-bar')).toHaveTextContent(
            "Active portfolios: 1 book's excess vs SPY:",
        );
    });

    it('switches every number client-side and colours by sign', () => {
        render(<HomepageHeaderBar stats={STATS} />);

        fireEvent.click(screen.getByRole('button', { name: '1D' }));

        expect(screen.getByRole('button', { name: '1D' })).toHaveAttribute('aria-pressed', 'true');
        expect(screen.getByRole('button', { name: '30D' })).toHaveAttribute(
            'aria-pressed',
            'false',
        );
        const bar = screen.getByTestId('homepage-header-bar');
        expect(bar).toHaveTextContent("Active portfolios: 4 books' excess vs SPY:");
        expect(bar).toHaveTextContent('Best -0.54%');
        expect(bar).toHaveTextContent('Avg -1.52%');
        expect(bar).toHaveTextContent('Med -1.50%');
        expect(bar).not.toHaveTextContent('+2.50%');
        expect(screen.getByText('-1.52%')).toHaveClass('text-danger');
    });

    it('renders em dashes (never 0.00%) when a window has no cohort data', () => {
        render(<HomepageHeaderBar stats={EMPTY_1D_STATS} />);

        fireEvent.click(screen.getByRole('button', { name: '1D' }));

        const bar = screen.getByTestId('homepage-header-bar');
        expect(bar).toHaveTextContent("Active portfolios: 0 books' excess vs SPY:");
        expect(bar).toHaveTextContent('Best —');
        expect(bar).toHaveTextContent('Avg —');
        expect(bar).toHaveTextContent('Med —');
        expect(bar).not.toHaveTextContent('SPY: —');
        expect(bar).not.toHaveTextContent('0.00%');
    });

    it('renders em dashes for every value when the loader returned nothing', () => {
        render(<HomepageHeaderBar stats={[]} />);

        const bar = screen.getByTestId('homepage-header-bar');
        expect(bar).toHaveTextContent("0 books' excess vs SPY:");
        expect(bar).toHaveTextContent('Best —');
        expect(bar).toHaveTextContent('Avg —');
        expect(bar).toHaveTextContent('Med —');
        expect(bar).not.toHaveTextContent('SPY: —');
    });

    it('fades the values only after a window switch, never on first paint', () => {
        render(<HomepageHeaderBar stats={STATS} />);

        expect(screen.getByText('+13.62%').parentElement).not.toHaveClass('header-stat-swap');

        fireEvent.click(screen.getByRole('button', { name: '30D' }));
        expect(screen.getByText('+13.62%').parentElement).not.toHaveClass('header-stat-swap');

        fireEvent.click(screen.getByRole('button', { name: '1D' }));

        const bestSpan = screen.getByText('-0.54%').parentElement;
        expect(bestSpan).toHaveClass('header-stat-swap');
        const swappedText = Array.from(
            screen.getByTestId('homepage-header-bar').querySelectorAll('.header-stat-swap'),
        )
            .map((el) => el.textContent)
            .join(' ');
        expect(swappedText).toContain("Active portfolios: 4 books' excess vs SPY:");
        expect(swappedText).toContain('Best -0.54%');

        // Re-clicking the active window is a no-op: no remount, no re-fade.
        fireEvent.click(screen.getByRole('button', { name: '1D' }));
        expect(screen.getByText('-0.54%').parentElement).toBe(bestSpan);
    });

    it('left-aligns Inspect books inline with the stats and links to #trust-audits', () => {
        render(<HomepageHeaderBar stats={STATS} />);

        const bar = screen.getByTestId('homepage-header-bar');
        expect(bar).not.toHaveClass('justify-between');
        const link = screen.getByRole('link', { name: /inspect books/i });
        expect(link).toHaveAttribute('href', '#trust-audits');
        expect(link).not.toHaveClass('ml-auto');
    });

    it('groups the basis label with the metrics so mobile rows put the label on its own line', () => {
        render(<HomepageHeaderBar stats={STATS} />);

        const group = screen.getByTestId('homepage-header-metrics');
        expect(group).toHaveClass('inline-flex');
        expect(group).not.toHaveClass('flex-wrap');
        expect(group).toHaveTextContent('Best +13.62%');
        expect(group).toHaveTextContent('Avg +6.49%');
        expect(group).toHaveTextContent('Med +6.60%');
        expect(group).not.toHaveTextContent('excess vs SPY');
        const stats = screen.getByTestId('homepage-header-stats');
        expect(stats).toHaveClass('flex-wrap');
        expect(stats).toContainElement(group);
        const cohortLabel = Array.from(stats.children).find((child) =>
            child.textContent?.includes("6 books' excess vs SPY:"),
        );
        expect(cohortLabel).toBeDefined();
        expect(group.contains(cohortLabel as Node)).toBe(false);
        const toggle = screen.getByRole('group', { name: 'Time window' });
        expect(stats.contains(toggle)).toBe(false);
    });
});
