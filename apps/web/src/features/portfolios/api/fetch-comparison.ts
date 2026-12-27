import { getDbServerClient } from '~/lib/db';
import { getEasternDate } from '~/utils/date';
import { isActiveOwnerId, isSwarmPortfolio } from '../lib/config';

export interface BenchmarkDataPoint {
    date: string;
    price: number;
}

export interface PortfolioPerformanceItem {
    portfolioId: string;
    ownerId: string;
    performance: { date: string; value: number; totalEquity: number }[];
}

export interface ComparisonPayload {
    portfolios: PortfolioPerformanceItem[];
    startDate: string;
    endDate: string;
    benchmarkData: Record<string, BenchmarkDataPoint[]>;
}

export interface LiveBenchmarkQuote {
    price: number;
    date: string;
}

export const COMPARISON_CACHE_TTL_MS = 4 * 60 * 60 * 1000; // 4 hours

const cachedComparisonPayloads = new Map<string, { data: ComparisonPayload; fetchedAt: number }>();
const inFlightComparisonRequests = new Map<string, Promise<ComparisonPayload>>();

export function clearComparisonPayloadCache(): void {
    cachedComparisonPayloads.clear();
    inFlightComparisonRequests.clear();
}

export async function fetchCachedComparisonData(
    benchmarks: string[],
    maxDays = 36500,
): Promise<ComparisonPayload> {
    const cacheKey = `${[...benchmarks].sort().join(',')}:${maxDays}`;
    const now = Date.now();
    const cached = cachedComparisonPayloads.get(cacheKey);
    if (cached && now - cached.fetchedAt < COMPARISON_CACHE_TTL_MS) {
        return cached.data;
    }

    const existingInFlight = inFlightComparisonRequests.get(cacheKey);
    if (existingInFlight) {
        return existingInFlight;
    }

    const request = (async () => {
        try {
            const { portfolios, startDate, endDate } =
                await fetchAllActivePortfolioPerformance(maxDays);
            const benchmarkData = await fetchBenchmarkHistory(benchmarks, startDate, endDate);
            const payload: ComparisonPayload = { portfolios, startDate, endDate, benchmarkData };
            cachedComparisonPayloads.set(cacheKey, { data: payload, fetchedAt: Date.now() });
            return payload;
        } catch (error) {
            if (cached) {
                return cached.data;
            }
            throw error;
        } finally {
            inFlightComparisonRequests.delete(cacheKey);
        }
    })();

    inFlightComparisonRequests.set(cacheKey, request);
    return request;
}

function resolveEarliestDate(
    performanceMap: Map<string, { date: string; totalEquity: number }[]>,
): Date | null {
    let earliest: Date | null = null;
    for (const [, perf] of performanceMap) {
        if (perf.length > 0) {
            const firstDate = new Date(perf[0].date);
            if (!earliest || firstDate < earliest) {
                earliest = firstDate;
            }
        }
    }
    return earliest;
}

function buildNormalizedSeries(
    portfolio: {
        id: string;
        owner_id: string;
        total_equity: number | null;
        cash_balance: number | null;
    },
    perf: { date: string; totalEquity: number }[],
    effectiveStartDate: Date,
): PortfolioPerformanceItem {
    const filtered = perf.filter((p) => new Date(p.date) >= effectiveStartDate);
    if (filtered.length === 0) {
        const todayStr = new Date().toISOString().split('T')[0];
        const currentEquity = Number(portfolio.total_equity ?? portfolio.cash_balance ?? 10000);
        return {
            portfolioId: portfolio.id,
            ownerId: portfolio.owner_id,
            performance: [{ date: todayStr, value: 0, totalEquity: currentEquity }],
        };
    }

    const firstEquity = filtered[0].totalEquity;
    const normalized = filtered.map((p) => ({
        date: p.date,
        value: firstEquity > 0 ? ((p.totalEquity - firstEquity) / firstEquity) * 100 : 0,
        totalEquity: p.totalEquity,
    }));
    normalized.sort((a, b) => a.date.localeCompare(b.date));

    return {
        portfolioId: portfolio.id,
        ownerId: portfolio.owner_id,
        performance: normalized,
    };
}

export async function fetchAllActivePortfolioPerformance(maxDays: number = 90): Promise<{
    portfolios: PortfolioPerformanceItem[];
    startDate: string;
    endDate: string;
}> {
    const db = getDbServerClient();

    const { data: portfolios, error: portfoliosError } = await db
        .from('portfolios')
        .select('*')
        .order('total_equity', { ascending: false });

    if (portfoliosError) throw portfoliosError;

    const activePortfolios = portfolios.filter((p) => {
        const cohort =
            'cohort' in p && typeof (p as { cohort?: unknown }).cohort === 'string'
                ? (p as { cohort: string }).cohort
                : null;
        return !isSwarmPortfolio(p.owner_id, cohort) && isActiveOwnerId(p.owner_id);
    });
    if (activePortfolios.length === 0) {
        return { portfolios: [], startDate: '', endDate: '' };
    }

    const { data: allPerformance, error: perfError } = await db
        .from('portfolio_performance')
        .select('*')
        .in(
            'portfolio_id',
            activePortfolios.map((p) => p.id),
        )
        .order('date', { ascending: true });

    if (perfError) throw perfError;

    const performanceMap = new Map<string, { date: string; totalEquity: number }[]>();
    for (const p of activePortfolios) {
        performanceMap.set(p.id, []);
    }
    for (const row of allPerformance || []) {
        performanceMap.get(row.portfolio_id)?.push({
            date: row.date,
            totalEquity: Number(row.total_equity),
        });
    }

    const now = new Date();
    const ninetyDaysAgo = new Date(
        Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() - maxDays),
    );
    const earliestStartDate = resolveEarliestDate(performanceMap);
    const effectiveStartDate =
        earliestStartDate && earliestStartDate > ninetyDaysAgo ? earliestStartDate : ninetyDaysAgo;

    const sortedByDate = activePortfolios.map((portfolio) =>
        buildNormalizedSeries(
            portfolio,
            performanceMap.get(portfolio.id) || [],
            effectiveStartDate,
        ),
    );

    const endDate = sortedByDate.reduce((latest, item) => {
        const lastDate = item.performance[item.performance.length - 1]?.date ?? '';
        return lastDate > latest ? lastDate : latest;
    }, '');

    return {
        portfolios: sortedByDate,
        startDate: effectiveStartDate.toISOString().split('T')[0],
        endDate,
    };
}

export async function fetchLatestBenchmarkQuote(
    ticker = 'SPY',
): Promise<LiveBenchmarkQuote | null> {
    try {
        const db = getDbServerClient();
        const { data: cacheRow } = await db
            .from('market_data_cache')
            .select('price, fetched_at')
            .eq('ticker', ticker)
            .maybeSingle();

        if (cacheRow?.price && cacheRow.fetched_at) {
            const price = Number(cacheRow.price);
            const date = getEasternDate(cacheRow.fetched_at);
            if (price > 0 && date) {
                return { price, date };
            }
        }
        return null;
    } catch {
        return null;
    }
}

function upsertBenchmarkRow(
    points: BenchmarkDataPoint[],
    row: { price: number; fetched_at: string },
): void {
    const date = row.fetched_at.split('T')[0];
    const point = { date, price: Number(row.price) };
    const existingIndex = points.findIndex((d) => d.date === date);
    if (existingIndex !== -1) {
        points[existingIndex] = point;
    } else {
        points.push(point);
    }
}

async function fetchBenchmarkPage(
    tickers: string[],
    startDate: string,
    effectiveEndDate: string,
    from: number,
    limit: number,
) {
    const db = getDbServerClient();
    let query = db.from('price_history').select('ticker, price, fetched_at').in('ticker', tickers);

    if (startDate) query = query.gte('fetched_at', startDate);
    if (effectiveEndDate) query = query.lte('fetched_at', effectiveEndDate);

    const { data, error } = await query
        .order('fetched_at', { ascending: true })
        .range(from, from + limit - 1);

    if (error) throw error;
    return data || [];
}

export async function fetchBenchmarkHistory(
    tickers: string[],
    startDate: string,
    endDate: string,
): Promise<Record<string, BenchmarkDataPoint[]>> {
    if (tickers.length === 0) return {};

    const limit = 1000;
    const effectiveEndDate =
        endDate && !endDate.includes('T') ? `${endDate}T23:59:59.999Z` : endDate;

    const result: Record<string, BenchmarkDataPoint[]> = {};
    for (const ticker of tickers) {
        result[ticker] = [];
    }

    const maxPages = 100;
    let from = 0;
    for (let pageIdx = 0; pageIdx < maxPages; pageIdx++) {
        const page = await fetchBenchmarkPage(tickers, startDate, effectiveEndDate, from, limit);
        if (page.length === 0) break;

        for (const row of page) {
            const bucket = result[row.ticker];
            if (bucket) upsertBenchmarkRow(bucket, row);
        }

        if (page.length < limit) break;
        from += limit;
    }

    return result;
}
