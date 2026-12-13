import type { LLMLeaderboardRow } from '@llm-market-bench/database';
import { describe, expect, it } from 'vitest';
import { pickTopWinners, TOP_WINNER_COUNT, TOP_WINNER_FETCH_SIZE } from './top-winners';

function row(overrides: Partial<LLMLeaderboardRow>): LLMLeaderboardRow {
    return {
        model_name: 'model',
        portfolio_id: 'p-1',
        total_equity: 10_000,
        return_pct: 0,
        realized_pnl: 0,
        win_rate: 50,
        total_trades: 10,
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
        ...overrides,
    };
}

describe('pickTopWinners', () => {
    it('orders by return, highest first', () => {
        const winners = pickTopWinners([
            row({ portfolio_id: 'a', return_pct: 1.2 }),
            row({ portfolio_id: 'b', return_pct: 7.24 }),
            row({ portfolio_id: 'c', return_pct: 3.55 }),
        ]);

        expect(winners.map((w) => w.portfolio_id)).toEqual(['b', 'c', 'a']);
    });

    it('drops a positive-return row that closed no trades', () => {
        // The live hazard: a book holding an open position marks up, stays
        // "active" because its equity moved, and carries a real return with
        // zero closed trades. It must never be sold as a winner.
        const winners = pickTopWinners([
            row({ portfolio_id: 'no-fills', return_pct: 1.47, total_trades: 0 }),
            row({ portfolio_id: 'traded', return_pct: 1.44, total_trades: 30 }),
        ]);

        expect(winners.map((w) => w.portfolio_id)).toEqual(['traded']);
    });

    it('drops a row with no portfolio, which cannot be linked or plotted', () => {
        const winners = pickTopWinners([
            row({ portfolio_id: null, return_pct: 9.9 }),
            row({ portfolio_id: 'linked', return_pct: 2 }),
        ]);

        expect(winners.map((w) => w.portfolio_id)).toEqual(['linked']);
    });

    it('filters before it slices', () => {
        // Slicing first is the bug this guards: three ineligible leaders would
        // empty the block while eligible rows sit below the cut.
        const winners = pickTopWinners([
            row({ portfolio_id: 'idle-1', return_pct: 9, total_trades: 0 }),
            row({ portfolio_id: 'idle-2', return_pct: 8, total_trades: 0 }),
            row({ portfolio_id: 'idle-3', return_pct: 7, total_trades: 0 }),
            row({ portfolio_id: 'real-1', return_pct: 6, total_trades: 4 }),
            row({ portfolio_id: 'real-2', return_pct: 5, total_trades: 9 }),
        ]);

        expect(winners.map((w) => w.portfolio_id)).toEqual(['real-1', 'real-2']);
    });

    it('keeps the server order for ties and caps the set at three', () => {
        const winners = pickTopWinners([
            row({ portfolio_id: 'first', return_pct: 4 }),
            row({ portfolio_id: 'second', return_pct: 4 }),
            row({ portfolio_id: 'third', return_pct: 4 }),
            row({ portfolio_id: 'fourth', return_pct: 4 }),
        ]);

        expect(winners.map((w) => w.portfolio_id)).toEqual(['first', 'second', 'third']);
        expect(winners).toHaveLength(TOP_WINNER_COUNT);
    });

    it('does not mutate its input', () => {
        const rows = [
            row({ portfolio_id: 'a', return_pct: 1 }),
            row({ portfolio_id: 'b', return_pct: 5 }),
        ];
        const before = rows.map((r) => r.portfolio_id);

        pickTopWinners(rows);

        expect(rows.map((r) => r.portfolio_id)).toEqual(before);
    });

    it('reads the whole cohort, not a page cut', () => {
        // The read asks for the RPC's clamp; a shorter page would let the
        // eligibility filter be starved by truncation.
        expect(TOP_WINNER_FETCH_SIZE).toBe(50);
    });
});
