import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import type { LLMLeaderboardRow } from '@llm-market-bench/database';
import { fireEvent, render, screen } from '@testing-library/react';
import type * as React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { formatBenchmarkDelta, LeaderboardCards } from './LeaderboardCards';

vi.mock('@tanstack/react-router', () => ({
    Link: ({
        children,
        to,
        className,
    }: {
        children: React.ReactNode;
        to: string;
        params?: Record<string, string>;
        className?: string;
    }) => (
        <a href={to} className={className}>
            {children}
        </a>
    ),
}));

const makeRow = (over: Partial<LLMLeaderboardRow>): LLMLeaderboardRow =>
    ({
        model_name: 'sys-test',
        display_name: 'Sys Test',
        entity_type: 'system',
        portfolio_id: 'p-test',
        recipe_id: null,
        is_live: true,
        total_equity: 10000,
        return_pct: 0,
        realized_pnl: 0,
        win_rate: 50,
        total_trades: 0,
        average_confidence: null,
        conviction_score: null,
        api_success_rate: 100,
        trading_activity_rate: 0,
        trading_performance_score: 0,
        reasoning_quality_score: null,
        consistency_score: 50,
        up_days: 0,
        active_days: 0,
        composite_score: 0,
        rank: 1,
        is_active: true,
        ...over,
    }) as LLMLeaderboardRow;

function renderCards(overrides: Partial<React.ComponentProps<typeof LeaderboardCards>> = {}) {
    return render(
        <LeaderboardCards
            category="all"
            counts={{ all: 1, llm: 0, system: 1 }}
            rows={[makeRow({ portfolio_id: 'p-1', display_name: 'Jev Latest', return_pct: 5.84 })]}
            plottedIds={[]}
            benchmarkTicker="SPY"
            benchmarkReturnPct={-6.18}
            currentPage={1}
            pageSize={10}
            totalCount={1}
            sortField="return_pct"
            sortOrder="desc"
            onCategoryChange={() => undefined}
            onSortChange={() => undefined}
            onPageChange={() => undefined}
            onTogglePlot={() => undefined}
            {...overrides}
        />,
    );
}

describe('formatBenchmarkDelta', () => {
    it('measures the row against the benchmark and degrades to a dash', () => {
        expect(formatBenchmarkDelta(5.84, -6.18)).toBe('+12.0%');
        expect(formatBenchmarkDelta(3.56, -6.18)).toBe('+9.7%');
        expect(formatBenchmarkDelta(null, -6.18)).toBe('—');
        expect(formatBenchmarkDelta(5.84, null)).toBe('—');
    });
});

describe('LeaderboardCards', () => {
    it('prints return, benchmark delta and realized P&L and no win rate', () => {
        const { container } = renderCards();

        expect(container.textContent).toContain('+5.84%');
        expect(container.textContent).toContain('vs SPY');
        expect(container.textContent).toContain('+12.0%');
        expect(container.textContent).toContain('Realized');
        expect(container.textContent).not.toContain('Win Rate');
    });

    it('refuses a sixth series once five are plotted', () => {
        const onTogglePlot = vi.fn();
        renderCards({
            plottedIds: ['p-1', 'p-2', 'p-3', 'p-4', 'p-5'],
            onTogglePlot,
            rows: [makeRow({ portfolio_id: 'p-6', model_name: 'sys-sixth-book' })],
        });

        const plotButton = screen.getByRole('button', { name: /Plot Sys Sixth Book/ });
        expect((plotButton as HTMLButtonElement).disabled).toBe(true);
        fireEvent.click(plotButton);
        expect(onTogglePlot).not.toHaveBeenCalled();
    });

    it('offers no plot control for a row without a portfolio', () => {
        renderCards({
            rows: [
                makeRow({
                    portfolio_id: null,
                    display_name: 'Cedar Momentum',
                    entity_type: 'system',
                    recipe_id: null,
                }),
            ],
        });

        expect(screen.queryByRole('button', { name: /Plot Cedar Momentum/ })).toBeNull();
        expect(screen.getByText('Not plottable')).toBeTruthy();
    });

    it('marks the active sort field and flips it', () => {
        const onSortChange = vi.fn();
        renderCards({ onSortChange, sortField: 'return_pct', sortOrder: 'desc' });

        const activeButton = screen.getByRole('button', { name: 'Sort by Return' });
        expect(activeButton.getAttribute('aria-pressed')).toBe('true');

        fireEvent.click(screen.getByRole('button', { name: 'Sort by Win' }));
        expect(onSortChange).toHaveBeenCalledWith('win_rate');
    });

    it('labels idle rows and leaves their numbers blank', () => {
        renderCards({
            rows: [
                makeRow({
                    portfolio_id: null,
                    display_name: 'Idle Draft',
                    entity_type: 'system',
                    recipe_id: null,
                    is_active: false,
                    rank: null,
                }),
            ],
        });

        expect(screen.getByText('No trades this window')).toBeTruthy();
        expect(screen.queryByText('#1')).toBeNull();
        expect(document.body.textContent).toContain('—');
    });

    it('tells the reader to remove a curve once the cap is reached', () => {
        renderCards({ plottedIds: ['p-1', 'p-2', 'p-3', 'p-4', 'p-5'] });

        expect(screen.getByText(/remove a curve to plot another/)).toBeTruthy();
    });

    it('carries the ascending arrow on the active sort', () => {
        renderCards({ sortField: 'win_rate', sortOrder: 'asc' });

        expect(screen.getByRole('button', { name: 'Sort by Win' }).textContent).toContain('▲');
        expect(
            screen.getByRole('button', { name: 'Sort by Return' }).getAttribute('aria-pressed'),
        ).toBe('false');
    });

    it('marks a plotted card with the modifier app.css paints', () => {
        const { container } = renderCards({ plottedIds: ['p-1'] });

        const card = container.querySelector('li') as HTMLElement;
        expect(card.className).toContain('voxel-card');
        expect(card.className).toContain('is-plotted');

        // The modifier must exist in the stylesheet: a utility on the same node
        // loses to .voxel-card's own background, which lives in the same layer
        // and is emitted later.
        const css = readFileSync(resolve(process.cwd(), 'src/styles/app.css'), 'utf8');
        expect(css).toMatch(/\.voxel-card\.is-plotted\s*\{[^}]*--color-voxel-elevated/);
    });

    it('renders full-width uniform cards in a single column with Trustworthy sort first', () => {
        const onSortChange = vi.fn();
        const { container } = renderCards({
            sortField: 'trust',
            onSortChange,
            trustAudits: {
                'p-1': {
                    portfolio_id: 'p-1',
                    as_of_date: '2026-12-11',
                    computed_at: '2026-12-11T21:00:00Z',
                    verdict: 'COLLECTING DATA',
                    verdict_reason: 'Need 60 days.',
                    live_days: 30,
                    days_needed: 60,
                    total_trades: 14,
                    last_trade_at: '2026-12-11T15:50:00Z',
                    portfolio_return_pct: 5.84,
                    spy_return_pct: -6.18,
                    excess_return_pct: 12.02,
                    max_drawdown_pct: 2.1,
                    info_ratio: 1.2,
                    capm_alpha_annualized: 9.0,
                    capm_beta: 0.75,
                    p_hac: 0.12,
                    p_boot: 0.14,
                    p_seq: 0.18,
                    q_bh: 0.25,
                    p_holm: 0.25,
                    cohort_size: 1,
                    is_decaying: false,
                    cusum_z: 0.2,
                    rolling_60d_excess_pct: 4.1,
                    up_day_excess_bps: 2.0,
                    down_day_excess_bps: 1.0,
                    alpaca_match_pct: 100.0,
                    alpaca_all_time_match_pct: 100.0,
                    auditor_passed: true,
                    auditor_checked_at: '2026-12-11T21:00:00Z',
                },
            },
        });

        const list = container.querySelector('ol') as HTMLElement;
        expect(list.className).toContain('grid-cols-1');
        expect(list.className).not.toContain('auto-fit');

        const trustBtn = screen.getByRole('button', { name: 'Sort by Trustworthy' });
        expect(trustBtn.getAttribute('aria-pressed')).toBe('true');
        fireEvent.click(trustBtn);
        expect(onSortChange).toHaveBeenCalledWith('trust');

        // With trustAudit present and benchmarkTicker='SPY', vs SPY renders once (inside the trough), not duplicated in footer.
        expect(container.textContent?.match(/vs SPY/g)).toHaveLength(1);
        expect(container.textContent).toContain('Alpaca 100% since Dec 14 · all-time 100%');
    });
});
