import { usePostHog } from '@posthog/react';
import { createFileRoute, useRouter, useRouterState } from '@tanstack/react-router';
import { createServerFn } from '@tanstack/react-start';
import {
    fetchLatestMarketBarometer,
    fetchLatestMarketFeeling,
} from '~/features/home/api/fetch-barometer';
import {
    buildAgentState,
    deriveTradeWindow,
    fetchLatestIntradayBars,
    fetchLiveTraderChartTrades,
    type IntradayPayload,
    isRegularMarketHours,
    type LiveTraderAsset,
    type MarketFeelingRecord,
} from '~/features/home/api/fetch-intraday-tape';
import {
    fetchLiveTraderLedgerPage,
    type LiveTraderLedgerFilter,
    type LiveTraderLedgerFilterParam,
    ledgerFilterToParam,
    normalizeLedgerFilter,
    normalizeLedgerPage,
} from '~/features/home/api/fetch-live-trader-ledger';
import { useWindowFocusRefresh } from '~/features/home/hooks/useWindowFocusRefresh';
import type { HomePageData } from '~/features/home/pages/HomePage';
import { HomePage } from '~/features/home/pages/HomePage';
import { seo } from '~/lib/seo';
import { formatEasternTime } from '~/utils/date';

/**
 * The Live Trader desk: the benchmark dashboard that used to be the homepage.
 * It now lives in the Lab directory under `/live-trader` so `/` can lead with
 * the recipe product.
 */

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
    filter?: LiveTraderLedgerFilterParam;
}

export interface LiveTraderSearch {
    asset?: 'spy' | 'btc';
    page?: number;
    filter?: LiveTraderLedgerFilterParam;
}

export const LIVE_TRADER_ROUTE_ID = '/live-trader';

/**
 * Focus refresh should only refetch the live-trader loader. Invalidating the
 * whole router would also re-run the root beforeLoad (auth RPC) and enable
 * unrelated route work during mobile app switches.
 */
export function invalidateLiveTraderRoute(router: {
    invalidate: (opts?: { filter?: (match: { routeId: string }) => boolean }) => unknown;
}): unknown {
    return router.invalidate({
        filter: (match) => match.routeId === LIVE_TRADER_ROUTE_ID,
    });
}

export function validateLiveTraderSearch(search: Record<string, unknown>): LiveTraderSearch {
    const raw = typeof search.asset === 'string' ? search.asset.toLowerCase() : undefined;
    const page = normalizeLedgerPage(search.page);
    const rawFilter = typeof search.filter === 'string' ? search.filter.toLowerCase() : '';
    const filter: LiveTraderLedgerFilterParam | undefined =
        rawFilter === 'auto' || rawFilter === 'jev' || rawFilter === 'exits'
            ? rawFilter
            : undefined;
    return {
        ...(raw === 'btc'
            ? { asset: 'btc' as const }
            : raw === 'spy'
              ? { asset: 'spy' as const }
              : {}),
        ...(page > 1 ? { page } : {}),
        ...(filter ? { filter } : {}),
    };
}

const getLiveTraderData = createServerFn({ method: 'GET' })
    .validator((input: LiveTraderLoaderInput | undefined) => ({
        asset: input?.asset === 'btc' ? ('btc' as const) : ('spy' as const),
        page: normalizeLedgerPage(input?.page),
        filter: normalizeLedgerFilter(input?.filter),
    }))
    .handler(async ({ data }): Promise<HomePageData> => {
        const spyFilter: LiveTraderLedgerFilter = data.filter === 'Jev' ? 'all' : data.filter;
        const spyLedgerPromise = fetchLiveTraderLedgerPage(
            'spy',
            data.asset === 'spy' ? data.page : 1,
            spyFilter,
        );
        const btcLedgerPromise = fetchLiveTraderLedgerPage(
            'btc',
            data.asset === 'btc' ? data.page : 1,
            data.filter,
        );
        const [marketFeeling, btcFeeling, barometer] = await Promise.all([
            fetchLatestMarketFeeling('SPY', 'live-spy-trader'),
            fetchLatestMarketFeeling('BTC/USD', 'live-btc-trader'),
            fetchLatestMarketBarometer(),
        ]);

        const isMarketOpen = isRegularMarketHours();
        const tradesPayload = (marketFeeling?.trades_summary as IntradayPayload | null) ?? null;
        const btcPayload = (btcFeeling?.trades_summary as IntradayPayload | null) ?? null;
        const [bars, btcBars] = await Promise.all([
            fetchLatestIntradayBars(marketFeeling, 'SPY'),
            fetchLatestIntradayBars(btcFeeling, 'BTC/USD'),
        ]);
        const [trades, btcTrades, spyLedger, btcLedger] = await Promise.all([
            fetchLiveTraderChartTrades('SPY', deriveTradeWindow(bars) ?? undefined),
            fetchLiveTraderChartTrades('BTC/USD', deriveTradeWindow(btcBars) ?? undefined),
            spyLedgerPromise,
            btcLedgerPromise,
        ]);

        return {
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
            ledgers: {
                spy: spyLedger,
                btc: btcLedger,
            },
        };
    });

export const Route = createFileRoute('/live-trader')({
    validateSearch: validateLiveTraderSearch,
    loaderDeps: ({ search: { asset, page, filter } }): LiveTraderLoaderInput => {
        const pageNumber = normalizeLedgerPage(page);
        return {
            page: pageNumber,
            ...(filter ? { filter } : {}),
            ...(pageNumber > 1 ? { asset: asset ?? 'spy' } : {}),
        };
    },
    loader: async ({ deps }) => await getLiveTraderData({ data: deps }),
    head: () => ({
        meta: [
            ...seo({
                title: 'Live Trader Desk: SPY & 24/7 BTC agent tape | Benchify',
                description:
                    'Autonomous SPY and 24/7 BTC live traders (auto + Jev) with intraday tape, thought trace, and independent execution receipts.',
            }),
        ],
    }),
    component: RouteComponent,
});

export function RouteComponent() {
    const data = Route.useLoaderData();
    const search = Route.useSearch();
    const router = useRouter();
    const navigate = Route.useNavigate();
    const posthog = usePostHog();
    const isNavigating = useRouterState({ select: (state) => state.isLoading });

    const activeTicker: LiveTraderAsset = search.asset === 'btc' ? 'BTC/USD' : 'SPY';

    const handleTickerChange = (next: LiveTraderAsset) => {
        navigate({
            search: (prev) => ({
                ...prev,
                asset: next === 'BTC/USD' ? 'btc' : 'spy',
                page: undefined,
                ...(next === 'SPY' && prev.filter === 'jev' ? { filter: undefined } : {}),
            }),
            replace: true,
            resetScroll: false,
        });
    };

    const handleLedgerPageChange = (page: number) => {
        navigate({
            search: (prev) => ({ ...prev, page: page > 1 ? page : undefined }),
            resetScroll: false,
        });
    };

    const handleLedgerFilterChange = (next: LiveTraderLedgerFilter) => {
        const param = ledgerFilterToParam(next);
        navigate({
            search: (prev) => ({
                ...prev,
                page: undefined,
                filter: param,
            }),
            resetScroll: false,
        });
    };

    useWindowFocusRefresh({
        onRefresh: () => {
            invalidateLiveTraderRoute(router);
        },
        posthog,
        path: LIVE_TRADER_ROUTE_ID,
    });

    return (
        <HomePage
            data={{
                ...data,
                activeTicker,
            }}
            onTickerChange={handleTickerChange}
            onLedgerPageChange={handleLedgerPageChange}
            onLedgerFilterChange={handleLedgerFilterChange}
            isNavigating={isNavigating}
        />
    );
}
