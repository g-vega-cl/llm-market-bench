import type {
    Portfolio,
    PortfolioPerformance,
    PositionWithReasoning,
} from '@llm-market-bench/database';
import { modelForPortfolioSlot, normalizeModelOwnerId } from '~/config/models';
import { getDbServerClient } from '~/lib/db';
import {
    isActiveOwnerId,
    isAutoresearchPortfolio,
    isSwarmPortfolio,
    isSystemPortfolio,
} from '../lib/config';

export {
    type BenchmarkDataPoint,
    COMPARISON_CACHE_TTL_MS,
    type ComparisonPayload,
    clearComparisonPayloadCache,
    fetchAllActivePortfolioPerformance,
    fetchBenchmarkHistory,
    fetchCachedComparisonData,
    fetchLatestBenchmarkQuote,
    type LiveBenchmarkQuote,
    type PortfolioPerformanceItem,
} from './fetch-comparison';
export {
    type FrontierTheme,
    type FutureForce,
    fetchFrontierThemes,
    fetchFutureForces,
} from './fetch-themes';
export { fetchTrades, TRADE_PAGE_SIZE } from './fetch-trades';

export async function fetchPortfolios(): Promise<
    (Portfolio & { is_active: boolean; is_autoresearch: boolean; is_system: boolean })[]
> {
    const db = getDbServerClient();
    const { data, error } = await db
        .from('portfolios')
        .select('*')
        .order('total_equity', { ascending: false });

    if (error) throw error;

    return data
        .filter((p) => {
            const cohort =
                'cohort' in p && typeof (p as { cohort?: unknown }).cohort === 'string'
                    ? (p as { cohort: string }).cohort
                    : null;
            return !isSwarmPortfolio(p.owner_id, cohort);
        })
        .map((p) => {
            const isSystem = isSystemPortfolio(p.owner_id);
            return {
                ...p,
                is_active: isActiveOwnerId(p.owner_id),
                is_autoresearch: isAutoresearchPortfolio(p.owner_id),
                is_system: isSystem,
            };
        });
}

export async function fetchPortfolioById(
    id: string,
): Promise<Portfolio & { is_autoresearch: boolean }> {
    const db = getDbServerClient();
    const { data, error } = await db.from('portfolios').select('*').eq('id', id).single();

    if (error) throw error;
    return {
        ...data,
        is_autoresearch: isAutoresearchPortfolio(data.owner_id),
    };
}

export interface PortfolioModelEpochSummary {
    model_id: string;
    provider_revision: string | null;
    started_at: string;
    ended_at: string | null;
}

export async function fetchPortfolioModelEpoch(
    portfolioId: string,
): Promise<PortfolioModelEpochSummary | null> {
    const db = getDbServerClient();
    const { data, error } = await db
        .from('portfolio_model_epochs')
        .select('model_id, started_at, ended_at, provider_revision')
        .eq('portfolio_id', portfolioId)
        .order('started_at', { ascending: false })
        .limit(1)
        .maybeSingle();

    if (error) throw error;
    return data ?? null;
}

export async function fetchPortfolioByOwnerId(
    ownerId: string,
): Promise<(Portfolio & { is_autoresearch: boolean }) | null> {
    const db = getDbServerClient();
    const { data, error } = await db
        .from('portfolios')
        .select('*')
        .eq('owner_id', ownerId)
        .maybeSingle();

    if (error) throw error;
    if (!data) return null;
    return {
        ...data,
        is_autoresearch: isAutoresearchPortfolio(data.owner_id),
    };
}

type RawShortTrade = {
    id: string;
    portfolio_id: string;
    ticker: string;
    signal: string;
    quantity: number | null;
    price: number | null;
    realized_pnl: number | null;
    executed_at: string;
};

function coverOpenShortLots(
    lots: Array<{ trade: RawShortTrade; remainingQty: number }>,
    coverQty: number,
): void {
    let coverQtyNeeded = coverQty;
    while (lots.length > 0 && coverQtyNeeded > 0) {
        const oldest = lots[0];
        if (oldest.remainingQty <= coverQtyNeeded) {
            coverQtyNeeded -= oldest.remainingQty;
            lots.shift();
        } else {
            oldest.remainingQty -= coverQtyNeeded;
            coverQtyNeeded = 0;
        }
    }
}

function applyShortLotTrade(
    openLotsByTicker: Map<string, Array<{ trade: RawShortTrade; remainingQty: number }>>,
    trade: RawShortTrade,
): void {
    const ticker = trade.ticker?.toUpperCase();
    if (!ticker) return;
    const sig = trade.signal?.toUpperCase();
    const qty = Number(trade.quantity) || 0;

    if (sig === 'SHORT') {
        if (trade.realized_pnl !== null && trade.realized_pnl !== undefined) return;
        let lots = openLotsByTicker.get(ticker);
        if (!lots) {
            lots = [];
            openLotsByTicker.set(ticker, lots);
        }
        lots.push({ trade, remainingQty: qty });
        return;
    }

    if (sig === 'COVER') {
        const lots = openLotsByTicker.get(ticker);
        if (lots) coverOpenShortLots(lots, qty);
    }
}

function resolveOpenShorts(shortCoverTrades: RawShortTrade[]): RawShortTrade[] {
    const openLotsByTicker = new Map<
        string,
        Array<{ trade: RawShortTrade; remainingQty: number }>
    >();
    for (const trade of shortCoverTrades) {
        applyShortLotTrade(openLotsByTicker, trade);
    }

    const openShorts: RawShortTrade[] = [];
    for (const lots of openLotsByTicker.values()) {
        for (const lot of lots) {
            if (lot.remainingQty > 0) {
                openShorts.push({ ...lot.trade, quantity: lot.remainingQty });
            }
        }
    }
    return openShorts;
}

async function buildShortPositions(
    db: ReturnType<typeof getDbServerClient>,
    openShorts: RawShortTrade[],
): Promise<PositionWithReasoning[]> {
    if (openShorts.length === 0) return [];
    const shortTickers = Array.from(new Set(openShorts.map((s) => s.ticker)));
    const { data: cacheData, error: cacheError } = await db
        .from('market_data_cache')
        .select('ticker, price, fetched_at')
        .in('ticker', shortTickers);

    if (cacheError) throw cacheError;

    const marketMap = new Map<string, { price: number; fetched_at: string }>();
    for (const item of cacheData || []) {
        marketMap.set(item.ticker, {
            price: Number(item.price),
            fetched_at: item.fetched_at,
        });
    }

    return openShorts.map((trade) => {
        const avgCost = Number(trade.price) || 0;
        const marketQuote = marketMap.get(trade.ticker);
        const currentPrice = marketQuote ? marketQuote.price : avgCost;
        const priceFetchedAt = marketQuote?.fetched_at || trade.executed_at;
        const qty = Number(trade.quantity) || 0;

        return {
            position_id: trade.id,
            portfolio_id: trade.portfolio_id,
            owner_id: null,
            ticker: trade.ticker,
            quantity: qty,
            average_cost_basis: avgCost,
            current_price: currentPrice,
            price_fetched_at: priceFetchedAt,
            unrealized_pnl_usd: (avgCost - currentPrice) * qty,
            unrealized_pnl_pct: avgCost > 0 ? ((avgCost - currentPrice) / avgCost) * 100 : 0,
            side: 'SHORT' as const,
        };
    });
}

function buildAllowedModelKeys(ownerId: string | null): Set<string> {
    const keys = new Set<string>();
    if (!ownerId) return keys;
    const normOwner = normalizeModelOwnerId(ownerId);
    if (normOwner) keys.add(normOwner);
    const resolved = modelForPortfolioSlot(ownerId);
    if (resolved) {
        const normResolved = normalizeModelOwnerId(resolved);
        if (normResolved) keys.add(normResolved);
    }
    return keys;
}

async function fetchTickerReasoningMap(
    db: ReturnType<typeof getDbServerClient>,
    allTickers: string[],
    ownerId: string | null,
): Promise<Map<string, string>> {
    const reasoningMap = new Map<string, string>();
    const allowedModelKeys = buildAllowedModelKeys(ownerId);
    if (allTickers.length === 0 || allowedModelKeys.size === 0) return reasoningMap;

    const { data: decisions, error: decError } = await db
        .from('decisions')
        .select('ticker, reasoning, signal, model_name, created_at, trade_id')
        .in('ticker', allTickers)
        .order('created_at', { ascending: false })
        .limit(100);

    if (decError) throw decError;

    for (const d of decisions || []) {
        const decisionModelKey = normalizeModelOwnerId(
            (d as { model_name?: string | null }).model_name,
        );
        if (!decisionModelKey || !allowedModelKeys.has(decisionModelKey)) continue;
        if (!reasoningMap.has(d.ticker)) {
            reasoningMap.set(d.ticker, d.reasoning);
        }
    }
    return reasoningMap;
}

export async function fetchPositions(portfolioId: string): Promise<PositionWithReasoning[]> {
    const db = getDbServerClient();

    const [posRes, tradesRes] = await Promise.all([
        db
            .from('position_pnl')
            .select('*')
            .eq('portfolio_id', portfolioId)
            .order('ticker', { ascending: true }),
        db
            .from('trades')
            .select('*')
            .eq('portfolio_id', portfolioId)
            .in('signal', ['SHORT', 'COVER'])
            .order('executed_at', { ascending: true }),
    ]);

    if (posRes.error) throw posRes.error;
    if (tradesRes.error) throw tradesRes.error;

    const rawPositions = posRes.data || [];
    const openShorts = resolveOpenShorts((tradesRes.data || []) as RawShortTrade[]);
    if (rawPositions.length === 0 && openShorts.length === 0) return [];

    const longPositions: PositionWithReasoning[] = rawPositions.map((pos) => ({
        ...pos,
        side: 'LONG' as const,
    }));
    const shortPositions = await buildShortPositions(db, openShorts);

    const allTickers = Array.from(
        new Set(
            [...longPositions.map((p) => p.ticker), ...shortPositions.map((p) => p.ticker)].filter(
                Boolean,
            ),
        ),
    ) as string[];

    const ownerId = longPositions[0]?.owner_id ?? shortPositions[0]?.owner_id ?? null;
    const reasoningMap = await fetchTickerReasoningMap(db, allTickers, ownerId);
    const combinedPositions = [...longPositions, ...shortPositions].map((pos) => ({
        ...pos,
        reasoning:
            reasoningMap.get(pos.ticker || '') ||
            (pos.side === 'SHORT'
                ? 'Systematic short sector allocation.'
                : 'Reasoning not found in recent signals for this ticker.'),
    }));

    return combinedPositions.sort((a, b) => (a.ticker || '').localeCompare(b.ticker || ''));
}

export async function fetchPerformanceHistory(
    portfolioId: string,
): Promise<PortfolioPerformance[]> {
    const db = getDbServerClient();
    const { data, error } = await db
        .from('portfolio_performance')
        .select('*')
        .eq('portfolio_id', portfolioId)
        .order('date', { ascending: true });

    if (error) throw error;
    return data;
}
