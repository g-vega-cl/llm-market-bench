import { fireEvent, render, screen } from '@testing-library/react';
import type * as React from 'react';
import { describe, expect, it, vi } from 'vitest';
import {
    COMPACT_DOT_RADIUS,
    COMPACT_DOT_SPACING,
    CohortDistributionPlot,
    type CohortDotItem,
    computeCohortDomain,
    DOT_RADIUS,
    layoutCohortDots,
    MIN_DOT_SPACING,
    summarizeCohortDistribution,
} from './CohortDistributionPlot';

vi.mock('@tanstack/react-router', () => ({
    Link: ({
        children,
        to,
        params,
        className,
    }: {
        children: React.ReactNode;
        to: string;
        params?: { portfolioId?: string };
        className?: string;
    }) => (
        <a
            href={params?.portfolioId ? to.replace('$portfolioId', params.portfolioId) : to}
            className={className}
        >
            {children}
        </a>
    ),
}));

const makeItem = (over: Partial<CohortDotItem>): CohortDotItem => ({
    portfolioId: 'p1',
    name: 'Alpha Bot',
    categoryLabel: 'LLM',
    excessReturnPct: 6.4,
    liveDays: 72,
    verdict: 'PROMOTED',
    isEligible: true,
    ...over,
});

describe('CohortDistributionPlot math helpers', () => {
    it('always includes 0.0% in the linear domain even when all books beat or trail SPY', () => {
        const allPositive = computeCohortDomain([4.2, 12.8, 18.4]);
        expect(allPositive.min).toBeLessThan(0);
        expect(allPositive.max).toBeGreaterThanOrEqual(18.4);

        const allNegative = computeCohortDomain([-12.5, -3.1]);
        expect(allNegative.min).toBeLessThanOrEqual(-12.5);
        expect(allNegative.max).toBeGreaterThan(0);
    });

    it('packs identical and clustered returns symmetrically without overlapping dots', () => {
        const clustered: CohortDotItem[] = [
            makeItem({ portfolioId: 'p1', excessReturnPct: 2.0 }),
            makeItem({ portfolioId: 'p2', excessReturnPct: 2.0 }),
            makeItem({ portfolioId: 'p3', excessReturnPct: 2.05 }),
            makeItem({ portfolioId: 'p4', excessReturnPct: 2.1 }),
            makeItem({ portfolioId: 'p5', excessReturnPct: -4.0 }),
        ];

        const { dots, domain, dotRadius } = layoutCohortDots(clustered, 640);
        expect(domain.min).toBeLessThanOrEqual(-4);
        expect(domain.max).toBeGreaterThanOrEqual(2.1);
        expect(dotRadius).toBe(DOT_RADIUS);
        expect(dots).toHaveLength(5);

        for (let i = 0; i < dots.length; i++) {
            for (let j = i + 1; j < dots.length; j++) {
                const dist = Math.hypot(dots[i].cx - dots[j].cx, dots[i].cy - dots[j].cy);
                expect(dist).toBeGreaterThanOrEqual(MIN_DOT_SPACING - 0.25);
            }
        }

        const compact = layoutCohortDots(clustered, 300);
        expect(compact.dotRadius).toBe(COMPACT_DOT_RADIUS);
        for (let i = 0; i < compact.dots.length; i++) {
            for (let j = i + 1; j < compact.dots.length; j++) {
                const dist = Math.hypot(
                    compact.dots[i].cx - compact.dots[j].cx,
                    compact.dots[i].cy - compact.dots[j].cy,
                );
                expect(dist).toBeGreaterThanOrEqual(COMPACT_DOT_SPACING - 0.25);
            }
        }
    });

    it('computes beating count, exact median, and leader id', () => {
        const summary = summarizeCohortDistribution([
            makeItem({ portfolioId: 'p1', excessReturnPct: -3.2 }),
            makeItem({ portfolioId: 'p2', excessReturnPct: 1.5 }),
            makeItem({ portfolioId: 'p3', excessReturnPct: 5.5 }),
            makeItem({ portfolioId: 'p4', excessReturnPct: 11.2 }),
        ]);

        expect(summary.total).toBe(4);
        expect(summary.beatingCount).toBe(3);
        expect(summary.medianExcessPct).toBeCloseTo(3.5, 4);
        expect(summary.leaderId).toBe('p4');
    });
});

describe('CohortDistributionPlot component', () => {
    it('renders SPY 0.0% reference, encoded dots, summary stat, and in-flow readout without floating tooltips', () => {
        const onSelect = vi.fn();
        const items: CohortDotItem[] = [
            makeItem({
                portfolioId: 'p-win',
                name: 'Gemini Pro',
                categoryLabel: 'LLM',
                excessReturnPct: 12.4,
                liveDays: 84,
                verdict: 'PROMOTED',
                isEligible: true,
            }),
            makeItem({
                portfolioId: 'p-collect',
                name: 'Sys Carry',
                categoryLabel: 'System',
                excessReturnPct: 2.1,
                liveDays: 25,
                verdict: 'COLLECTING DATA',
                isEligible: false,
            }),
            makeItem({
                portfolioId: 'p-loss',
                name: 'Llama Scout',
                categoryLabel: 'LLM',
                excessReturnPct: -5.3,
                liveDays: 70,
                verdict: 'NO EDGE',
                isEligible: true,
            }),
        ];

        const { container } = render(
            <CohortDistributionPlot
                items={items}
                selectedPortfolioId="p-win"
                onSelectPortfolio={onSelect}
            />,
        );

        expect(screen.getByTestId('cohort-distribution-svg')).toBeInTheDocument();
        expect(screen.getByTestId('cohort-spy-line')).toBeInTheDocument();
        expect(screen.getByText('SPY 0.0%')).toBeInTheDocument();
        expect(screen.getByText('2 of 3 beating SPY')).toBeInTheDocument();
        expect(screen.getByText(/Median \+2\.10%/)).toBeInTheDocument();

        // Zero floating SVG <title> or HTML title tooltips (design-spec §8).
        expect(container.querySelectorAll('title')).toHaveLength(0);
        expect(container.querySelectorAll('[title]')).toHaveLength(0);

        // Solid fill for eligible, hollow white fill for collecting/non-eligible.
        const winCircle = screen
            .getByTestId('cohort-dot-p-win')
            .querySelector('circle[data-dot-marker="true"]');
        const collectCircle = screen
            .getByTestId('cohort-dot-p-collect')
            .querySelector('circle[data-dot-marker="true"]');
        const lossCircle = screen
            .getByTestId('cohort-dot-p-loss')
            .querySelector('circle[data-dot-marker="true"]');

        expect(winCircle).toHaveAttribute('fill', '#166534');
        expect(collectCircle).toHaveAttribute('fill', '#ffffff');
        expect(collectCircle).toHaveAttribute('stroke', '#166534');
        expect(lossCircle).toHaveAttribute('fill', '#b8371f');

        // In-flow readout bar displays selected portfolio with a left-aligned dossier link.
        const readout = screen.getByTestId('cohort-dot-readout');
        expect(readout).toHaveTextContent('Gemini Pro');
        expect(readout).toHaveTextContent('+12.40% vs SPY');
        expect(readout).toHaveTextContent('84 sessions');
        expect(readout).not.toHaveClass('justify-between');
        const dossierLink = readout.querySelector('a');
        expect(dossierLink).toHaveAttribute('href', '/portfolios/p-win');
        expect(dossierLink).not.toHaveClass('ml-auto');
        expect(dossierLink?.className).toContain('pointer-coarse:before:-inset-y-3.5');
        expect(screen.getByTestId('cohort-distribution-card').className).not.toMatch(/\brounded\b/);
        expect(screen.getByTestId('cohort-dot-p-loss')).toHaveAttribute(
            'aria-label',
            'Llama Scout, -5.30% vs SPY, UNPROVEN',
        );

        // Clicking or pressing Enter on another dot triggers selection.
        fireEvent.click(screen.getByTestId('cohort-dot-p-loss'));
        expect(onSelect).toHaveBeenCalledWith('p-loss');

        fireEvent.keyDown(screen.getByTestId('cohort-dot-p-collect'), { key: 'Enter' });
        expect(onSelect).toHaveBeenCalledWith('p-collect');

        // Selection ring renders on top while dots stay in stable left-to-right DOM order.
        expect(screen.getByTestId('cohort-selection-ring')).toBeInTheDocument();
        const dotIds = Array.from(container.querySelectorAll('[data-portfolio-id]')).map((el) =>
            el.getAttribute('data-portfolio-id'),
        );
        expect(dotIds).toEqual(['p-loss', 'p-collect', 'p-win']);
    });

    it('renders nothing when items is empty or non-finite', () => {
        const { container, rerender } = render(
            <CohortDistributionPlot
                items={[]}
                selectedPortfolioId={null}
                onSelectPortfolio={vi.fn()}
            />,
        );
        expect(container.firstChild).toBeNull();

        rerender(
            <CohortDistributionPlot
                items={[makeItem({ portfolioId: 'p-nan', excessReturnPct: Number.NaN })]}
                selectedPortfolioId={null}
                onSelectPortfolio={vi.fn()}
            />,
        );
        expect(container.firstChild).toBeNull();
    });
});
