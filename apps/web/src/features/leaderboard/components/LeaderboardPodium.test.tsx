import type { LLMLeaderboardRow } from '@llm-market-bench/database';
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { LeaderboardPodium } from './LeaderboardPodium';

const mockModels: LLMLeaderboardRow[] = [
    {
        model_name: 'first-place',
        display_name: 'First Place',
        entity_type: 'llm',
        portfolio_id: null,
        recipe_id: null,
        is_live: true,
        total_equity: 11000,
        return_pct: 10.0,
        realized_pnl: 1000,
        win_rate: 65.0,
        total_trades: 20,
        average_confidence: 80,
        conviction_score: 60,
        api_success_rate: 100,
        trading_activity_rate: 90,
        trading_performance_score: 85,
        reasoning_quality_score: 60,
        consistency_score: 70,
        up_days: 7,
        active_days: 10,
        composite_score: 90.0,
        rank: 1,
    },
    {
        model_name: 'second-place',
        display_name: 'Second Place',
        entity_type: 'llm',
        portfolio_id: null,
        recipe_id: null,
        is_live: true,
        total_equity: 10800,
        return_pct: 8.0,
        realized_pnl: 800,
        win_rate: 60.0,
        total_trades: 18,
        average_confidence: 78,
        conviction_score: 55,
        api_success_rate: 100,
        trading_activity_rate: 85,
        trading_performance_score: 80,
        reasoning_quality_score: 55,
        consistency_score: 62,
        up_days: 6,
        active_days: 10,
        composite_score: 84.0,
        rank: 2,
    },
    {
        model_name: 'third-place',
        display_name: 'Third Place',
        entity_type: 'system',
        portfolio_id: null,
        recipe_id: null,
        is_live: true,
        total_equity: 10500,
        return_pct: 5.0,
        realized_pnl: 500,
        win_rate: 55.0,
        total_trades: 15,
        average_confidence: null,
        conviction_score: null,
        api_success_rate: 100,
        trading_activity_rate: 80,
        trading_performance_score: 75,
        reasoning_quality_score: null,
        consistency_score: 58,
        up_days: 6,
        active_days: 10,
        composite_score: 78.0,
        rank: 3,
    },
];

describe('LeaderboardPodium', () => {
    it('renders podium cards in rank order so mobile stacking reads #1, #2, #3', () => {
        const { container } = render(<LeaderboardPodium models={mockModels} />);

        const places = screen.getAllByText(/^Place #\d$/).map((node) => node.textContent?.trim());

        expect(places).toEqual(['Place #1', 'Place #2', 'Place #3']);

        // DOM order is what the single-column mobile grid stacks, so names must match too.
        const text = container.textContent ?? '';
        expect(text.indexOf('First Place')).toBeLessThan(text.indexOf('Second Place'));
        expect(text.indexOf('Second Place')).toBeLessThan(text.indexOf('Third Place'));
    });

    it('labels the podium as Top Score so a pinned podium never reads as the active sort', () => {
        render(<LeaderboardPodium models={mockModels} />);

        expect(screen.getByRole('heading', { name: /Top Score/i })).toBeInTheDocument();
    });

    it('renders nothing when there are no models', () => {
        const { container } = render(<LeaderboardPodium models={[]} />);
        expect(container.firstChild).toBeNull();
    });
});
