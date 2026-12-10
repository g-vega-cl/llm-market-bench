import type { LLMLeaderboardRow } from '@llm-market-bench/database';
import { describe, expect, it } from 'vitest';
import { DEFAULT_PLOTTED_SERIES, pickDefaultPlots } from './constants';

const makeRow = (over: Partial<LLMLeaderboardRow>): LLMLeaderboardRow =>
    ({
        model_name: 'sys-test',
        display_name: null,
        entity_type: 'system',
        portfolio_id: 'p-test',
        recipe_id: null,
        is_live: true,
        total_equity: 10000,
        return_pct: 0,
        realized_pnl: 0,
        win_rate: 50,
        total_trades: 0,
        rank: 1,
        is_active: true,
        ...over,
    }) as LLMLeaderboardRow;

describe('pickDefaultPlots', () => {
    it('skips an unplottable row that sits inside the first three', () => {
        const ids = pickDefaultPlots([
            makeRow({ portfolio_id: 'p-1' }),
            makeRow({ portfolio_id: null, entity_type: 'user_bot', recipe_id: 'r-1' }),
            makeRow({ portfolio_id: 'p-2' }),
            makeRow({ portfolio_id: 'p-3' }),
        ]);

        expect(ids).toEqual(['p-1', 'p-2', 'p-3']);
        expect(ids).toHaveLength(DEFAULT_PLOTTED_SERIES);
    });

    it('skips idle rows, which carry no rank inside the window', () => {
        const ids = pickDefaultPlots([
            makeRow({ portfolio_id: 'p-1', is_active: false }),
            makeRow({ portfolio_id: 'p-2' }),
            makeRow({ portfolio_id: 'p-3' }),
            makeRow({ portfolio_id: 'p-4' }),
        ]);

        expect(ids).toEqual(['p-2', 'p-3', 'p-4']);
    });

    it('dedupes and honours an explicit limit', () => {
        const ids = pickDefaultPlots(
            [
                makeRow({ portfolio_id: 'p-1' }),
                makeRow({ portfolio_id: 'p-1' }),
                makeRow({ portfolio_id: 'p-2' }),
            ],
            2,
        );

        expect(ids).toEqual(['p-1', 'p-2']);
    });

    it('returns what it has when fewer rows are plottable than the default', () => {
        expect(pickDefaultPlots([makeRow({ portfolio_id: null })])).toEqual([]);
        expect(pickDefaultPlots([])).toEqual([]);
    });
});
