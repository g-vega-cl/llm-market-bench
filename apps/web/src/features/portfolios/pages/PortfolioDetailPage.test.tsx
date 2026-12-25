import type { Portfolio, PortfolioPerformance } from '@llm-market-bench/database';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PortfolioDetailPage } from './PortfolioDetailPage';

vi.mock('@tanstack/react-router', () => ({
    // biome-ignore lint/suspicious/noExplicitAny: mock router Link
    Link: ({ children }: any) => <div>{children}</div>,
}));

vi.mock('@tanstack/react-query', async (importOriginal) => {
    const original = await importOriginal<typeof import('@tanstack/react-query')>();
    return {
        ...original,
        // biome-ignore lint/suspicious/noExplicitAny: mock useSuspenseQuery
        useSuspenseQuery: vi.fn(({ initialData }: any) => ({ data: initialData || {} })),
    };
});

vi.mock('@posthog/react', () => ({
    usePostHog: () => ({
        capture: vi.fn(),
    }),
}));

vi.mock('../components/StrategyExplainer', () => ({
    StrategyExplainer: () => <div data-testid="strategy-explainer">Explainer</div>,
}));

vi.mock('../components/PerformanceChart', () => ({
    PerformanceChart: () => <div data-testid="performance-chart">Chart</div>,
}));

vi.mock('../components/BenchmarkSelector', () => ({
    BenchmarkSelector: () => <div data-testid="benchmark-selector">Selector</div>,
}));

vi.mock('../components/PositionsTable', () => ({
    PositionsTable: () => <div data-testid="positions-table">Positions</div>,
}));

vi.mock('../components/TradesTable', () => ({
    TradesTable: () => <div data-testid="trades-table">Trades</div>,
}));

describe('PortfolioDetailPage Daily Move', () => {
    const queryClient = new QueryClient({
        defaultOptions: {
            queries: {
                retry: false,
                gcTime: 0,
            },
        },
    });

    const mockPortfolio = {
        id: 'sys-port-1',
        owner_id: 'sys-daily-spy-deepseek-flash',
        total_equity: 10100,
        cash_balance: 10100,
        buying_power: 40400,
        created_at: '2026-09-01T00:00:00Z',
        updated_at: '2026-09-25T16:00:00Z',
    } as unknown as Portfolio;

    const mockHistory: PortfolioPerformance[] = [
        {
            id: 'h1',
            portfolio_id: 'sys-port-1',
            date: '2026-09-24',
            total_equity: 10000,
            cash_balance: 10000,
            buying_power: 40000,
            created_at: '2026-09-24T20:00:00Z',
        },
        {
            id: 'h2',
            portfolio_id: 'sys-port-1',
            date: '2026-09-25',
            total_equity: 10100,
            cash_balance: 10100,
            buying_power: 40400,
            created_at: '2026-09-25T20:00:00Z',
        },
    ] as unknown as PortfolioPerformance[];

    it('renders the Daily Move metric tile with positive percentage', () => {
        const initialData = {
            portfolio: mockPortfolio,
            positions: [],
            history: mockHistory,
            trades: [],
        };

        render(
            <QueryClientProvider client={queryClient}>
                <PortfolioDetailPage
                    initialData={initialData}
                    fetchFn={vi.fn().mockResolvedValue(initialData)}
                    benchmarkFetchFn={vi.fn().mockResolvedValue({})}
                />
            </QueryClientProvider>,
        );

        expect(screen.getByText('Daily Move')).toBeDefined();
        // (10100 - 10000) / 10000 * 100 = +1.00%
        expect(screen.getByText('+1.00%')).toBeDefined();
    });

    it('renders the Daily Move metric tile with negative percentage', () => {
        const negativeHistory: PortfolioPerformance[] = [
            {
                id: 'h1',
                portfolio_id: 'sys-port-1',
                date: '2026-09-24',
                total_equity: 10000,
                cash_balance: 10000,
                buying_power: 40000,
                created_at: '2026-09-24T20:00:00Z',
            },
            {
                id: 'h2',
                portfolio_id: 'sys-port-1',
                date: '2026-09-25',
                total_equity: 9850,
                cash_balance: 9850,
                buying_power: 39400,
                created_at: '2026-09-25T20:00:00Z',
            },
        ] as unknown as PortfolioPerformance[];

        const initialData = {
            portfolio: mockPortfolio,
            positions: [],
            history: negativeHistory,
            trades: [],
        };

        render(
            <QueryClientProvider client={queryClient}>
                <PortfolioDetailPage
                    initialData={initialData}
                    fetchFn={vi.fn().mockResolvedValue(initialData)}
                    benchmarkFetchFn={vi.fn().mockResolvedValue({})}
                />
            </QueryClientProvider>,
        );

        expect(screen.getByText('Daily Move')).toBeDefined();
        // (9850 - 10000) / 10000 * 100 = -1.50%
        expect(screen.getByText('-1.50%')).toBeDefined();
    });

    it('renders the "Last updated" indicator when last_updated_at is present', () => {
        const initialData = {
            portfolio: {
                ...mockPortfolio,
                last_updated_at: '2026-09-29T19:56:32.000Z',
            },
            positions: [],
            history: mockHistory,
            trades: [],
        };

        render(
            <QueryClientProvider client={queryClient}>
                <PortfolioDetailPage
                    initialData={initialData}
                    fetchFn={vi.fn().mockResolvedValue(initialData)}
                    benchmarkFetchFn={vi.fn().mockResolvedValue({})}
                />
            </QueryClientProvider>,
        );

        expect(screen.getByText(/Last updated:/i)).toBeDefined();
    });

    it('does not render the "No Verifier" badge in the portfolio detail header', () => {
        const initialData = {
            portfolio: mockPortfolio,
            positions: [],
            history: mockHistory,
            trades: [],
        };

        render(
            <QueryClientProvider client={queryClient}>
                <PortfolioDetailPage
                    initialData={initialData}
                    fetchFn={vi.fn().mockResolvedValue(initialData)}
                    benchmarkFetchFn={vi.fn().mockResolvedValue({})}
                />
            </QueryClientProvider>,
        );

        expect(screen.queryByText('No Verifier')).toBeNull();
    });

    it('renders the raw model id and since date from an open epoch', () => {
        const initialData = {
            portfolio: mockPortfolio,
            positions: [],
            history: mockHistory,
            trades: [],
            modelEpoch: {
                model_id: 'claude-haiku-5-5',
                provider_revision: null,
                started_at: '2026-10-26T00:00:00+00:00',
                ended_at: null,
            },
        };

        render(
            <QueryClientProvider client={queryClient}>
                <PortfolioDetailPage
                    initialData={initialData}
                    fetchFn={vi.fn().mockResolvedValue(initialData)}
                    benchmarkFetchFn={vi.fn().mockResolvedValue({})}
                />
            </QueryClientProvider>,
        );

        expect(screen.getByText('claude-haiku-5-5 · since 2026-10-26')).toBeDefined();
        expect(screen.queryByText(/Portfolio analysis and performance timeline./)).toBeNull();
    });

    it('renders the provider revision alongside the model id when present', () => {
        const initialData = {
            portfolio: mockPortfolio,
            positions: [],
            history: mockHistory,
            trades: [],
            modelEpoch: {
                model_id: 'gemini-3.5-flash-lite',
                provider_revision: '3.5-flash-lite-07-2026',
                started_at: '2026-10-26T00:00:00+00:00',
                ended_at: null,
            },
        };

        render(
            <QueryClientProvider client={queryClient}>
                <PortfolioDetailPage
                    initialData={initialData}
                    fetchFn={vi.fn().mockResolvedValue(initialData)}
                    benchmarkFetchFn={vi.fn().mockResolvedValue({})}
                />
            </QueryClientProvider>,
        );

        expect(
            screen.getByText('gemini-3.5-flash-lite · 3.5-flash-lite-07-2026 · since 2026-10-26'),
        ).toBeDefined();
    });

    it('renders a closed epoch as a start and end date range', () => {
        const initialData = {
            portfolio: mockPortfolio,
            positions: [],
            history: mockHistory,
            trades: [],
            modelEpoch: {
                model_id: 'deepseek-v4-flash',
                provider_revision: null,
                started_at: '2026-11-18T00:00:00+00:00',
                ended_at: '2026-12-09T19:00:00+00:00',
            },
        };

        render(
            <QueryClientProvider client={queryClient}>
                <PortfolioDetailPage
                    initialData={initialData}
                    fetchFn={vi.fn().mockResolvedValue(initialData)}
                    benchmarkFetchFn={vi.fn().mockResolvedValue({})}
                />
            </QueryClientProvider>,
        );

        expect(screen.getByText('deepseek-v4-flash · 2026-11-18 → 2026-12-09')).toBeDefined();
        expect(screen.queryByText(/since 2026-11-18/)).toBeNull();
    });

    it('omits the epoch line when the portfolio has no epoch', () => {
        const initialData = {
            portfolio: mockPortfolio,
            positions: [],
            history: mockHistory,
            trades: [],
            modelEpoch: null,
        };

        render(
            <QueryClientProvider client={queryClient}>
                <PortfolioDetailPage
                    initialData={initialData}
                    fetchFn={vi.fn().mockResolvedValue(initialData)}
                    benchmarkFetchFn={vi.fn().mockResolvedValue({})}
                />
            </QueryClientProvider>,
        );

        expect(screen.queryByTestId('portfolio-model-epoch')).toBeNull();
        expect(screen.queryByText('Portfolio analysis and performance timeline.')).toBeNull();
    });
});
