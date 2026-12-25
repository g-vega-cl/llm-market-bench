import { ALLOWED_READ_TABLES } from './chat-tool-defs';
import type { ToolTrace } from './chat-types';

export interface DbGenericQuery {
    eq: (col: string, val: unknown) => DbGenericQuery;
    gte: (col: string, val: unknown) => DbGenericQuery;
    ilike: (col: string, pattern: string) => DbGenericQuery;
    contains: (col: string, val: unknown) => DbGenericQuery;
    order: (col: string, opts?: { ascending?: boolean }) => DbGenericQuery;
    limit: (n: number) => Promise<{ data: Record<string, unknown>[] | null; error?: unknown }>;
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

const DEFAULT_ORDER_BY_COLUMN: Record<string, string> = {
    fred_series_cache: 'fetched_at',
    portfolios: 'last_updated_at',
    portfolio_positions: 'last_updated_at',
    portfolio_performance: 'date',
    trades: 'executed_at',
    daily_stock_picks: 'target_date',
    sector_predictions: 'prediction_date',
    gov_macro_liquidity: 'record_date',
    gov_contracts: 'award_date',
    institutional_whale_stakes: 'filing_date',
    congress_trades: 'disclosure_date',
    insider_trades: 'filing_date',
    intraday_market_news: 'event_timestamp',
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
    const defaultCols = Object.hasOwn(ALLOWED_READ_TABLES, tableName)
        ? ALLOWED_READ_TABLES[tableName]
        : '';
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

function validateTableColumnArg(
    tableName: string,
    rawValue: unknown,
    allowedCols: Set<string>,
    defaultValue: string | null,
    kind: 'Filter' | 'Order',
): { col: string | null; errorResult?: { result: string; trace: ToolTrace } } {
    const trimmed =
        typeof rawValue === 'string' || typeof rawValue === 'number'
            ? String(rawValue).trim().toLowerCase()
            : '';
    const col = trimmed || defaultValue;
    if (col && !allowedCols.has(col)) {
        return {
            col,
            errorResult: {
                result: JSON.stringify({
                    error: `${kind} column '${col}' is not allowed for table '${tableName}'.`,
                }),
                trace: {
                    tool_name: 'query_database_table',
                    summary: `Blocked invalid ${kind.toLowerCase()} column on '${tableName}'`,
                },
            },
        };
    }
    return { col };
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

async function runValidatedTableQuery(
    dbClient: unknown,
    queryParams: QueryParams,
): Promise<{ result: string; trace: ToolTrace }> {
    const { tableName } = queryParams;
    if (!(dbClient && typeof dbClient === 'object' && 'from' in dbClient)) {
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
    }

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

    if (!Object.hasOwn(ALLOWED_READ_TABLES, tableName)) {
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

    const defaultOrderBy = Object.hasOwn(DEFAULT_ORDER_BY_COLUMN, tableName)
        ? DEFAULT_ORDER_BY_COLUMN[tableName]
        : 'created_at';
    const allowedCols = new Set(
        ALLOWED_READ_TABLES[tableName].split(',').map((c) => c.trim().toLowerCase()),
    );
    const filterCheck = validateTableColumnArg(
        tableName,
        args.filter_column,
        allowedCols,
        null,
        'Filter',
    );
    if (filterCheck.errorResult) return filterCheck.errorResult;

    const orderCheck = validateTableColumnArg(
        tableName,
        args.order_by,
        allowedCols,
        defaultOrderBy,
        'Order',
    );
    if (orderCheck.errorResult) return orderCheck.errorResult;

    const queryParams: QueryParams = {
        tableName,
        selectCols: resolveSafeSelectColumns(tableName, args.select_columns),
        filterCol: filterCheck.col,
        filterVal: args.filter_value,
        orderBy: orderCheck.col ?? defaultOrderBy,
        ascending: Boolean(args.ascending),
        limitCount: Math.min(Math.max(Number(args.limit) || 10, 1), 50),
    };

    try {
        return await runValidatedTableQuery(dbClient, queryParams);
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
