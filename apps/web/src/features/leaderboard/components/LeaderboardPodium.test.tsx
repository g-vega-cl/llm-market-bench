import type { LLMLeaderboardRow } from '@llm-market-bench/database';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { LeaderboardPodium } from './LeaderboardPodium';

vi.mock('@tanstack/react-router', () => ({
    Link: ({
        to,
        params,
        children,
        ...rest
    }: {
        to: string;
        params?: { portfolioId: string };
        children: React.ReactNode;
        className?: string;
    }) => (
        <a href={`${to.replace('$portfolioId', params?.portfolioId ?? '')}`} {...rest}>
            {children}
        </a>
    ),
}));

function row(overrides: Partial<LLMLeaderboardRow>): LLMLeaderboardRow {
    return {
        model_name: 'deepseek-v4.1-flash',
        portfolio_id: 'portfolio-1',
        entity_type: 'llm',
        total_equity: 10_000,
        return_pct: 7.24,
        realized_pnl: 724,
        win_rate: 55.56,
        total_trades: 18,
        average_confidence: null,
        conviction_score: null,
        api_success_rate: 100,
        trading_activity_rate: 50,
        trading_performance_score: 50,
        reasoning_quality_score: null,
        consistency_score: 50,
        up_days: 5,
        active_days: 10,
        composite_score: 50,
        rank: 3,
        is_active: true,
        ...overrides,
    };
}

const baseProps = {
    benchmarkTicker: 'SPY',
    benchmarkReturnPct: 3.84,
    periodLabel: '30D',
};

describe('LeaderboardPodium', () => {
    it('renders the row figures, not an audit record', () => {
        render(<LeaderboardPodium {...baseProps} rows={[row({})]} />);

        expect(screen.getByText('+7.24%')).toBeInTheDocument();
        expect(screen.getByText(/55\.6% win · 18 trades/)).toBeInTheDocument();
        // Excess is computed against the benchmark the chart draws: 7.24 − 3.84.
        expect(screen.getByText('+3.4%')).toBeInTheDocument();
        expect(screen.getByText(/vs SPY/)).toBeInTheDocument();
    });

    it('labels position as RANK n so it cannot collide with the standings badge', () => {
        render(<LeaderboardPodium {...baseProps} rows={[row({}), row({ portfolio_id: 'p-2' })]} />);

        expect(screen.getByText('RANK 1')).toBeInTheDocument();
        expect(screen.getByText('RANK 2')).toBeInTheDocument();
        // The standings card owns `#1`; a second one breaks its single-match assertion.
        expect(screen.queryByText('#1')).toBeNull();
    });

    it('never prints the standings column label or an invented receipt', () => {
        const { container } = render(<LeaderboardPodium {...baseProps} rows={[row({})]} />);

        expect(screen.queryByText('Win Rate')).toBeNull();
        expect(container.textContent).not.toMatch(/alpaca/i);
        expect(container.textContent).not.toMatch(/#\d/);
    });

    it('links each card to that portfolio ledger', () => {
        render(<LeaderboardPodium {...baseProps} rows={[row({ portfolio_id: 'abc-123' })]} />);

        expect(screen.getByRole('link')).toHaveAttribute('href', '/portfolios/abc-123');
    });

    it('skips a row with no portfolio instead of linking to undefined', () => {
        render(
            <LeaderboardPodium
                {...baseProps}
                rows={[row({ portfolio_id: null, return_pct: 9.9 }), row({ portfolio_id: 'ok' })]}
            />,
        );

        expect(screen.getAllByRole('link')).toHaveLength(1);
        expect(screen.getByRole('link')).toHaveAttribute('href', '/portfolios/ok');
    });

    it('reserves three skeletons rather than collapsing while empty', () => {
        const { container } = render(<LeaderboardPodium {...baseProps} rows={[]} />);

        const grid = container.firstElementChild as HTMLElement;
        expect(grid.getAttribute('aria-hidden')).toBe('true');
        expect(grid.children).toHaveLength(3);
    });

    it('states the failure in one line instead of leaving a gap', () => {
        render(<LeaderboardPodium {...baseProps} rows={[]} hasError />);

        expect(screen.getByText(/Winners unavailable for 30D/)).toBeInTheDocument();
    });

    it('marks the block as updating while a new window is in flight', () => {
        const { container } = render(
            <LeaderboardPodium {...baseProps} rows={[row({})]} isUpdating />,
        );

        const list = container.querySelector('ul');
        expect(list?.getAttribute('aria-busy')).toBe('true');
        expect(list?.className).toContain('opacity-60');
    });
});
