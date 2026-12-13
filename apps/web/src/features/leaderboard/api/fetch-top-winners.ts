import { pickTopWinners, TOP_WINNER_FETCH_SIZE } from '../lib/top-winners';
import { fetchLeaderboardPage, type LeaderboardCategory } from './fetch-leaderboard';

export interface TopWinnersParams {
    timeWindowDays: number | null;
    category: LeaderboardCategory;
}

/**
 * The homepage's winner trio: a window+category read ordered by return, then
 * narrowed to books that traded and hold a portfolio.
 *
 * Ranked by return on purpose — the standings default to trustworthiness, and
 * "the three best returns" is what the cards claim. The whole cohort is read at
 * the RPC's clamp so the helper's filter can never be starved by a page cut.
 */
export async function fetchLeaderboardTopWinners({ timeWindowDays, category }: TopWinnersParams) {
    const page = await fetchLeaderboardPage({
        timeWindowDays,
        category,
        sortBy: 'return_pct',
        sortDir: 'desc',
        page: 1,
        pageSize: TOP_WINNER_FETCH_SIZE,
    });
    return pickTopWinners(page.rows);
}
