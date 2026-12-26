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
    fetchLiveTraderChartTrades,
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
        const [trades, btcTrades, ledger] = await Promise.all([
            fetchLiveTraderChartTrades('SPY', deriveTradeWindow(bars) ?? undefined),
            fetchLiveTraderChartTrades('BTC/USD', deriveTradeWindow(btcBars) ?? undefined),
            ledgerPromise,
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
                    'Autonomous SPY and 24/7 BTC live traders (auto-go + Jev) with intraday tape, thought trace, and independent execution receipts.',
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
            }}
            onTickerChange={handleTickerChange}
            onLedgerPageChange={handleLedgerPageChange}
        />
    );
}
