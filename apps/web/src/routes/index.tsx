import { resolveAtmospherePhase } from '@llm-market-bench/ui-design-system';
import { createFileRoute } from '@tanstack/react-router';
import { createServerFn, useServerFn } from '@tanstack/react-start';
import { fetchDailyLedgerSeals } from '~/features/audits/api/fetch-daily-seals';
import { fetchLeaderboardPage } from '~/features/leaderboard/api/fetch-leaderboard';
import { fetchTrustAudits } from '~/features/leaderboard/api/fetch-trust-audits';
import { LEADERBOARD_PAGE_SIZE } from '~/features/leaderboard/lib/constants';
import { LeaderboardPage } from '~/features/leaderboard/pages/LeaderboardPage';
import { fetchCachedComparisonData } from '~/features/portfolios/api/fetch-portfolios';
import { BENCHMARK_OPTIONS } from '~/features/portfolios/components/BenchmarkSelector';
import { seo } from '~/lib/seo';

const getAuditedStrategiesData = createServerFn({ method: 'GET' }).handler(async () => {
    const [initialData, initialAtmosphere, trustAudits, seals] = await Promise.all([
        fetchLeaderboardPage({
            timeWindowDays: 30,
            category: 'all',
            page: 1,
            pageSize: LEADERBOARD_PAGE_SIZE,
        }),
        Promise.resolve(resolveAtmospherePhase(new Date(), 'market-et')),
        fetchTrustAudits(),
        fetchDailyLedgerSeals().catch(() => []),
    ]);
    return {
        initialData,
        initialAtmosphere,
        trustAudits,
        latestSeal: seals[0] ?? null,
    };
});

// The chart rides in the same loader as the table so the first paint carries
// both halves of the page; the payload is the 4-hour-cached comparison precompute.
const getComparisonData = createServerFn({ method: 'GET' }).handler(async () => {
    const benchmarks = BENCHMARK_OPTIONS.map((opt) => opt.ticker);
    return fetchCachedComparisonData(benchmarks, 36500);
});

export const Route = createFileRoute('/')({
    loader: async () => {
        const [board, comparisonData] = await Promise.all([
            getAuditedStrategiesData(),
            getComparisonData(),
        ]);
        return { ...board, comparisonData };
    },
    head: () => ({
        meta: [
            ...seo({
                title: 'Benchify — Audited live trading strategies',
                description:
                    'Live AI and systematic trading portfolios benchmarked against SPY with full trade ledgers, Alpaca paper-order receipts, and postmortem audits.',
            }),
        ],
    }),
    component: RouteComponent,
});

function RouteComponent() {
    const { initialData, initialAtmosphere, comparisonData, trustAudits, latestSeal } =
        Route.useLoaderData();
    const getComparisonDataFn = useServerFn(getComparisonData);

    return (
        <LeaderboardPage
            initialData={initialData}
            initialAtmosphere={initialAtmosphere}
            initialComparisonData={comparisonData}
            initialTrustAudits={trustAudits}
            initialLatestSeal={latestSeal}
            comparisonFetchFn={() => getComparisonDataFn()}
        />
    );
}
