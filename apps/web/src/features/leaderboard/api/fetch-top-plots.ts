import { LEADERBOARD_PAGE_SIZE } from '../lib/constants';
import { fetchLeaderboardPage, type LeaderboardCategory } from './fetch-leaderboard';

export interface TopPlotsParams {
    timeWindowDays: number | null;
    category: LeaderboardCategory;
}

/**
 * The rows the chart opens with: the window+category leaders by return.
 *
 * A full page is read on purpose — the caller drops rows that carry no
 * portfolio, and a three-row read can leave fewer than three curves when a
 * cohort's leaders include user bots. Ranking is by return here and not by the
 * reader's sort, so sorting the standings never moves the chart.
 */
export async function fetchLeaderboardTopPlots({ timeWindowDays, category }: TopPlotsParams) {
    const page = await fetchLeaderboardPage({
        timeWindowDays,
        category,
        sortBy: 'return_pct',
        sortDir: 'desc',
        page: 1,
        pageSize: LEADERBOARD_PAGE_SIZE,
    });
    return page.rows;
}
