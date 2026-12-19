import { describe, expect, it, vi } from 'vitest';
import {
    ALLOWED_READ_TABLES,
    EXPOSED_CHAT_READ_TOOLS,
    executeChatTool,
    executeDatabaseQueryTool,
    executeMarketSentimentTool,
    executeRecentMarketNewsTool,
    GET_RECENT_MARKET_NEWS_TOOL,
} from './chat-tools';

const NEWS_ROW = {
    headline: 'Fed officials signal a pause in cuts',
    summary: 'Core PCE cooled faster than expected.',
    source: 'Benzinga',
    event_timestamp: '2026-12-17T12:55:00Z',
    tickers: ['SPY'],
    jev_choice: 'MARKET_MOVING',
};

function createNewsClient(overrides: { newsError?: string; synthesis?: string | null } = {}) {
    const calls: string[] = [];
    let gteArgs: unknown[] = [];
    let newsLimit = 0;
    let feelingSelect = '';

    const from = vi.fn((table: string) => {
        if (table === 'intraday_market_news') {
            const chain = {
                select: (cols: string) => {
                    calls.push(`select:${cols}`);
                    return chain;
                },
                eq: (col: string, val: unknown) => {
                    calls.push(`eq:${col}=${String(val)}`);
                    return chain;
                },
                gte: (col: string, val: unknown) => {
                    gteArgs = [col, val];
                    return chain;
                },
                order: (col: string, opts?: { ascending?: boolean }) => {
                    calls.push(`order:${col}:${String(opts?.ascending)}`);
                    return chain;
                },
                limit: async (n: number) => {
                    newsLimit = n;
                    return overrides.newsError
                        ? { data: null, error: overrides.newsError }
                        : { data: [NEWS_ROW], error: null };
                },
            };
            return chain;
        }
        return {
            select: (cols: string) => {
                if (table === 'market_feeling') feelingSelect = cols;
                return {
                    order: () => ({
                        limit: async () => ({
                            data: [
                                {
                                    news_summary: overrides.synthesis ?? 'Rolling synthesis text',
                                    created_at: '2026-12-17T13:00:00Z',
                                },
                            ],
                            error: null,
                        }),
                    }),
                };
            },
        };
    });

    return {
        client: { from },
        calls,
        get gteArgs() {
            return gteArgs;
        },
        get newsLimit() {
            return newsLimit;
        },
        get feelingSelect() {
            return feelingSelect;
        },
    };
}

describe('chat recent market news tools', () => {
    it('exposes get_recent_market_news alongside the five existing tools', () => {
        const names = EXPOSED_CHAT_READ_TOOLS.map((tool) => tool.function.name);
        expect(names).toContain('get_recent_market_news');
        expect(names).toHaveLength(6);
        expect(GET_RECENT_MARKET_NEWS_TOOL.function.description).toMatch(/pre-market/i);
        const properties = GET_RECENT_MARKET_NEWS_TOOL.function.parameters.properties as Record<
            string,
            unknown
        >;
        expect(properties).toHaveProperty('limit');
        expect(properties).toHaveProperty('hours');
    });

    it('allows intraday_market_news and market_feeling.news_summary in query_database_table', async () => {
        expect(ALLOWED_READ_TABLES.intraday_market_news).toContain('headline');
        expect(ALLOWED_READ_TABLES.intraday_market_news).toContain('event_timestamp');
        expect(ALLOWED_READ_TABLES.intraday_market_news).not.toContain('embedding');
        expect(ALLOWED_READ_TABLES.market_feeling).toContain('news_summary');
        expect(ALLOWED_READ_TABLES.trades).toContain('reasoning_source');
        expect(ALLOWED_READ_TABLES.trades).toContain('decision_id');
        expect(ALLOWED_READ_TABLES.daily_stock_picks).toContain('reasoning');
        expect(ALLOWED_READ_TABLES.sector_predictions).toContain('reasoning');
        expect(ALLOWED_READ_TABLES.daily_predictions).toContain('rationale');

        const calls: string[] = [];
        const client = {
            from: vi.fn(() => {
                const chain = {
                    select: () => chain,
                    eq: (col: string, val: unknown) => {
                        calls.push(`eq:${col}=${String(val)}`);
                        return chain;
                    },
                    order: (col: string, opts?: { ascending?: boolean }) => {
                        calls.push(`order:${col}:${String(opts?.ascending)}`);
                        return chain;
                    },
                    limit: async () => ({ data: [NEWS_ROW], error: null }),
                };
                return chain;
            }),
        };

        const res = await executeDatabaseQueryTool(
            {
                table_name: 'intraday_market_news',
                filter_column: 'jev_choice',
                filter_value: 'MARKET_MOVING',
                limit: 5,
            },
            client,
        );
        expect(calls).toContain('order:event_timestamp:false');
        expect(JSON.parse(res.result).count).toBe(1);

        const blocked = await executeDatabaseQueryTool(
            { table_name: 'intraday_market_news', filter_column: 'embedding', filter_value: 'x' },
            client,
        );
        expect(JSON.parse(blocked.result).error).toMatch(/not allowed/i);
    });

    it('executeRecentMarketNewsTool returns windowed MARKET_MOVING rows plus the rolling synthesis', async () => {
        const mock = createNewsClient({ synthesis: 'Rolling synthesis text' });
        const before = Date.now();
        const res = await executeRecentMarketNewsTool({ limit: 99, hours: 12 }, mock.client);
        const after = Date.now();

        expect(mock.calls).toContain('eq:jev_choice=MARKET_MOVING');
        expect(mock.calls).toContain('order:event_timestamp:false');
        expect(mock.newsLimit).toBe(20);
        expect(mock.gteArgs[0]).toBe('event_timestamp');
        const cutoff = Date.parse(String(mock.gteArgs[1]));
        expect(cutoff).toBeGreaterThanOrEqual(before - 12 * 3600_000 - 5000);
        expect(cutoff).toBeLessThanOrEqual(after - 12 * 3600_000 + 5000);

        const parsed = JSON.parse(res.result);
        expect(parsed.recent_market_news).toHaveLength(1);
        expect(parsed.recent_market_news[0].headline).toBe(NEWS_ROW.headline);
        expect(parsed.news_summary).toBe('Rolling synthesis text');
        expect(parsed.window_hours).toBe(12);
        expect(res.trace.tool_name).toBe('get_recent_market_news');
        expect(res.trace.summary).toContain('1');
    });

    it('executeRecentMarketNewsTool propagates DB errors', async () => {
        const mock = createNewsClient({ newsError: 'DB failure' });
        const res = await executeRecentMarketNewsTool({}, mock.client);
        expect(JSON.parse(res.result).error).toContain('DB failure');
        expect(res.trace.tool_name).toBe('get_recent_market_news');
    });

    it('executeMarketSentimentTool returns news_summary and market_direction', async () => {
        const mock = createNewsClient();
        await executeMarketSentimentTool({}, mock.client);
        expect(mock.feelingSelect).toContain('news_summary');
        expect(mock.feelingSelect).toContain('market_direction');
    });

    it('routes get_recent_market_news through executeChatTool', async () => {
        const mock = createNewsClient();
        const res = await executeChatTool('get_recent_market_news', { limit: 3 }, mock.client);
        expect(mock.newsLimit).toBe(3);
        expect(res.trace.tool_name).toBe('get_recent_market_news');
        expect(JSON.parse(res.result).recent_market_news).toHaveLength(1);
    });
});
