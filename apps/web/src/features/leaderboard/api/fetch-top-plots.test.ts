import { beforeEach, describe, expect, it, vi } from 'vitest';
import { LEADERBOARD_PAGE_SIZE } from '../lib/constants';
import { fetchLeaderboardTopPlots } from './fetch-top-plots';

const fetchLeaderboardPage = vi.fn();

vi.mock('./fetch-leaderboard', () => ({
    fetchLeaderboardPage: (...args: unknown[]) => fetchLeaderboardPage(...args),
}));

beforeEach(() => {
    fetchLeaderboardPage.mockReset();
    fetchLeaderboardPage.mockResolvedValue({ rows: [{ model_name: 'sys-one' }] });
});

describe('fetchLeaderboardTopPlots', () => {
    it('ranks by trustworthiness over a full page, whatever the reader sorts by', async () => {
        await fetchLeaderboardTopPlots({ timeWindowDays: 30, category: 'all' });

        expect(fetchLeaderboardPage).toHaveBeenCalledWith({
            timeWindowDays: 30,
            category: 'all',
            sortBy: 'trust',
            sortDir: 'desc',
            page: 1,
            pageSize: LEADERBOARD_PAGE_SIZE,
        });
    });

    it('asks for a page this wide because unplottable rows are dropped later', () => {
        expect(LEADERBOARD_PAGE_SIZE).toBeGreaterThan(3);
    });

    it('passes the window through, including the all-time null', async () => {
        await fetchLeaderboardTopPlots({ timeWindowDays: null, category: 'llm' });

        expect(fetchLeaderboardPage).toHaveBeenCalledWith(
            expect.objectContaining({ timeWindowDays: null, category: 'llm' }),
        );
    });

    it('returns the rows of the page it read', async () => {
        const rows = await fetchLeaderboardTopPlots({ timeWindowDays: 7, category: 'system' });

        expect(rows).toEqual([{ model_name: 'sys-one' }]);
    });
});
