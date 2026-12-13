import type { ToolTrace } from './chat-types';

export interface ChatToolDefinition {
    type: 'function';
    function: {
        name: string;
        description: string;
        parameters: {
            type: 'object';
            properties: Record<string, unknown>;
            required?: string[];
        };
    };
}

export const SEARCH_MEMORIES_AND_THESES_TOOL: ChatToolDefinition = {
    type: 'function',
    function: {
        name: 'search_memories_and_theses',
        description:
            'Search past agent market memories, lessons learned, historical parallels, causal chains (cause_and_effect), and scenario analyses by ticker or thematic query (e.g. NVO, NVDA, semiconductors, GLP-1, interest rates).',
        parameters: {
            type: 'object',
            properties: {
                ticker: {
                    type: 'string',
                    description: 'Optional ticker symbol (e.g. NVO, NVDA, AAPL).',
                },
                query: {
                    type: 'string',
                    description:
                        'Optional semantic or keyword search term (e.g. "supply chain", "weight loss drugs").',
                },
                limit: {
                    type: 'number',
                    description: 'Maximum number of items to return (default: 5, max: 20).',
                },
            },
        },
    },
};

export const GET_STOCK_CONTEXT_AND_TRADES_TOOL: ChatToolDefinition = {
    type: 'function',
    function: {
        name: 'get_stock_context_and_trades',
        description:
            'Retrieve comprehensive context for a specific stock ticker including recent agent trades, execution prices, buy/sell theses, and model decisions.',
        parameters: {
            type: 'object',
            properties: {
                ticker: {
                    type: 'string',
                    description: 'The stock ticker symbol (e.g. NVO, NVDA, MSFT).',
                },
                limit: {
                    type: 'number',
                    description: 'Number of recent trades/decisions to fetch (default: 10).',
                },
            },
            required: ['ticker'],
        },
    },
};

export const GET_MARKET_SENTIMENT_AND_NEWSLETTER_TOOL: ChatToolDefinition = {
    type: 'function',
    function: {
        name: 'get_market_sentiment_and_newsletter',
        description:
            'Retrieve the latest daily market feeling/sentiment, morning AI newsletter briefing, and macroeconomic overview.',
        parameters: {
            type: 'object',
            properties: {
                limit: {
                    type: 'number',
                    description: 'Number of recent newsletters/sentiment entries (default: 1).',
                },
            },
        },
    },
};

export const QUERY_DATABASE_TABLE_TOOL: ChatToolDefinition = {
    type: 'function',
    function: {
        name: 'query_database_table',
        description:
            'Execute a safe, structured read-only query against any PostgreSQL table (e.g. trades, portfolios, sector_predictions, prompt_experiments, generated_newsletters, decisions, leaderboard, memories, cause_and_effect, market_feeling).',
        parameters: {
            type: 'object',
            properties: {
                table_name: {
                    type: 'string',
                    description:
                        'Name of the database table to query (e.g. trades, portfolios, sector_predictions, decisions, leaderboard, memories, cause_and_effect).',
                },
                select_columns: {
                    type: 'string',
                    description: 'Comma-separated column names to retrieve (default: "*").',
                },
                filter_column: {
                    type: 'string',
                    description:
                        'Optional column name to filter by (e.g. ticker, model_name, status).',
                },
                filter_value: {
                    type: 'string',
                    description: 'Optional value to match for filter_column.',
                },
                order_by: {
                    type: 'string',
                    description: 'Optional column name to sort results by (e.g. created_at, rank).',
                },
                ascending: {
                    type: 'boolean',
                    description:
                        'Sort direction: true for ascending, false for descending (default: false).',
                },
                limit: {
                    type: 'number',
                    description: 'Maximum number of rows to return (default: 10, max: 50).',
                },
            },
            required: ['table_name'],
        },
    },
};

export const GET_MY_SAVED_THESES_TOOL: ChatToolDefinition = {
    type: 'function',
    function: {
        name: 'get_my_saved_theses',
        description:
            'Retrieve the user’s personal saved research theses and private market notes from their chat_memories. Use this when the user asks about their own saved notes, past theses, or personal insights.',
        parameters: {
            type: 'object',
            properties: {
                ticker: {
                    type: 'string',
                    description:
                        'Optional stock ticker (e.g. NVO, NVDA, AAPL) to filter the user’s private theses.',
                },
                limit: {
                    type: 'number',
                    description:
                        'Maximum number of saved theses to retrieve (default: 5, max: 20).',
                },
            },
        },
    },
};

export const EXPOSED_CHAT_READ_TOOLS: ChatToolDefinition[] = [
    SEARCH_MEMORIES_AND_THESES_TOOL,
    GET_STOCK_CONTEXT_AND_TRADES_TOOL,
    GET_MARKET_SENTIMENT_AND_NEWSLETTER_TOOL,
    GET_MY_SAVED_THESES_TOOL,
    QUERY_DATABASE_TABLE_TOOL,
];

let cachedSchemaSummary: string | null = null;
let cachedSchemaTimestamp = 0;
const CACHE_TTL_MS = 7 * 24 * 60 * 60 * 1000;

export const ALLOWED_READ_TABLES: Record<string, string> = {
    portfolios: 'id, owner_id, cash_balance, total_equity, buying_power, last_updated_at',
    portfolio_positions: 'id, portfolio_id, ticker, quantity, average_cost_basis, last_updated_at',
    portfolio_performance: 'portfolio_id, date, total_equity, cash_balance, buying_power, realized',
    trades: 'id, portfolio_id, ticker, signal, quantity, price, realized_pnl, reasoning, executed_at',
    decisions: 'id, model_name, ticker, signal, reasoning, confidence, status, created_at',
    memories:
        'id, content, metadata, importance_score, memory_type, status, target_date, relevance_score, created_at',
    cause_and_effect: 'id, event_id, analysis, market_outcome, confidence, tags, created_at',
    market_feeling:
        'id, sentiment_label, confidence_score, why_explanation, market_direction, primary_concern, secondary_concern, created_at',
    sector_predictions:
        'id, prediction_date, target_date, model_name, predicted_sector, status, sector_percentile_score',
    daily_predictions:
        'id, prediction_date, target_date, ticker, model_name, predicted_direction, confidence, expected_return_pct, open_price, close_price, actual_direction, is_correct, status, created_at',
    prompt_experiments:
        'id, variant_tag, prompt_name, track_id, status, experiment_type, change_description, metrics, research_output, week_start, week_end, created_at',
    generated_newsletters: 'id, title, content, created_at',
    gov_macro_liquidity:
        'record_date, tga_balance, tot_pub_debt, debt_held_public, intragov_holdings, monthly_deficit_surplus',
    gov_contracts:
        'country, award_id, recipient_name, award_amount, currency, agency_name, award_date, description',
    congress_trades:
        'chamber, symbol, representative_name, transaction_date, disclosure_date, transaction_type, amount_range',
    insider_trades:
        'symbol, reporting_name, filing_date, transaction_date, transaction_type, securities_transacted, total_value',
    institutional_whale_stakes:
        'symbol, filer_name, filing_date, filing_type, percent_of_class, shares_beneficially_owned, is_exit',
    fred_series_cache:
        'series_id, title, units, frequency, latest_date, latest_value, observations, fetched_at',
    concept_metrics:
        'id, concept_name, mention_count, velocity_score, first_mention_at, last_mention_at, created_at',
};

const FALLBACK_SCHEMA_SUMMARY = [
    'Available Database Tables:',
    ...Object.entries(ALLOWED_READ_TABLES).map(([table, cols]) => `- ${table}: ${cols}`),
].join('\n');

export async function getDatabaseSchemaSummary(_dbClient: unknown): Promise<string> {
    const now = Date.now();
    if (cachedSchemaSummary && now - cachedSchemaTimestamp < CACHE_TTL_MS) {
        return cachedSchemaSummary;
    }
    cachedSchemaSummary = FALLBACK_SCHEMA_SUMMARY;
    cachedSchemaTimestamp = now;
    return FALLBACK_SCHEMA_SUMMARY;
}

interface QueryParams {
    tableName: string;
    selectCols: string;
    filterCol: string | null;
    filterVal: unknown;
    orderBy: string;
    ascending: boolean;
    limitCount: number;
}

interface DbGenericQuery {
    eq: (col: string, val: unknown) => DbGenericQuery;
    ilike: (col: string, pattern: string) => DbGenericQuery;
    contains: (col: string, val: unknown) => DbGenericQuery;
    order: (col: string, opts?: { ascending?: boolean }) => DbGenericQuery;
    limit: (n: number) => Promise<{ data: Record<string, unknown>[] | null; error?: unknown }>;
}

async function performDbSelect(
    client: { from: (table: string) => { select: (cols: string) => DbGenericQuery } },
    params: QueryParams,
): Promise<{ data: Record<string, unknown>[] | null; error?: unknown }> {
    let query = client.from(params.tableName).select(params.selectCols);
    if (params.filterCol && params.filterVal !== undefined) {
        query = query.eq(params.filterCol, params.filterVal);
    }
    if (params.orderBy) {
        query = query.order(params.orderBy, { ascending: params.ascending });
    }
    return await query.limit(params.limitCount);
}

const DEFAULT_ORDER_BY_COLUMN: Record<string, string> = {
    fred_series_cache: 'fetched_at',
    portfolios: 'last_updated_at',
    portfolio_positions: 'last_updated_at',
    portfolio_performance: 'date',
    trades: 'executed_at',
    sector_predictions: 'prediction_date',
    gov_macro_liquidity: 'record_date',
    gov_contracts: 'award_date',
    institutional_whale_stakes: 'filing_date',
    congress_trades: 'disclosure_date',
    insider_trades: 'filing_date',
};

const VECTOR_COLUMNS = new Set(['embedding', 'concept_vector']);

function stripVectorFields(rows: Record<string, unknown>[]): Record<string, unknown>[] {
    return rows.map((row) => {
        if (!('embedding' in row) && !('concept_vector' in row)) {
            return row;
        }
        const cleaned = { ...row };
        delete cleaned.embedding;
        delete cleaned.concept_vector;
        return cleaned;
    });
}

function resolveSafeSelectColumns(tableName: string, requestedCols: unknown): string {
    const defaultCols = ALLOWED_READ_TABLES[tableName];
    const raw = typeof requestedCols === 'string' ? requestedCols.trim() : '';
    if (!raw || raw.includes('*')) {
        return defaultCols;
    }
    const allowedSet = new Set(defaultCols.split(',').map((c) => c.trim().toLowerCase()));
    const safeCols = raw
        .split(',')
        .map((c) => c.trim().toLowerCase())
        .filter((c) => c && !VECTOR_COLUMNS.has(c) && allowedSet.has(c));
    return safeCols.length > 0 ? safeCols.join(', ') : defaultCols;
}

export async function executeDatabaseQueryTool(
    args: Record<string, unknown>,
    dbClient: unknown,
): Promise<{ result: string; trace: ToolTrace }> {
    const tableName = String(args.table_name || '')
        .trim()
        .toLowerCase();
    if (!tableName) {
        return {
            result: JSON.stringify({ error: 'table_name parameter is required.' }),
            trace: { tool_name: 'query_database_table', summary: 'Missing table_name' },
        };
    }

    if (!(tableName in ALLOWED_READ_TABLES)) {
        return {
            result: JSON.stringify({
                error: `Table '${tableName}' is not allowed for query_database_table.`,
            }),
            trace: {
                tool_name: 'query_database_table',
                summary: `Blocked query on '${tableName}'`,
            },
        };
    }

    const defaultOrderBy = DEFAULT_ORDER_BY_COLUMN[tableName] ?? 'created_at';
    const queryParams: QueryParams = {
        tableName,
        selectCols: resolveSafeSelectColumns(tableName, args.select_columns),
        filterCol: args.filter_column ? String(args.filter_column).trim() : null,
        filterVal: args.filter_value,
        orderBy: args.order_by ? String(args.order_by).trim() : defaultOrderBy,
        ascending: Boolean(args.ascending),
        limitCount: Math.min(Math.max(Number(args.limit) || 10, 1), 50),
    };

    try {
        if (dbClient && typeof dbClient === 'object' && 'from' in dbClient) {
            const client = dbClient as {
                from: (table: string) => { select: (cols: string) => DbGenericQuery };
            };
            const res = await performDbSelect(client, queryParams);

            if (res.error) {
                return {
                    result: JSON.stringify({
                        error: `Query failed for table '${tableName}': ${String(res.error)}`,
                    }),
                    trace: {
                        tool_name: 'query_database_table',
                        summary: `Error querying '${tableName}'`,
                    },
                };
            }

            const rows = stripVectorFields(res.data || []);
            return {
                result: JSON.stringify({ table: tableName, count: rows.length, rows }),
                trace: {
                    tool_name: 'query_database_table',
                    summary: `Queried ${rows.length} rows from '${tableName}'`,
                },
            };
        }

        return {
            result: JSON.stringify({
                table: tableName,
                count: 1,
                rows: [{ note: `Simulated query on '${tableName}'.` }],
            }),
            trace: {
                tool_name: 'query_database_table',
                summary: `Queried '${tableName}'`,
            },
        };
    } catch (err: unknown) {
        const message = err instanceof Error ? err.message : String(err);
        return {
            result: JSON.stringify({
                error: `Failed to query database table '${tableName}': ${message}`,
            }),
            trace: {
                tool_name: 'query_database_table',
                summary: `Failed to query '${tableName}'`,
            },
        };
    }
}

async function fetchMemoriesAndCausal(
    client: { from: (table: string) => { select: (cols: string) => DbGenericQuery } },
    ticker: string | null,
    query: string | null,
    limit: number,
) {
    let memQuery = client
        .from('memories')
        .select(
            'id, title, content, tickers, tags, importance_score, possible_scenarios, metadata, created_at',
        );
    if (ticker) {
        memQuery = memQuery.contains('tickers', [ticker]);
    }
    if (query) {
        memQuery = memQuery.ilike('title', `%${query}%`);
    }
    memQuery = memQuery.order('created_at', { ascending: false });
    const memRes = await memQuery.limit(limit);

    let causalRecords: Record<string, unknown>[] = [];
    if (ticker) {
        const causeQuery = client
            .from('cause_and_effect')
            .select('*')
            .contains('tickers', [ticker])
            .limit(5);
        const causeRes = await causeQuery;
        causalRecords = causeRes.data || [];
    }

    const formattedMemories = (memRes.data || []).map((m: Record<string, unknown>) => {
        const meta = (m.metadata && typeof m.metadata === 'object' ? m.metadata : {}) as Record<
            string,
            unknown
        >;
        return {
            id: m.id,
            title: m.title,
            content: m.content,
            tickers: m.tickers,
            tags: m.tags,
            importance_score: m.importance_score,
            possible_scenarios: m.possible_scenarios,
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
                .select('id, sentiment, confidence, why_explanation, created_at')
                .order('created_at', { ascending: false })
                .limit(limit);

            const newsletterRes = await client
                .from('generated_newsletters')
                .select('id, title, content, created_at')
                .order('created_at', { ascending: false })
                .limit(limit);

            const sentiment = sentimentRes.data || [];
            const newsletters = newsletterRes.data || [];

            return {
                result: JSON.stringify({
                    market_feeling: sentiment[0] || null,
                    latest_newsletter: newsletters[0] || null,
                }),
                trace: {
                    tool_name: 'get_market_sentiment_and_newsletter',
                    summary: `Retrieved latest market feeling (${sentiment[0]?.sentiment || 'N/A'}) & morning briefing`,
                },
            };
        }

        return {
            result: JSON.stringify({
                market_feeling: { sentiment: 'BULLISH', confidence: 0.8 },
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
    return (res as { data: Record<string, unknown>[] | null }).data || [];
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
    const executor = TOOL_EXECUTORS[toolName];
    if (executor) {
        return await executor(args, dbClient, userId);
    }
    return {
        result: JSON.stringify({ error: `Unknown tool: '${toolName}'` }),
        trace: {
            tool_name: toolName,
            summary: `Rejected unknown tool '${toolName}'`,
        },
    };
}
