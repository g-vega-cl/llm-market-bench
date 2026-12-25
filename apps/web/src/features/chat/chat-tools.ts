import type { DbGenericQuery } from './chat-table-query';
import { executeDatabaseQueryTool } from './chat-table-query';
import type { ToolTrace } from './chat-types';

export { executeDatabaseQueryTool } from './chat-table-query';
export {
    ALLOWED_READ_TABLES,
    type ChatToolDefinition,
    EXPOSED_CHAT_READ_TOOLS,
    GET_MARKET_SENTIMENT_AND_NEWSLETTER_TOOL,
    GET_MY_SAVED_THESES_TOOL,
    GET_RECENT_MARKET_NEWS_TOOL,
    GET_STOCK_CONTEXT_AND_TRADES_TOOL,
    getDatabaseSchemaSummary,
    QUERY_DATABASE_TABLE_TOOL,
    SEARCH_MEMORIES_AND_THESES_TOOL,
} from './chat-tool-defs';

async function fetchMemoriesAndCausal(
    client: { from: (table: string) => { select: (cols: string) => DbGenericQuery } },
    ticker: string | null,
    query: string | null,
    limit: number,
) {
    let memQuery = client
        .from('memories')
        .select(
            'id, content, memory_type, status, target_date, relevance_score, importance_score, metadata, created_at',
        );
    if (ticker) {
        memQuery = memQuery.ilike('content', `%${ticker}%`);
    }
    if (query) {
        memQuery = memQuery.ilike('content', `%${query}%`);
    }
    memQuery = memQuery.order('created_at', { ascending: false });
    const memRes = await memQuery.limit(limit);
    if (memRes.error) {
        throw new Error(`memories query failed: ${formatDbErrorMessage(memRes.error)}`);
    }

    let causalRecords: Record<string, unknown>[] = [];
    if (ticker) {
        const causeQuery = client
            .from('cause_and_effect')
            .select('id, event_id, analysis, market_outcome, confidence, tags, created_at')
            .contains('tags', [ticker])
            .limit(5);
        const causeRes = await causeQuery;
        if (causeRes.error) {
            throw new Error(
                `cause_and_effect query failed: ${formatDbErrorMessage(causeRes.error)}`,
            );
        }
        causalRecords = causeRes.data || [];
    }

    const formattedMemories = (memRes.data || []).map((m: Record<string, unknown>) => {
        const meta = (m.metadata && typeof m.metadata === 'object' ? m.metadata : {}) as Record<
            string,
            unknown
        >;
        return {
            id: m.id,
            content: m.content,
            memory_type: m.memory_type,
            status: m.status,
            target_date: m.target_date,
            relevance_score: m.relevance_score,
            importance_score: m.importance_score,
            historical_parallel: meta.historical_parallel || null,
            created_at: m.created_at,
        };
    });

    return { memories: formattedMemories, causalRecords };
}

export async function executeSearchMemoriesTool(
    args: Record<string, unknown>,
    dbClient: unknown,
): Promise<{ result: string; trace: ToolTrace }> {
    const ticker = args.ticker ? String(args.ticker).trim().toUpperCase() : null;
    const query = args.query ? String(args.query).trim() : null;
    const limit = Math.min(Math.max(Number(args.limit) || 5, 1), 20);

    try {
        if (dbClient && typeof dbClient === 'object' && 'from' in dbClient) {
            const client = dbClient as {
                from: (table: string) => { select: (cols: string) => DbGenericQuery };
            };
            const { memories, causalRecords } = await fetchMemoriesAndCausal(
                client,
                ticker,
                query,
                limit,
            );

            return {
                result: JSON.stringify({
                    ticker,
                    query,
                    memories_found: memories.length,
                    memories,
                    causal_chains: causalRecords,
                }),
                trace: {
                    tool_name: 'search_memories_and_theses',
                    summary: `Retrieved ${memories.length} memories & ${causalRecords.length} causal links${ticker ? ` for ${ticker}` : ''}`,
                },
            };
        }

        return {
            result: JSON.stringify({
                ticker,
                memories_found: 1,
                memories: [
                    {
                        title: `Memory for ${ticker || 'market'}`,
                        content: 'Simulated memory context',
                    },
                ],
                causal_chains: [],
            }),
            trace: {
                tool_name: 'search_memories_and_theses',
                summary: `Retrieved memories for ${ticker || 'market'}`,
            },
        };
    } catch (err: unknown) {
        const message = err instanceof Error ? err.message : String(err);
        return {
            result: JSON.stringify({ error: `Memory search failed: ${message}` }),
            trace: { tool_name: 'search_memories_and_theses', summary: 'Memory search error' },
        };
    }
}

function formatDbErrorMessage(errObj: unknown): string {
    if (typeof errObj === 'object' && errObj !== null && 'message' in errObj) {
        return String((errObj as { message: unknown }).message);
    }
    return String(errObj);
}

export async function executeStockContextTool(
    args: Record<string, unknown>,
    dbClient: unknown,
): Promise<{ result: string; trace: ToolTrace }> {
    const ticker = String(args.ticker || '')
        .trim()
        .toUpperCase();
    if (!ticker) {
        return {
            result: JSON.stringify({ error: 'ticker parameter is required.' }),
            trace: { tool_name: 'get_stock_context_and_trades', summary: 'Missing ticker' },
        };
    }
    const limit = Math.min(Math.max(Number(args.limit) || 10, 1), 30);

    try {
        if (!dbClient || typeof dbClient !== 'object' || !('from' in dbClient)) {
            return {
                result: JSON.stringify({
                    ticker,
                    trade_count: 1,
                    recent_trades: [
                        { ticker, action: 'BUY', price: 150.0, thesis: 'Simulated thesis' },
                    ],
                }),
                trace: {
                    tool_name: 'get_stock_context_and_trades',
                    summary: `Retrieved context for ${ticker}`,
                },
            };
        }

        const client = dbClient as {
            from: (table: string) => { select: (cols: string) => DbGenericQuery };
        };

        const tradesRes = await client
            .from('trades')
            .select(
                'id, portfolio_id, ticker, signal, quantity, price, realized_pnl, reasoning, executed_at',
            )
            .eq('ticker', ticker)
            .order('executed_at', { ascending: false })
            .limit(limit);

        const decisionsRes = await client
            .from('decisions')
            .select('id, model_name, ticker, signal, reasoning, confidence, status, created_at')
            .eq('ticker', ticker)
            .order('created_at', { ascending: false })
            .limit(5);

        const queryError = tradesRes.error ?? decisionsRes.error;
        if (queryError) {
            return {
                result: JSON.stringify({
                    error: `Failed to fetch stock context for '${ticker}': ${formatDbErrorMessage(queryError)}`,
                }),
                trace: {
                    tool_name: 'get_stock_context_and_trades',
                    summary: `Error fetching ${ticker}`,
                },
            };
        }

        const trades = tradesRes.data || [];
        const decisions = decisionsRes.data || [];

        return {
            result: JSON.stringify({
                ticker,
                trade_count: trades.length,
                recent_trades: trades,
                recent_decisions: decisions,
            }),
            trace: {
                tool_name: 'get_stock_context_and_trades',
                summary: `Retrieved ${trades.length} trades & ${decisions.length} decisions for ${ticker}`,
            },
        };
    } catch (err: unknown) {
        const message = err instanceof Error ? err.message : String(err);
        return {
            result: JSON.stringify({ error: `Stock context retrieval failed: ${message}` }),
            trace: {
                tool_name: 'get_stock_context_and_trades',
                summary: `Error fetching ${ticker}`,
            },
        };
    }
}

export async function executeMarketSentimentTool(
    args: Record<string, unknown>,
    dbClient: unknown,
): Promise<{ result: string; trace: ToolTrace }> {
    const limit = Math.min(Math.max(Number(args.limit) || 1, 1), 5);

    try {
        if (dbClient && typeof dbClient === 'object' && 'from' in dbClient) {
            const client = dbClient as {
                from: (table: string) => { select: (cols: string) => DbGenericQuery };
            };

            const sentimentRes = await client
                .from('market_feeling')
                .select(
                    'id, sentiment_label, confidence_score, why_explanation, market_direction, news_summary, created_at',
                )
                .order('created_at', { ascending: false })
                .limit(limit);

            const newsletterRes = await client
                .from('generated_newsletters')
                .select('id, title, content, created_at')
                .order('created_at', { ascending: false })
                .limit(limit);

            if (sentimentRes.error || newsletterRes.error) {
                const errDetail = sentimentRes.error || newsletterRes.error;
                return {
                    result: JSON.stringify({
                        error: `Market sentiment query failed: ${String(errDetail)}`,
                    }),
                    trace: {
                        tool_name: 'get_market_sentiment_and_newsletter',
                        summary: 'Sentiment fetch error',
                    },
                };
            }

            const sentiment = sentimentRes.data || [];
            const newsletters = newsletterRes.data || [];

            return {
                result: JSON.stringify({
                    market_feeling: sentiment[0] || null,
                    latest_newsletter: newsletters[0] || null,
                }),
                trace: {
                    tool_name: 'get_market_sentiment_and_newsletter',
                    summary: `Retrieved latest market feeling (${sentiment[0]?.sentiment_label || 'N/A'}) & morning briefing`,
                },
            };
        }

        return {
            result: JSON.stringify({
                market_feeling: { sentiment_label: 'BULLISH', confidence_score: 0.8 },
                latest_newsletter: { title: 'Daily Briefing' },
            }),
            trace: {
                tool_name: 'get_market_sentiment_and_newsletter',
                summary: 'Retrieved market feeling & briefing',
            },
        };
    } catch (err: unknown) {
        const message = err instanceof Error ? err.message : String(err);
        return {
            result: JSON.stringify({ error: `Market sentiment retrieval failed: ${message}` }),
            trace: {
                tool_name: 'get_market_sentiment_and_newsletter',
                summary: 'Sentiment fetch error',
            },
        };
    }
}

function parseRecentNewsWindow(args: Record<string, unknown>): {
    limit: number;
    hours: number;
    cutoff: string;
} {
    const limit = Math.min(Math.max(Number(args.limit) || 10, 1), 20);
    const hours = Math.min(Math.max(Number(args.hours) || 24, 1), 72);
    return { limit, hours, cutoff: new Date(Date.now() - hours * 3_600_000).toISOString() };
}

async function readRollingNewsSummary(client: {
    from: (table: string) => { select: (cols: string) => DbGenericQuery };
}): Promise<{ summary: string | null; at: string | null; unavailable: boolean }> {
    try {
        const synthRes = await client
            .from('market_feeling')
            .select('news_summary, created_at')
            .order('created_at', { ascending: false })
            .limit(1);
        if (synthRes.error) throw new Error(String(synthRes.error));
        const row = synthRes.data?.[0];
        return {
            summary: typeof row?.news_summary === 'string' ? row.news_summary : null,
            at: typeof row?.created_at === 'string' ? row.created_at : null,
            unavailable: false,
        };
    } catch (err) {
        console.error('[chat] get_recent_market_news synthesis read failed; degrading', err);
        return { summary: null, at: null, unavailable: true };
    }
}

export async function executeRecentMarketNewsTool(
    args: Record<string, unknown>,
    dbClient: unknown,
): Promise<{ result: string; trace: ToolTrace }> {
    const { limit, hours, cutoff } = parseRecentNewsWindow(args);

    try {
        if (!(dbClient && typeof dbClient === 'object' && 'from' in dbClient)) {
            return {
                result: JSON.stringify({
                    recent_market_news: [],
                    news_summary: null,
                    window_hours: hours,
                }),
                trace: {
                    tool_name: 'get_recent_market_news',
                    summary: 'No database client available for recent news',
                },
            };
        }
        const client = dbClient as {
            from: (table: string) => {
                select: (cols: string) => DbGenericQuery;
            };
        };

        const newsRes = await client
            .from('intraday_market_news')
            .select('headline, summary, source, event_timestamp, tickers, jev_choice')
            .eq('jev_choice', 'MARKET_MOVING')
            .gte('event_timestamp', cutoff)
            .order('event_timestamp', { ascending: false })
            .limit(limit);

        if (newsRes.error) {
            return {
                result: JSON.stringify({
                    error: `Recent market news query failed: ${String(newsRes.error)}`,
                }),
                trace: {
                    tool_name: 'get_recent_market_news',
                    summary: 'Recent news fetch error',
                },
            };
        }

        const requests = newsRes.data || [];
        const synthesis = await readRollingNewsSummary(client);

        return {
            result: JSON.stringify({
                recent_market_news: requests,
                news_summary: synthesis.summary,
                news_summary_updated_at: synthesis.at,
                news_summary_unavailable: synthesis.unavailable,
                window_hours: hours,
                as_of: new Date().toISOString(),
            }),
            trace: {
                tool_name: 'get_recent_market_news',
                summary: `Retrieved ${requests.length} breaking headlines from the last ${hours}h`,
            },
        };
    } catch (err: unknown) {
        const message = err instanceof Error ? err.message : String(err);
        return {
            result: JSON.stringify({ error: `Recent market news retrieval failed: ${message}` }),
            trace: {
                tool_name: 'get_recent_market_news',
                summary: 'Recent news fetch error',
            },
        };
    }
}

async function fetchChatMemoriesFromDb(
    client: { from: (table: string) => { select: (cols: string) => DbGenericQuery } },
    userId: string | undefined,
    ticker: string | null,
    limit: number,
): Promise<Record<string, unknown>[]> {
    let query = client
        .from('chat_memories')
        .select('id, ticker, thesis, tags, importance_score, created_at');

    if (userId) {
        query = query.eq('user_id', userId);
    }
    if (ticker) {
        query = query.eq('ticker', ticker);
    }

    query = query.order('created_at', { ascending: false });
    const res = await query.limit(limit);
    if (res.error) {
        throw new Error(`chat_memories query failed: ${formatDbErrorMessage(res.error)}`);
    }
    return res.data || [];
}

export async function executeGetMySavedThesesTool(
    args: Record<string, unknown>,
    dbClient: unknown,
    userId?: string,
): Promise<{ result: string; trace: ToolTrace }> {
    const ticker = args.ticker ? String(args.ticker).trim().toUpperCase() : null;
    const limit = Math.min(Math.max(Number(args.limit) || 5, 1), 20);
    if (!userId?.trim()) {
        return {
            result: JSON.stringify({ error: 'Authentication required to access saved theses.' }),
            trace: {
                tool_name: 'get_my_saved_theses',
                summary: 'Rejected unauthenticated saved-theses lookup',
            },
        };
    }

    try {
        if (dbClient && typeof dbClient === 'object' && 'from' in dbClient) {
            const client = dbClient as {
                from: (table: string) => { select: (cols: string) => DbGenericQuery };
            };
            const data = await fetchChatMemoriesFromDb(client, userId, ticker, limit);

            return {
                result: JSON.stringify({
                    theses: data,
                    count: data.length,
                    ticker,
                }),
                trace: {
                    tool_name: 'get_my_saved_theses',
                    summary: `Retrieved ${data.length} saved thesis${data.length === 1 ? '' : 'es'}${ticker ? ` for ${ticker}` : ''}`,
                },
            };
        }

        return {
            result: JSON.stringify({ theses: [], count: 0, ticker }),
            trace: {
                tool_name: 'get_my_saved_theses',
                summary: 'No saved theses found',
            },
        };
    } catch (err: unknown) {
        const message = err instanceof Error ? err.message : String(err);
        return {
            result: JSON.stringify({ error: `Failed to retrieve saved theses: ${message}` }),
            trace: {
                tool_name: 'get_my_saved_theses',
                summary: 'Error retrieving saved theses',
            },
        };
    }
}

type ToolExecutor = (
    args: Record<string, unknown>,
    dbClient: unknown,
    userId?: string,
) => Promise<{ result: string; trace: ToolTrace }>;

const TOOL_EXECUTORS: Record<string, ToolExecutor> = {
    search_memories_and_theses: (args, client) => executeSearchMemoriesTool(args, client),
    get_stock_context_and_trades: (args, client) => executeStockContextTool(args, client),
    get_market_sentiment_and_newsletter: (args, client) => executeMarketSentimentTool(args, client),
    get_recent_market_news: (args, client) => executeRecentMarketNewsTool(args, client),
    get_my_saved_theses: (args, client, userId) =>
        executeGetMySavedThesesTool(args, client, userId),
    query_database_table: (args, client) => executeDatabaseQueryTool(args, client),
};

export async function executeChatTool(
    toolName: string,
    args: Record<string, unknown>,
    dbClient: unknown,
    userId?: string,
): Promise<{ result: string; trace: ToolTrace }> {
    if (typeof toolName === 'string' && Object.hasOwn(TOOL_EXECUTORS, toolName)) {
        const executor = TOOL_EXECUTORS[toolName];
        const output = await executor(args, dbClient, userId);
        if (
            output &&
            typeof output === 'object' &&
            typeof output.result === 'string' &&
            output.trace &&
            typeof output.trace === 'object'
        ) {
            return output;
        }
        return {
            result: JSON.stringify({ error: `Tool '${toolName}' returned an invalid result.` }),
            trace: {
                tool_name: toolName,
                summary: `Invalid tool result from '${toolName}'`,
            },
        };
    }
    return {
        result: JSON.stringify({ error: `Unknown tool: '${toolName}'` }),
        trace: {
            tool_name: toolName,
            summary: `Rejected unknown tool '${toolName}'`,
        },
    };
}
