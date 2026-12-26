import { createFileRoute } from '@tanstack/react-router';
import { createServerFn } from '@tanstack/react-start';
import { fetchDailyLedgerSeals } from '~/features/audits/api/fetch-daily-seals';
import { isRegularMarketHours } from '~/features/home/api/fetch-intraday-tape';
import { fetchArenaPayload } from '~/features/leaderboard/api/fetch-arena-data';
import { fetchHomepageHeaderStats } from '~/features/leaderboard/api/fetch-homepage-header-stats';
import { fetchTrustAudits } from '~/features/leaderboard/api/fetch-trust-audits';
import { LeaderboardPage } from '~/features/leaderboard/pages/LeaderboardPage';
import {
    fetchCachedComparisonData,
    fetchLatestBenchmarkQuote,
} from '~/features/portfolios/api/fetch-portfolios';
import { calculateBenchmarkMoves } from '~/features/portfolios/lib/benchmark-moves';
import { seo } from '~/lib/seo';
import { getEasternDate } from '~/utils/date';

const getHomepageData = createServerFn({ method: 'GET' }).handler(async () => {
    const [trustAudits, seals, comparisonData, headerStats, latestQuote] = await Promise.all([
        fetchTrustAudits(),
        fetchDailyLedgerSeals().catch(() => []),
        fetchCachedComparisonData(['SPY'], 36500),
        fetchHomepageHeaderStats(),
        fetchLatestBenchmarkQuote('SPY'),
    ]);

    const arenaPayload = await fetchArenaPayload({
        comparison: comparisonData,
        trustAudits,
    });

    const todayET = getEasternDate();
    const spyQuote = latestQuote && latestQuote.date === todayET ? latestQuote : null;
    const benchmark = calculateBenchmarkMoves(
        comparisonData?.benchmarkData?.SPY ?? [],
        spyQuote,
        isRegularMarketHours(),
    );

    return {
        trustAudits,
        latestSeal: seals[0] ?? null,
        comparisonData,
        arenaPayload,
        headerStats,
        benchmark,
    };
});

export const Route = createFileRoute('/')({
    loader: async () => getHomepageData(),
    head: () => ({
        meta: [
            ...seo({
                title: 'Benchify: Live LLM Market Benchmarking',
                description:
                    'Watch frontier LLMs and systematic portfolios compete vs SPY with independent third-party ledger receipts, Base and Bitcoin OTS seals, and sequential significance audits.',
            }),
        ],
    }),
    component: RouteComponent,
});

function RouteComponent() {
    const { comparisonData, trustAudits, latestSeal, arenaPayload, headerStats, benchmark } =
        Route.useLoaderData();

    return (
        <LeaderboardPage
            initialComparisonData={comparisonData}
            initialTrustAudits={trustAudits}
            initialLatestSeal={latestSeal}
            initialArenaPayload={arenaPayload}
            initialHeaderStats={headerStats}
            initialBenchmark={benchmark}
        />
    );
}
