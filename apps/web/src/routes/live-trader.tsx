import { usePostHog } from '@posthog/react';
import { createFileRoute, useRouter } from '@tanstack/react-router';
import { createServerFn } from '@tanstack/react-start';
import {
    fetchLatestMarketBarometer,
    fetchLatestMarketFeeling,
} from '~/features/home/api/fetch-barometer';
import {
    buildAgentState,
    deriveTradeWindow,
    fetchLatestIntradayBars,
    fetchTodayLiveTraderTrades,
    type IntradayPayload,
    isRegularMarketHours,
    type LiveTraderAsset,
    type MarketFeelingRecord,
} from '~/features/home/api/fetch-intraday-tape';
import { fetchLiveTraderLedgerPage } from '~/features/home/api/fetch-live-trader-ledger';
import { normalizeLedgerPage } from '~/features/home/api/ledger-page';
import { useWindowFocusRefresh } from '~/features/home/hooks/useWindowFocusRefresh';
import type { HomePageData } from '~/features/home/pages/HomePage';
import { HomePage } from '~/features/home/pages/HomePage';
import {
    type BenchmarkDataPoint,
    fetchAllActivePortfolioPerformance,
    fetchBenchmarkHistory,
    fetchLatestBenchmarkQuote,
    type LiveBenchmarkQuote,
    type PortfolioPerformanceItem,
} from '~/features/portfolios/api/fetch-portfolios';
import { isAutoresearchPortfolio, isSystemPortfolio } from '~/features/portfolios/lib/config';
import { seo } from '~/lib/seo';
import { formatEasternTime, getEasternDate } from '~/utils/date';

/**
 * The Live Trader desk: the benchmark dashboard that used to be the homepage.
 * It now lives in the Lab directory under `/live-trader` so `/` can lead with
 * the recipe product.
 */

function mapPortfolioPerformance(p: PortfolioPerformanceItem): HomePageData['portfolios'][number] {
    let todayPct = 0;
    let weekPct = 0;
    let totalEquity = 0;

    if (p.performance.length > 0) {
        const len = p.performance.length;
        const last = p.performance[len - 1].totalEquity;
        const prev = len >= 2 ? p.performance[len - 2].totalEquity : last;
        const first = p.performance[0].totalEquity;

        totalEquity = last;
        todayPct = prev > 0 ? ((last - prev) / prev) * 100 : 0;
        weekPct = first > 0 ? ((last - first) / first) * 100 : 0;
    }

    const cleanName = p.ownerId.split('/').pop() || p.ownerId;
    const displayName = cleanName.replace(/-/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());

    return {
        name: displayName,
        todayPct: Number(todayPct.toFixed(2)),
        weekPct: Number(weekPct.toFixed(2)),
        totalEquity,
        isActive: true,
        isAutoResearch: isAutoresearchPortfolio(p.ownerId),
        isSystem: isSystemPortfolio(p.ownerId),
    };
}

/** Overlay a live intraday quote onto the daily benchmark series, when it is newer. */
export function mergeLatestBenchmarkQuote(
    points: BenchmarkDataPoint[],
    latestQuote?: { price: number; date: string } | null,
    isMarketOpen = false,
): BenchmarkDataPoint[] {
    if (!latestQuote || latestQuote.price <= 0 || !latestQuote.date) {
        return points;
    }

    const sortedExisting = [...points].sort((a, b) => a.date.localeCompare(b.date));
    const lastExistingDate =
        sortedExisting.length > 0 ? sortedExisting[sortedExisting.length - 1].date : '';

    const merged = [...points];
    const existingIdx = merged.findIndex((p) => p.date === latestQuote.date);

    if (!lastExistingDate || latestQuote.date > lastExistingDate) {
        if (existingIdx !== -1) {
            merged[existingIdx] = { date: latestQuote.date, price: latestQuote.price };
        } else {
            merged.push({ date: latestQuote.date, price: latestQuote.price });
        }
    } else if (latestQuote.date === lastExistingDate && isMarketOpen && existingIdx !== -1) {
        merged[existingIdx] = { date: latestQuote.date, price: latestQuote.price };
    }

    return merged;
}

/** Today/week benchmark moves, computed from the merged daily series. */
export function calculateBenchmarkMoves(
    benchmarkData: BenchmarkDataPoint[],
    latestQuote?: { price: number; date: string } | null,
    isMarketOpen = false,
): {
    todayPct: number;
    weekPct: number;
} {
    const points = mergeLatestBenchmarkQuote(benchmarkData, latestQuote, isMarketOpen);
    if (points.length < 2) {
        return { todayPct: 0, weekPct: 0 };
    }
    const sortedBench = points.sort((a, b) => a.date.localeCompare(b.date));
    const last = sortedBench[sortedBench.length - 1].price;
    const prev = sortedBench[sortedBench.length - 2].price;
    const first = sortedBench[0].price;

    const benchToday = prev > 0 ? ((last - prev) / prev) * 100 : 0;
    const benchWeek = first > 0 ? ((last - first) / first) * 100 : 0;

    return {
        todayPct: Number(benchToday.toFixed(2)),
        weekPct: Number(benchWeek.toFixed(2)),
    };
}

function buildFeelingSummary(feeling: MarketFeelingRecord | null, payload: IntradayPayload | null) {
    return {
        sentiment: feeling?.market_direction || 'NEUTRAL',
        summary: feeling?.why_explanation || 'No market feeling available.',
        sentimentLabel: feeling?.sentiment_label || 'Analyzing...',
        sentimentEmoji: '',
        confidence: feeling?.confidence_score ?? 50,
        primaryConcern: feeling?.primary_concern || undefined,
        secondaryConcern: feeling?.secondary_concern || undefined,
        modelUsed: feeling?.model_used || undefined,
        lastAnalyzed: feeling?.created_at ? formatEasternTime(feeling.created_at) : undefined,
        buyCount: payload?.buys,
        sellCount: payload?.sells,
    };
}

interface LiveTraderLoaderInput {
    asset?: 'spy' | 'btc';
    page?: number;
}

export interface LiveTraderSearch {
    asset?: 'spy' | 'btc';
    page?: number;
}

export function validateLiveTraderSearch(search: Record<string, unknown>): LiveTraderSearch {
    const raw = typeof search.asset === 'string' ? search.asset.toLowerCase() : undefined;
    const page = normalizeLedgerPage(search.page);
    return {
        ...(raw === 'btc'
            ? { asset: 'btc' as const }
            : raw === 'spy'
              ? { asset: 'spy' as const }
              : {}),
        ...(page > 1 ? { page } : {}),
    };
}

const getLiveTraderData = createServerFn({ method: 'GET' })
    .validator((input: LiveTraderLoaderInput | undefined) => ({
        asset: input?.asset === 'btc' ? ('btc' as const) : ('spy' as const),
        page: normalizeLedgerPage(input?.page),
    }))
    .handler(async ({ data }): Promise<HomePageData> => {
        const ledgerPromise = fetchLiveTraderLedgerPage(data.asset, data.page);
        const [marketFeeling, btcFeeling, portfoliosData, barometer] = await Promise.all([
            fetchLatestMarketFeeling('SPY', 'live-spy-trader'),
            fetchLatestMarketFeeling('BTC/USD', 'live-btc-trader'),
            fetchAllActivePortfolioPerformance(7),
            fetchLatestMarketBarometer(),
        ]);

        const isMarketOpen = isRegularMarketHours();
        const tradesPayload = (marketFeeling?.trades_summary as IntradayPayload | null) ?? null;
        const btcPayload = (btcFeeling?.trades_summary as IntradayPayload | null) ?? null;
        const [bars, btcBars, benchmarkRecord] = await Promise.all([
            fetchLatestIntradayBars(marketFeeling, 'SPY'),
            fetchLatestIntradayBars(btcFeeling, 'BTC/USD'),
            fetchBenchmarkHistory(['SPY'], portfoliosData.startDate, portfoliosData.endDate),
        ]);
        const [trades, btcTrades, ledger] = await Promise.all([
            fetchTodayLiveTraderTrades('live-spy-trader', deriveTradeWindow(bars) ?? undefined),
            fetchTodayLiveTraderTrades('live-btc-trader', deriveTradeWindow(btcBars) ?? undefined),
            ledgerPromise,
        ]);
        const benchmarkData = benchmarkRecord.SPY || [];

        const todayET = getEasternDate();
        let latestQuote: LiveBenchmarkQuote | null = null;

        if (bars.length > 0) {
            const lastBar = bars[bars.length - 1];
            const barDate = getEasternDate(lastBar.time);
            // Only accept a bar as a live quote if it was emitted today (ET).
            if (lastBar.close > 0 && barDate === todayET) {
                latestQuote = { price: lastBar.close, date: barDate };
            }
        }

        if (!latestQuote) {
            const cacheQuote = await fetchLatestBenchmarkQuote('SPY');
            if (cacheQuote && cacheQuote.date === todayET) {
                latestQuote = cacheQuote;
            }
        }

        const portfoliosList = portfoliosData.portfolios
            .filter((p) => !isSystemPortfolio(p.ownerId))
            .map(mapPortfolioPerformance);

        return {
            portfolios: portfoliosList,
            benchmark: calculateBenchmarkMoves(benchmarkData, latestQuote, isMarketOpen),
            bars,
            trades,
            agentState: buildAgentState(marketFeeling, tradesPayload),
            btc: {
                bars: btcBars,
                trades: btcTrades,
                agentState: buildAgentState(btcFeeling, btcPayload),
                isMarketOpen: true,
            },
            isMarketOpen,
            feeling: buildFeelingSummary(marketFeeling, tradesPayload),
            barometer,
            ledger,
        };
    });

export const Route = createFileRoute('/live-trader')({
    validateSearch: validateLiveTraderSearch,
    loaderDeps: ({ search: { asset, page } }) => ({
        asset: asset ?? 'spy',
        page: page ?? 1,
    }),
    loader: async ({ deps }) => await getLiveTraderData({ data: deps }),
    head: () => ({
        meta: [
            ...seo({
                title: 'Live Trader Desk: SPY & 24/7 BTC agent tape | Benchify',
                description:
                    'Autonomous SPY and 24/7 BTC live traders (auto-go + Jev), active agent portfolios, and S&P 500 benchmark.',
            }),
        ],
    }),
    component: RouteComponent,
});

export function RouteComponent() {
    const data = Route.useLoaderData();
    const search = Route.useSearch();
    const context = Route.useRouteContext();
    const router = useRouter();
    const navigate = Route.useNavigate();
    const posthog = usePostHog();

    const activeTicker: LiveTraderAsset = search.asset === 'btc' ? 'BTC/USD' : 'SPY';

    const handleTickerChange = (next: LiveTraderAsset) => {
        navigate({
            search: (prev) => ({
                ...prev,
                asset: next === 'BTC/USD' ? 'btc' : 'spy',
                page: undefined,
            }),
            replace: true,
        });
    };

    const handleLedgerPageChange = (page: number) => {
        navigate({
            search: (prev) => ({ ...prev, page: page > 1 ? page : undefined }),
        });
    };

    useWindowFocusRefresh({
        onRefresh: () => {
            router.invalidate();
        },
        posthog,
    });

    return (
        <HomePage
            data={{
                ...data,
                activeTicker,
                currentUser: context?.user ?? null,
            }}
            onTickerChange={handleTickerChange}
            onLedgerPageChange={handleLedgerPageChange}
        />
    );
}
