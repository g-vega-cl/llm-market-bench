import { resolveAtmospherePhase } from '@llm-market-bench/ui-design-system';
import { createFileRoute } from '@tanstack/react-router';
import { createServerFn } from '@tanstack/react-start';
import { fetchDailyLedgerSeals } from '~/features/audits/api/fetch-daily-seals';
import { fetchArenaPayload } from '~/features/leaderboard/api/fetch-arena-data';
import { fetchHomepageHeaderStats } from '~/features/leaderboard/api/fetch-homepage-header-stats';
import { fetchLeaderboardPage } from '~/features/leaderboard/api/fetch-leaderboard';
import { fetchTrustAudits } from '~/features/leaderboard/api/fetch-trust-audits';
import { LeaderboardPage } from '~/features/leaderboard/pages/LeaderboardPage';
import { fetchCachedComparisonData } from '~/features/portfolios/api/fetch-portfolios';
import { BENCHMARK_OPTIONS } from '~/features/portfolios/components/BenchmarkSelector';
import { seo } from '~/lib/seo';

const getHomepageData = createServerFn({ method: 'GET' }).handler(async () => {
    const benchmarks = BENCHMARK_OPTIONS.map((opt) => opt.ticker);
    const [initialData, initialAtmosphere, trustAudits, seals, comparisonData, headerStats] =
        await Promise.all([
            fetchLeaderboardPage({
                timeWindowDays: 90,
                category: 'all',
                page: 1,
                pageSize: 50,
            }),
            Promise.resolve(resolveAtmospherePhase(new Date(), 'market-et')),
            fetchTrustAudits(),
            fetchDailyLedgerSeals().catch(() => []),
            fetchCachedComparisonData(benchmarks, 36500),
            fetchHomepageHeaderStats(),
        ]);

    const arenaPayload = await fetchArenaPayload({
        comparison: comparisonData,
        trustAudits,
    });

    return {
        initialData,
        initialAtmosphere,
        trustAudits,
        latestSeal: seals[0] ?? null,
        comparisonData,
        arenaPayload,
        headerStats,
    };
});

export const Route = createFileRoute('/')({
    loader: async () => getHomepageData(),
    head: () => ({
        meta: [
            ...seo({
                title: 'Benchify — Live LLM Market Benchmarking',
                description:
                    'Watch frontier LLMs and systematic portfolios compete vs SPY on live Alpaca paper accounts with Base and Bitcoin OTS receipts and sequential significance audits.',
            }),
        ],
    }),
    component: RouteComponent,
});

function RouteComponent() {
    const {
        initialData,
        initialAtmosphere,
        comparisonData,
        trustAudits,
        latestSeal,
        arenaPayload,
        headerStats,
    } = Route.useLoaderData();

    return (
        <LeaderboardPage
            initialData={initialData}
            initialAtmosphere={initialAtmosphere}
            initialComparisonData={comparisonData}
            initialTrustAudits={trustAudits}
            initialLatestSeal={latestSeal}
            initialArenaPayload={arenaPayload}
            initialHeaderStats={headerStats}
        />
    );
}
