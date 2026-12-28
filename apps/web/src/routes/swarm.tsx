import { createFileRoute } from '@tanstack/react-router';
import { createServerFn } from '@tanstack/react-start';
import { computeActiveStaggerBatch, fetchSwarmDashboard } from '~/features/swarm/api/fetch-swarm';
import { SwarmLabView } from '~/features/swarm/SwarmLabView';
import type {
    SwarmDashboardPayload,
    SwarmLaneFilter,
    SwarmRoleFilter,
} from '~/features/swarm/types';
import { seo } from '~/lib/seo';

interface SwarmSearchParams {
    role: SwarmRoleFilter;
    lane: SwarmLaneFilter;
    owner?: string;
}

const VALID_ROLE_FILTERS = new Set<SwarmRoleFilter>(['all', 'exploratory', 'mirror']);
const VALID_LANE_FILTERS = new Set<SwarmLaneFilter>([
    'all',
    'daily_portfolio',
    'live',
    'predictors',
]);

const getSwarmDashboardFn = createServerFn({ method: 'GET' }).handler(
    async (): Promise<SwarmDashboardPayload> => {
        try {
            return await fetchSwarmDashboard();
        } catch (err) {
            return {
                books: [],
                activeStaggerBatch: computeActiveStaggerBatch(),
                isSchemaReady: true,
                asOf: null,
                errorMessage:
                    err instanceof Error ? err.message : 'Unable to reach archive database.',
            };
        }
    },
);

export const Route = createFileRoute('/swarm')({
    validateSearch: (search: Record<string, unknown>): SwarmSearchParams => {
        const rawRole = typeof search.role === 'string' ? search.role : 'all';
        const role: SwarmRoleFilter = VALID_ROLE_FILTERS.has(rawRole as SwarmRoleFilter)
            ? (rawRole as SwarmRoleFilter)
            : 'all';
        const rawLane = typeof search.lane === 'string' ? search.lane : 'all';
        const lane: SwarmLaneFilter = VALID_LANE_FILTERS.has(rawLane as SwarmLaneFilter)
            ? (rawLane as SwarmLaneFilter)
            : 'all';
        const owner =
            typeof search.owner === 'string' && search.owner.trim().length > 0
                ? search.owner.trim()
                : undefined;
        return owner ? { role, lane, owner } : { role, lane };
    },
    loader: async () => ({
        swarmData: await getSwarmDashboardFn(),
    }),
    head: () => ({
        meta: [
            ...seo({
                title: 'Auto-Go Research Swarm | Benchify Lab',
                description:
                    'Isolated auto-go shadow portfolios, 5-minute live intraday traders, and predictors with staggered 30-day prompt evolution.',
            }),
        ],
    }),
    component: SwarmRouteComponent,
});

function SwarmRouteComponent() {
    const { swarmData } = Route.useLoaderData();
    const { role, lane, owner } = Route.useSearch();
    const navigate = Route.useNavigate();

    return (
        <SwarmLabView
            data={swarmData}
            roleFilter={role}
            laneFilter={lane}
            selectedOwner={owner ?? null}
            onRoleFilterChange={(nextRole) => {
                void navigate({
                    search: (prev) => ({ ...prev, role: nextRole }),
                    replace: true,
                });
            }}
            onLaneFilterChange={(nextLane) => {
                void navigate({
                    search: (prev) => ({ ...prev, lane: nextLane }),
                    replace: true,
                });
            }}
            onSelectOwner={(nextOwner) => {
                void navigate({
                    search: (prev) =>
                        nextOwner
                            ? { ...prev, owner: nextOwner }
                            : { role: prev.role, lane: prev.lane },
                    replace: true,
                });
            }}
        />
    );
}
