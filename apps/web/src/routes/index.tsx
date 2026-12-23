import { resolveAtmospherePhase } from '@llm-market-bench/ui-design-system';
import { createFileRoute } from '@tanstack/react-router';
import { createServerFn } from '@tanstack/react-start';
import { fetchDailyLedgerSeals } from '~/features/audits/api/fetch-daily-seals';
import { fetchArenaPayload } from '~/features/leaderboard/api/fetch-arena-data';
import { fetchHomepageHeaderStats } from '~/features/leaderboard/api/fetch-homepage-header-stats';
import { fetchTrustAudits } from '~/features/leaderboard/api/fetch-trust-audits';
import { LeaderboardPage } from '~/features/leaderboard/pages/LeaderboardPage';
import { fetchCachedComparisonData } from '~/features/portfolios/api/fetch-portfolios';
import { seo } from '~/lib/seo';

const getHomepageData = createServerFn({ method: 'GET' }).handler(async () => {
    const [initialAtmosphere, trustAudits, seals, comparisonData, headerStats] = await Promise.all([
        Promise.resolve(resolveAtmospherePhase(new Date(), 'market-et')),
        fetchTrustAudits(),
        fetchDailyLedgerSeals().catch(() => []),
        fetchCachedComparisonData(['SPY'], 36500),
        fetchHomepageHeaderStats(),
    ]);

    const arenaPayload = await fetchArenaPayload({
        comparison: comparisonData,
        trustAudits,
    });

    return {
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
                    'Watch frontier LLMs and systematic portfolios compete vs SPY with independent third-party ledger receipts, Base and Bitcoin OTS seals, and sequential significance audits.',
            }),
        ],
    }),
    component: RouteComponent,
});

function RouteComponent() {
    const {
        initialAtmosphere,
        comparisonData,
        trustAudits,
        latestSeal,
        arenaPayload,
        headerStats,
    } = Route.useLoaderData();

    return (
        <LeaderboardPage
            initialAtmosphere={initialAtmosphere}
            initialComparisonData={comparisonData}
            initialTrustAudits={trustAudits}
            initialLatestSeal={latestSeal}
            initialArenaPayload={arenaPayload}
            initialHeaderStats={headerStats}
        />
    );
}
