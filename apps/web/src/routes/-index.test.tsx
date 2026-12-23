import { beforeEach, describe, expect, it, vi } from 'vitest';

const trustAudits = {
    p1: { portfolio_id: 'p1' },
    p2: { portfolio_id: 'p2' },
};

const fetchTrustAudits = vi.fn().mockResolvedValue(trustAudits);
const fetchArenaPayload = vi.fn().mockResolvedValue({
    sessions: [],
    dailyTop5: {},
    excessSeries: {},
    trades: [],
    portfolios: {},
});

const fetchCachedComparisonData = vi.fn(async (_tickers: string[], _maxDays: number) => undefined);
const fetchLeaderboardPage = vi.fn(async () => ({ rows: [], totalCount: 0 }));

vi.mock('~/features/leaderboard/api/fetch-trust-audits', () => ({
    fetchTrustAudits: () => fetchTrustAudits(),
}));
vi.mock('~/features/leaderboard/api/fetch-arena-data', () => ({
    fetchArenaPayload: (args: unknown) => fetchArenaPayload(args),
}));
vi.mock('~/features/leaderboard/api/fetch-leaderboard', () => ({
    fetchLeaderboardPage: () => fetchLeaderboardPage(),
}));
vi.mock('~/features/audits/api/fetch-daily-seals', () => ({
    fetchDailyLedgerSeals: vi.fn(async () => []),
}));
vi.mock('~/features/portfolios/api/fetch-portfolios', () => ({
    fetchCachedComparisonData: (tickers: string[], maxDays: number) =>
        fetchCachedComparisonData(tickers, maxDays),
}));
vi.mock('~/features/portfolios/components/BenchmarkSelector', () => ({
    BENCHMARK_OPTIONS: [{ ticker: 'SPY' }, { ticker: 'QQQ' }, { ticker: 'DIA' }],
}));
vi.mock('@llm-market-bench/ui-design-system', () => ({
    resolveAtmospherePhase: () => 'day',
}));
vi.mock('~/lib/seo', () => ({
    seo: (args: { description?: string }) => [
        { name: 'description', content: args.description ?? '' },
    ],
}));
vi.mock('~/features/leaderboard/pages/LeaderboardPage', () => ({
    LeaderboardPage: () => null,
}));
vi.mock('@tanstack/react-router', () => ({
    createFileRoute: () => (config: Record<string, unknown>) => ({
        ...config,
        useLoaderData: vi.fn(),
    }),
}));
vi.mock('@tanstack/react-start', () => {
    const builder = {
        handler: (fn: () => unknown) => fn,
    };
    return { createServerFn: () => builder };
});

describe('/ route loader', () => {
    beforeEach(() => {
        fetchTrustAudits.mockClear();
        fetchArenaPayload.mockClear();
    });

    it('hands the filtered trust audits to both the page and the arena payload', async () => {
        const { Route } = await import('./index');
        const data = await (
            Route as unknown as {
                loader: () => Promise<{ trustAudits: Record<string, unknown> }>;
            }
        ).loader();

        expect(Object.keys(data.trustAudits)).toEqual(['p1', 'p2']);
        expect(fetchCachedComparisonData).toHaveBeenCalledWith(['SPY'], 36500);
        expect(fetchLeaderboardPage).not.toHaveBeenCalled();
        expect(fetchArenaPayload).toHaveBeenCalledWith({
            comparison: undefined,
            trustAudits,
        });
    });

    it('describes independent ledger receipts without Alpaca copy', async () => {
        const { Route } = await import('./index');
        const head = (
            Route as unknown as {
                head: () => { meta: Array<{ name?: string; content?: string }> };
            }
        ).head();
        const description = head.meta.find((entry) => entry.name === 'description')?.content ?? '';

        expect(description).toContain('independent third-party ledger receipts');
        expect(description).not.toMatch(/Alpaca/i);
    });
});
