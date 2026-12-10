import { resolveAtmospherePhase } from '@llm-market-bench/ui-design-system';
import { createFileRoute } from '@tanstack/react-router';
import { createServerFn, useServerFn } from '@tanstack/react-start';
import { fetchLeaderboardPage } from '~/features/leaderboard/api/fetch-leaderboard';
import { LEADERBOARD_PAGE_SIZE } from '~/features/leaderboard/components/LeaderboardTable';
import { LeaderboardPage } from '~/features/leaderboard/pages/LeaderboardPage';
import {
    type ComparisonPayload,
    fetchCachedComparisonData,
} from '~/features/portfolios/api/fetch-portfolios';
import { BENCHMARK_OPTIONS } from '~/features/portfolios/components/BenchmarkSelector';
import { seo } from '~/lib/seo';

const getLeaderboardData = createServerFn({ method: 'GET' }).handler(async () => {
    const [initialData, initialAtmosphere] = await Promise.all([
        fetchLeaderboardPage({
            timeWindowDays: 30,
            category: 'all',
            sortBy: 'return_pct',
            sortDir: 'desc',
            page: 1,
            pageSize: LEADERBOARD_PAGE_SIZE,
        }),
        Promise.resolve(resolveAtmospherePhase(new Date(), 'market-et')),
    ]);
    return { initialData, initialAtmosphere };
});

// The chart rides in the same loader as the table so the first paint carries
// both halves of the page; the payload is the 4-hour-cached comparison precompute.
const getComparisonData = createServerFn({ method: 'GET' }).handler(async () => {
    const benchmarks = BENCHMARK_OPTIONS.map((opt) => opt.ticker);
    return fetchCachedComparisonData(benchmarks, 36500);
});

export const Route = createFileRoute('/leaderboard/')({
    loader: async () => {
        const [board, comparisonData] = await Promise.all([
            getLeaderboardData(),
            getComparisonData(),
        ]);
        return { ...board, comparisonData } as {
            initialData: Awaited<ReturnType<typeof fetchLeaderboardPage>>;
            initialAtmosphere: Awaited<ReturnType<typeof resolveAtmospherePhase>>;
            comparisonData: ComparisonPayload;
        };
    },
    head: () => ({
        meta: [
            ...seo({
                title: 'Published bot leaderboard | Benchify',
                description:
                    'Every public bot ranked on window return, win rate and realized P&L, with normalized equity curves against a market benchmark.',
            }),
        ],
    }),
    component: RouteComponent,
});

function RouteComponent() {
    const { initialData, initialAtmosphere, comparisonData } = Route.useLoaderData();
    const getComparisonDataFn = useServerFn(getComparisonData);

    return (
        <LeaderboardPage
            initialData={initialData}
            initialAtmosphere={initialAtmosphere}
            initialComparisonData={comparisonData}
            comparisonFetchFn={() => getComparisonDataFn()}
        />
    );
}
