import type { LLMLeaderboardRow } from '@llm-market-bench/database';

/** Server-side page size for the standings list. */
export const LEADERBOARD_PAGE_SIZE = 10;

/** Hard cap on curves the chart will draw at once. */
export const MAX_PLOTTED_SERIES = 5;

/** How many curves the page draws before the reader touches anything. */
export const DEFAULT_PLOTTED_SERIES = 3;

/**
 * The rows that carry a plottable portfolio, in the order the server ranked
 * them. Rows without a `portfolio_id` (user bots) can never be drawn, so they
 * are skipped rather than counted toward the default set.
 */
export function pickDefaultPlots(
    rows: LLMLeaderboardRow[],
    limit: number = DEFAULT_PLOTTED_SERIES,
): string[] {
    const ids: string[] = [];
    for (const row of rows) {
        if (row.is_active === false) continue;
        if (!row.portfolio_id) continue;
        if (ids.includes(row.portfolio_id)) continue;
        ids.push(row.portfolio_id);
        if (ids.length >= limit) break;
    }
    return ids;
}
