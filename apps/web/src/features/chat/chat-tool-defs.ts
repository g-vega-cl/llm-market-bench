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

export const GET_RECENT_MARKET_NEWS_TOOL: ChatToolDefinition = {
    type: 'function',
    function: {
        name: 'get_recent_market_news',
        description:
            'Retrieve recent breaking market news headlines and the rolling AI news synthesis from the last 24 hours, including pre-market and overnight items. Use this for "why is the market moving", pre-market moves, or overnight news questions.',
        parameters: {
            type: 'object',
            properties: {
                limit: {
                    type: 'number',
                    description: 'Maximum number of headlines to return (default: 10, max: 20).',
                },
                hours: {
                    type: 'number',
                    description: 'Look-back window in hours (default: 24, max: 72).',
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
            'Execute a safe, structured read-only query against allowlisted PostgreSQL tables (e.g. trades, portfolios, sector_predictions, prompt_experiments, generated_newsletters, decisions, memories, cause_and_effect, market_feeling).',
        parameters: {
            type: 'object',
            properties: {
                table_name: {
                    type: 'string',
                    description:
                        'Name of the database table to query (e.g. trades, portfolios, sector_predictions, decisions, memories, cause_and_effect).',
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
                    description: 'Optional column name to sort results by (e.g. created_at).',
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
            "Retrieve the user's personal saved research theses and private market notes from their chat_memories. Use this when the user asks about their own saved notes, past theses, or personal insights.",
        parameters: {
            type: 'object',
            properties: {
                ticker: {
                    type: 'string',
                    description:
                        "Optional stock ticker (e.g. NVO, NVDA, AAPL) to filter the user's private theses.",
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
    GET_RECENT_MARKET_NEWS_TOOL,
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
    trades: 'id, portfolio_id, ticker, signal, quantity, price, realized_pnl, reasoning, reasoning_source, decision_id, executed_at',
    decisions: 'id, model_name, ticker, signal, reasoning, confidence, status, created_at',
    daily_stock_picks:
        'id, basket_id, target_date, model_name, ticker, direction, rank, confidence, expected_return_pct, reasoning, status',
    memories:
        'id, content, metadata, importance_score, memory_type, status, target_date, relevance_score, created_at',
    cause_and_effect: 'id, event_id, analysis, market_outcome, confidence, tags, created_at',
    market_feeling:
        'id, sentiment_label, confidence_score, why_explanation, market_direction, primary_concern, secondary_concern, news_summary, created_at',
    intraday_market_news:
        'id, headline, summary, source, event_timestamp, jev_choice, tickers, created_at',
    sector_predictions:
        'id, prediction_date, target_date, model_name, predicted_sector, predicted_worst_sector, reasoning, status, sector_percentile_score',
    daily_predictions:
        'id, prediction_date, target_date, ticker, model_name, predicted_direction, confidence, expected_return_pct, rationale, open_price, close_price, actual_direction, is_correct, status, created_at',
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
