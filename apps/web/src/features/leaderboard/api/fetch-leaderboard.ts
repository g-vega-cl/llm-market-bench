import type {
    LeaderboardEntityType,
    LeaderboardPagePayload,
    LLMLeaderboardRow,
} from '@llm-market-bench/database';
import { getDbServerClient } from '~/lib/db';

export type LeaderboardCategory = 'all' | LeaderboardEntityType;
export type LeaderboardSortField =
    | 'composite_score'
    | 'return_pct'
    | 'win_rate'
    | 'consistency_score';
export type LeaderboardSortDir = 'asc' | 'desc';

export interface FetchLeaderboardPageParams {
    timeWindowDays: number | null;
    category?: LeaderboardCategory;
    sortBy?: LeaderboardSortField;
    sortDir?: LeaderboardSortDir;
    page?: number;
    pageSize?: number;
}

interface RawLeaderboardPageRow extends LLMLeaderboardRow {
    rank: number;
    score_rank: number;
    total_count: number;
    all_count: number;
    llm_count: number;
    system_count: number;
    user_bot_count: number;
    is_podium: boolean;
    is_page_row: boolean;
}

/**
 * PostgREST only routes a `STABLE` RPC over GET when the caller opts in, and a
 * GET call carries its arguments in the query string where a JS `null` becomes
 * the four-character string `null`. An INT parameter then fails to cast
 * (`22P02 invalid input syntax for type integer: "null"`), which broke the
 * All-Time leaderboard, the only window that sends `null`. POST keeps the JSON
 * body, where `null` is a real SQL NULL and means "no window". Keep GET for the
 * numeric windows so those stay HTTP-cacheable.
 */
function rpcOptions(timeWindowDays: number | null): { get: boolean } {
    return { get: typeof timeWindowDays === 'number' };
}

function toLeaderboardRow(raw: RawLeaderboardPageRow): LLMLeaderboardRow {
    const {
        total_count: _totalCount,
        all_count: _allCount,
        llm_count: _llmCount,
        system_count: _systemCount,
        user_bot_count: _userBotCount,
        score_rank: _scoreRank,
        is_podium: _isPodium,
        is_page_row: _isPageRow,
        ...row
    } = raw;
    return row;
}

export async function fetchLeaderboard(
    timeWindowDays: number | null,
): Promise<LLMLeaderboardRow[]> {
    const supabase = getDbServerClient();
    const { data, error } = await supabase.rpc(
        'get_llm_leaderboard_metrics',
        { time_window_days: timeWindowDays },
        rpcOptions(timeWindowDays),
    );

    if (error) {
        console.error('Error in fetchLeaderboard:', error);
        throw error;
    }

    return (data || []) as LLMLeaderboardRow[];
}

export async function fetchLeaderboardPage({
    timeWindowDays,
    category = 'all',
    sortBy = 'composite_score',
    sortDir = 'desc',
    page = 1,
    pageSize = 10,
}: FetchLeaderboardPageParams): Promise<LeaderboardPagePayload> {
    const supabase = getDbServerClient();
    const safePage = Math.max(1, page);
    const offset = (safePage - 1) * pageSize;

    const { data, error } = await supabase.rpc(
        'get_leaderboard_page',
        {
            p_time_window_days: timeWindowDays,
            p_category: category,
            p_sort_by: sortBy,
            p_sort_dir: sortDir,
            p_limit: pageSize,
            p_offset: offset,
        },
        rpcOptions(timeWindowDays),
    );

    if (error) {
        console.error('Error in fetchLeaderboardPage:', error);
        throw error;
    }

    const rawRows = (data || []) as RawLeaderboardPageRow[];
    if (rawRows.length === 0) {
        return {
            rows: [],
            podium: [],
            totalCount: 0,
            counts: { all: 0, llm: 0, system: 0, user_bot: 0 },
        };
    }

    const head = rawRows[0];
    const rows = rawRows.filter((r) => r.is_page_row).map(toLeaderboardRow);
    const podium = rawRows
        .filter((r) => r.is_podium)
        .sort((a, b) => (a.score_rank ?? a.rank ?? 999) - (b.score_rank ?? b.rank ?? 999))
        .map(toLeaderboardRow);

    return {
        rows,
        podium,
        totalCount: Number(head.total_count ?? rows.length),
        counts: {
            all: Number(head.all_count ?? 0),
            llm: Number(head.llm_count ?? 0),
            system: Number(head.system_count ?? 0),
            user_bot: Number(head.user_bot_count ?? 0),
        },
    };
}
