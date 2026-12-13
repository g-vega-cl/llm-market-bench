import type { LLMLeaderboardRow } from '@llm-market-bench/database';

/** How many winner cards the homepage shows. */
export const TOP_WINNER_COUNT = 3;

/**
 * The RPC clamps a page at 50 rows. Reading the clamp matters: the eligibility
 * filter runs after the read, and a shorter page would let truncation masquerade
 * as "this cohort has fewer than three eligible books".
 */
export const TOP_WINNER_FETCH_SIZE = 50;

/**
 * The winning rows: highest return first, among books that actually traded.
 *
 * `total_trades > 0` is load-bearing, not decoration. A row with no closed
 * trades still carries a real return (today +1.47 % sits above a traded +1.44 %
 * and its `is_active` flag is true because the equity moved), so an activity
 * test would put a book with no fills on a card labelled "winner". A row with no
 * portfolio cannot be linked or plotted, so it is skipped the same way
 * `pickDefaultPlots` skips it.
 */
export function pickTopWinners(
    rows: LLMLeaderboardRow[],
    count: number = TOP_WINNER_COUNT,
): LLMLeaderboardRow[] {
    return [...rows]
        .filter(
            (row) =>
                Boolean(row.portfolio_id) &&
                (row.total_trades ?? 0) > 0 &&
                typeof row.return_pct === 'number' &&
                Number.isFinite(row.return_pct),
        )
        .sort((a, b) => (b.return_pct ?? 0) - (a.return_pct ?? 0))
        .slice(0, count);
}
