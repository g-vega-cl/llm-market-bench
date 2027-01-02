import { getDbServerClient } from '~/lib/db';
import { logHomeApiError, logHomeApiWarn } from './fetch-barometer';
import {
    type LiveTraderLedgerFilter,
    normalizeLedgerFilter,
    normalizeLedgerPage,
} from './ledger-page';

export {
    type LiveTraderLedgerFilter,
    type LiveTraderLedgerFilterParam,
    ledgerFilterToParam,
    MAX_LEDGER_PAGE,
    normalizeLedgerFilter,
    normalizeLedgerPage,
} from './ledger-page';

export type LiveTraderLedgerAsset = 'spy' | 'btc';
export type LiveTraderLedgerAgent = 'auto' | 'Jev';

export const LIVE_TRADER_LEDGER_PAGE_SIZE = 10;
const RANGE_NOT_SATISFIABLE = 'PGRST103';
const LEDGER_TRADE_COLUMNS =
    'id, portfolio_id, executed_at, signal, quantity, price, realized_pnl, realized_pnl_pct, reasoning';

interface LedgerOwnerConfig {
    ownerId: string;
    agent: LiveTraderLedgerAgent;
}

const LEDGER_OWNERS: Record<LiveTraderLedgerAsset, readonly LedgerOwnerConfig[]> = {
    spy: [{ ownerId: 'live-spy-trader', agent: 'auto' }],
    btc: [
        { ownerId: 'live-btc-trader', agent: 'auto' },
        { ownerId: 'live-btc-jev', agent: 'Jev' },
    ],
};

export interface LiveTraderLedgerTrade {
    id: string;
    executedAt: string;
    side: string;
    agent: LiveTraderLedgerAgent;
    quantity: number;
    price: number;
    realizedPnl: number | null;
    realizedPnlPct: number | null;
    rationale: string;
}

export interface LiveTraderLedgerPageResult {
    asset: LiveTraderLedgerAsset;
    page: number;
    pageSize: number;
    totalTrades: number;
    totalPages: number;
    filter: LiveTraderLedgerFilter;
    allTrades: number;
    unavailable: boolean;
    trades: LiveTraderLedgerTrade[];
}

interface RawPortfolioRow {
    id?: unknown;
    owner_id?: unknown;
}

interface RawTradeRow {
    id?: unknown;
    portfolio_id?: unknown;
    executed_at?: unknown;
    signal?: unknown;
    quantity?: unknown;
    price?: unknown;
    realized_pnl?: unknown;
    realized_pnl_pct?: unknown;
    reasoning?: unknown;
}

function asString(value: unknown): string | null {
    return typeof value === 'string' ? value : null;
}

function asNumber(value: unknown): number | null {
    if (value === null || value === undefined || value === '') return null;
    const parsed = typeof value === 'number' ? value : Number(value);
    return Number.isFinite(parsed) ? parsed : null;
}

function emptyLedger(
    asset: LiveTraderLedgerAsset,
    unavailable: boolean,
    filter: LiveTraderLedgerFilter = 'all',
    allTrades = 0,
): LiveTraderLedgerPageResult {
    return {
        asset,
        page: 1,
        pageSize: LIVE_TRADER_LEDGER_PAGE_SIZE,
        totalTrades: 0,
        totalPages: 1,
        filter,
        allTrades,
        unavailable,
        trades: [],
    };
}

function mapTradeRow(
    row: RawTradeRow,
    agentByPortfolioId: Map<string, LiveTraderLedgerAgent>,
): LiveTraderLedgerTrade | null {
    const id = asString(row.id);
    const portfolioId = asString(row.portfolio_id);
    const executedAt = asString(row.executed_at);
    const signal = asString(row.signal);
    if (!id || !portfolioId || !executedAt || !signal) return null;

    const agent = agentByPortfolioId.get(portfolioId);
    if (!agent) return null;

    const quantity = asNumber(row.quantity);
    const price = asNumber(row.price);
    if (quantity === null || price === null) return null;

    const upperSignal = signal.toUpperCase();
    const isExit = upperSignal === 'SELL' || upperSignal === 'COVER';
    return {
        id,
        executedAt,
        side: signal,
        agent,
        quantity,
        price,
        realizedPnl: isExit ? asNumber(row.realized_pnl) : null,
        realizedPnlPct: isExit ? asNumber(row.realized_pnl_pct) : null,
        rationale: asString(row.reasoning) ?? '',
    };
}

async function resolvePortfolioAgents(
    db: ReturnType<typeof getDbServerClient>,
    asset: LiveTraderLedgerAsset,
) {
    const owners = LEDGER_OWNERS[asset];
    const portfolioResult = await db
        .from('portfolios')
        .select('id, owner_id')
        .in(
            'owner_id',
            owners.map((owner) => owner.ownerId),
        );
    if (portfolioResult.error) throw portfolioResult.error;

    const ownerToAgent = new Map<string, LiveTraderLedgerAgent>(
        owners.map((owner) => [owner.ownerId, owner.agent]),
    );
    const agentByPortfolioId = new Map<string, LiveTraderLedgerAgent>();
    for (const row of (portfolioResult.data ?? []) as RawPortfolioRow[]) {
        const id = asString(row.id);
        const ownerId = asString(row.owner_id);
        if (!id || !ownerId) continue;
        const agent = ownerToAgent.get(ownerId);
        if (agent) agentByPortfolioId.set(id, agent);
    }
    return agentByPortfolioId;
}

function queryTradePage(
    db: ReturnType<typeof getDbServerClient>,
    portfolioIds: string[],
    pageNumber: number,
    filter: LiveTraderLedgerFilter,
) {
    const base = db
        .from('trades')
        .select(LEDGER_TRADE_COLUMNS, { count: 'exact' })
        .in('portfolio_id', portfolioIds);
    const filtered =
        filter === 'exits'
            ? base.in('signal', ['SELL', 'COVER']).not('realized_pnl', 'is', null)
            : base;
    return filtered
        .order('executed_at', { ascending: false })
        .order('id', { ascending: false })
        .range(
            (pageNumber - 1) * LIVE_TRADER_LEDGER_PAGE_SIZE,
            pageNumber * LIVE_TRADER_LEDGER_PAGE_SIZE - 1,
        );
}

function errorCode(error: unknown): string | null {
    if (typeof error !== 'object' || error === null) return null;
    const code = (error as { code?: unknown }).code;
    return typeof code === 'string' ? code : null;
}

async function fetchTradeCount(
    db: ReturnType<typeof getDbServerClient>,
    portfolioIds: string[],
    filter: LiveTraderLedgerFilter,
): Promise<number> {
    const base = db
        .from('trades')
        .select('id', { count: 'exact', head: true })
        .in('portfolio_id', portfolioIds);
    const filtered =
        filter === 'exits'
            ? base.in('signal', ['SELL', 'COVER']).not('realized_pnl', 'is', null)
            : base;
    const result = await filtered;
    if (result.error) throw result.error;
    if (typeof result.count !== 'number') throw new Error('Trade count unavailable');
    return result.count;
}

async function fetchTradePageClamped(
    db: ReturnType<typeof getDbServerClient>,
    portfolioIds: string[],
    requestedPage: number,
    filter: LiveTraderLedgerFilter,
) {
    let activePage = requestedPage;
    let tradeResult = await queryTradePage(db, portfolioIds, activePage, filter);
    let totalTrades: number | null = null;

    if (tradeResult.error) {
        if (errorCode(tradeResult.error) !== RANGE_NOT_SATISFIABLE) throw tradeResult.error;
        totalTrades = await fetchTradeCount(db, portfolioIds, filter);
        if (totalTrades === 0) {
            return { tradeResult, activePage: 1, totalTrades };
        }
        const lastPage = Math.max(1, Math.ceil(totalTrades / LIVE_TRADER_LEDGER_PAGE_SIZE));
        activePage = Math.min(requestedPage, lastPage);
        tradeResult = await queryTradePage(db, portfolioIds, activePage, filter);
        if (tradeResult.error) throw tradeResult.error;
    }

    return { tradeResult, activePage, totalTrades };
}

async function loadTradePage(
    db: ReturnType<typeof getDbServerClient>,
    portfolioIds: string[],
    agentByPortfolioId: Map<string, LiveTraderLedgerAgent>,
    requestedPage: number,
    filter: LiveTraderLedgerFilter,
) {
    const clamped = await fetchTradePageClamped(db, portfolioIds, requestedPage, filter);
    let activePage = clamped.activePage;
    let tradeResult = clamped.tradeResult;
    let rows = (tradeResult.data ?? []) as RawTradeRow[];
    let totalTrades =
        clamped.totalTrades ??
        (typeof tradeResult.count === 'number' ? tradeResult.count : rows.length);
    if (totalTrades === 0) {
        return { page: 1, totalTrades: 0, trades: [] as LiveTraderLedgerTrade[] };
    }

    const totalPages = Math.max(1, Math.ceil(totalTrades / LIVE_TRADER_LEDGER_PAGE_SIZE));
    if (rows.length === 0 && activePage > totalPages) {
        activePage = totalPages;
        tradeResult = await queryTradePage(db, portfolioIds, activePage, filter);
        if (tradeResult.error) throw tradeResult.error;
        rows = (tradeResult.data ?? []) as RawTradeRow[];
        totalTrades = typeof tradeResult.count === 'number' ? tradeResult.count : totalTrades;
    }

    const trades = rows
        .map((row) => mapTradeRow(row, agentByPortfolioId))
        .filter((trade): trade is LiveTraderLedgerTrade => trade !== null);
    const droppedCount = rows.length - trades.length;
    if (droppedCount > 0) {
        logHomeApiWarn(
            `[fetchLiveTraderLedgerPage] Dropped ${droppedCount} malformed trade row(s) on page ${activePage}`,
        );
        if (trades.length === 0 && totalTrades <= rows.length) {
            totalTrades = 0;
        }
    }
    return { page: activePage, totalTrades, trades };
}

function portfolioIdsForFilter(
    agentByPortfolioId: Map<string, LiveTraderLedgerAgent>,
    filter: LiveTraderLedgerFilter,
): string[] {
    if (filter === 'auto' || filter === 'Jev') {
        return [...agentByPortfolioId.entries()]
            .filter(([, agent]) => agent === filter)
            .map(([portfolioId]) => portfolioId);
    }
    return [...agentByPortfolioId.keys()];
}

export async function fetchLiveTraderLedgerPage(
    asset: LiveTraderLedgerAsset,
    requestedPage: number,
    requestedFilter: LiveTraderLedgerFilter = 'all',
): Promise<LiveTraderLedgerPageResult> {
    const page = normalizeLedgerPage(requestedPage);
    const rawFilter = normalizeLedgerFilter(requestedFilter);
    const filter: LiveTraderLedgerFilter =
        asset === 'spy' && rawFilter === 'Jev' ? 'all' : rawFilter;

    try {
        const db = getDbServerClient();
        const agentByPortfolioId = await resolvePortfolioAgents(db, asset);
        const allPortfolioIds = [...agentByPortfolioId.keys()];
        if (allPortfolioIds.length === 0) return emptyLedger(asset, false, filter, 0);

        const filteredPortfolioIds = portfolioIdsForFilter(agentByPortfolioId, filter);
        const allTradesPromise =
            filter === 'all' ? null : fetchTradeCount(db, allPortfolioIds, 'all').catch(() => null);
        if (filteredPortfolioIds.length === 0) {
            const allTrades = (await allTradesPromise) ?? 0;
            return emptyLedger(asset, false, filter, allTrades);
        }

        const pageResult = await loadTradePage(
            db,
            filteredPortfolioIds,
            agentByPortfolioId,
            page,
            filter,
        );
        const allTrades =
            filter === 'all'
                ? pageResult.totalTrades
                : ((await allTradesPromise) ?? pageResult.totalTrades);
        if (pageResult.totalTrades === 0) return emptyLedger(asset, false, filter, allTrades);

        return {
            asset,
            page: pageResult.page,
            pageSize: LIVE_TRADER_LEDGER_PAGE_SIZE,
            totalTrades: pageResult.totalTrades,
            totalPages: Math.max(
                1,
                Math.ceil(pageResult.totalTrades / LIVE_TRADER_LEDGER_PAGE_SIZE),
            ),
            filter,
            allTrades,
            unavailable: false,
            trades: pageResult.trades,
        };
    } catch (err) {
        logHomeApiError('[fetchLiveTraderLedgerPage] Failed to load trade ledger:', err);
        return emptyLedger(asset, true, filter, 0);
    }
}
