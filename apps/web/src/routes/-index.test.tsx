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

const fetchCachedComparisonData = vi.fn(
    async (_tickers: string[], _maxDays: number): Promise<unknown> => undefined,
);
const fetchLatestBenchmarkQuote = vi.fn().mockResolvedValue(null);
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
vi.mock('~/features/leaderboard/api/fetch-homepage-header-stats', () => ({
    fetchHomepageHeaderStats: vi.fn(async () => []),
}));
vi.mock('~/features/audits/api/fetch-daily-seals', () => ({
    fetchDailyLedgerSeals: vi.fn(async () => []),
}));
vi.mock('~/features/portfolios/api/fetch-portfolios', () => ({
    fetchCachedComparisonData: (tickers: string[], maxDays: number) =>
        fetchCachedComparisonData(tickers, maxDays),
    fetchLatestBenchmarkQuote: (ticker: string) => fetchLatestBenchmarkQuote(ticker),
}));
vi.mock('~/features/portfolios/components/BenchmarkSelector', () => ({
    BENCHMARK_OPTIONS: [{ ticker: 'SPY' }, { ticker: 'QQQ' }, { ticker: 'DIA' }],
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
        validator: () => builder,
        handler: (fn: () => unknown) => fn,
    };
    return { createServerFn: () => builder };
});

type LoaderData = {
    trustAudits: Record<string, unknown>;
    benchmark: { todayPct: number; weekPct: number };
};

describe('/ route loader', () => {
    beforeEach(() => {
        fetchTrustAudits.mockClear();
        fetchArenaPayload.mockClear();
        fetchCachedComparisonData.mockClear();
        fetchLatestBenchmarkQuote.mockClear();
    });

    it('hands the filtered trust audits to both the page and the arena payload', async () => {
        const { Route } = await import('./index');
        const data = (await (
            Route as unknown as { loader: () => Promise<LoaderData> }
        ).loader()) as LoaderData;

        expect(Object.keys(data.trustAudits)).toEqual(['p1', 'p2']);
        expect(fetchCachedComparisonData).toHaveBeenCalledWith(['SPY'], 36500);
        expect(fetchLatestBenchmarkQuote).toHaveBeenCalledWith('SPY');
        expect(fetchLeaderboardPage).not.toHaveBeenCalled();
        expect(fetchArenaPayload).toHaveBeenCalledWith({
            comparison: undefined,
            trustAudits,
        });
        expect(data.benchmark).toEqual({ todayPct: 0, weekPct: 0 });
    });

    it('computes the homepage benchmark strip from cached SPY history', async () => {
        fetchCachedComparisonData.mockResolvedValueOnce({
            benchmarkData: {
                SPY: [
                    { date: '2026-11-03', price: 754.35 },
                    { date: '2026-11-04', price: 766.81 },
                    { date: '2026-11-05', price: 733.0 },
                    { date: '2026-11-06', price: 735.29 },
                    { date: '2026-11-09', price: 752.69 },
                ],
            },
        });
        const { Route } = await import('./index');
        const data = (await (
            Route as unknown as { loader: () => Promise<LoaderData> }
        ).loader()) as LoaderData;

        expect(data.benchmark).toEqual({ todayPct: 2.37, weekPct: -0.22 });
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
