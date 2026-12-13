import type { LLMLeaderboardRow } from '@llm-market-bench/database';
import { fireEvent, render, screen, within } from '@testing-library/react';
import type * as React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { LeaderboardPage } from './LeaderboardPage';

const capturedKeys: unknown[][] = [];
const capturedInitial: boolean[] = [];

const makeRow = (over: Partial<LLMLeaderboardRow>): LLMLeaderboardRow =>
    ({
        model_name: 'sys-test',
        display_name: 'Sys Test',
        entity_type: 'system',
        portfolio_id: 'p-test',
        recipe_id: null,
        is_live: true,
        total_equity: 10000,
        return_pct: 0,
        realized_pnl: 0,
        win_rate: 50,
        total_trades: 0,
        average_confidence: null,
        conviction_score: null,
        api_success_rate: 100,
        trading_activity_rate: 0,
        trading_performance_score: 0,
        reasoning_quality_score: null,
        consistency_score: 50,
        up_days: 0,
        active_days: 0,
        composite_score: 0,
        rank: null,
        is_active: true,
        ...over,
    }) as LLMLeaderboardRow;

const rankOne = makeRow({
    model_name: 'sys-one',
    display_name: 'Jev Latest',
    portfolio_id: 'p-1',
    return_pct: 5.84,
    realized_pnl: 543.51,
    rank: 1,
});
const rankTwo = makeRow({
    model_name: 'sys-two',
    display_name: 'Sys Daily Spy Deepseek',
    portfolio_id: 'p-2',
    return_pct: 3.65,
    realized_pnl: 365.05,
    win_rate: 43.8,
    rank: 2,
});
const rankThree = makeRow({
    model_name: 'sys-three',
    display_name: 'Sys Max Pain',
    portfolio_id: 'p-3',
    return_pct: 3.56,
    realized_pnl: 358.59,
    win_rate: 73.7,
    rank: 3,
});
const rankFour = makeRow({
    model_name: 'sys-four',
    display_name: 'Sys Future Forces',
    portfolio_id: 'p-4',
    return_pct: 3.25,
    realized_pnl: 0,
    rank: 4,
});
const unplottableSystem = makeRow({
    model_name: 'sys-unplottable',
    display_name: 'Cedar Quality Momentum',
    entity_type: 'system',
    portfolio_id: null,
    recipe_id: null,
    return_pct: 1.1,
    rank: 5,
});
const idleSystem = makeRow({
    model_name: 'sys-idle',
    display_name: 'Cedar Idle Draft',
    entity_type: 'system',
    portfolio_id: null,
    recipe_id: null,
    return_pct: 0,
    realized_pnl: 0,
    win_rate: 50,
    total_trades: 0,
    active_days: 0,
    composite_score: 0,
    rank: null,
    is_active: false,
});

// A different window ranks different books; the page has to re-plot them.
const sevenDayRows = [
    makeRow({
        model_name: 'sys-7d',
        display_name: 'Seven Day Leader',
        portfolio_id: 'p-7d',
        rank: 1,
    }),
];

// The LLM cohort has its own leaders, and they are not the 30D system books.
const llmRows = [
    makeRow({
        model_name: 'llm-alpha',
        display_name: 'LLM Alpha',
        entity_type: 'llm',
        portfolio_id: 'p-llm',
        rank: 1,
    }),
];

const payload = {
    rows: [rankOne, rankTwo, rankThree, rankFour, unplottableSystem, idleSystem],
    podium: [],
    totalCount: 6,
    counts: { all: 6, llm: 0, system: 6 },
};

const comparison = {
    portfolios: [],
    benchmarkData: {},
    startDate: '',
    endDate: '',
};

beforeEach(() => {
    capturedKeys.length = 0;
    capturedInitial.length = 0;
    Object.defineProperty(window, 'matchMedia', {
        writable: true,
        value: vi.fn().mockImplementation((query: string) => ({
            matches: false,
            media: query,
            onchange: null,
            addListener: vi.fn(),
            removeListener: vi.fn(),
            addEventListener: vi.fn(),
            removeEventListener: vi.fn(),
            dispatchEvent: vi.fn(),
        })),
    });
});

vi.mock('@tanstack/react-router', () => ({
    Link: ({
        children,
        to,
        params,
        className,
    }: {
        children: React.ReactNode;
        to: string;
        params?: Record<string, string>;
        className?: string;
    }) => {
        let href = to;
        if (params) {
            for (const [k, v] of Object.entries(params)) href = href.replace(`$${k}`, v);
        }
        return (
            <a href={href} className={className}>
                {children}
            </a>
        );
    },
}));

vi.mock('@tanstack/react-start', async (importOriginal) => {
    const original = await importOriginal<typeof import('@tanstack/react-start')>();
    return {
        ...original,
        createServerFn: () => ({
            validator: () => ({ handler: (fn: unknown) => fn }),
            handler: (fn: unknown) => fn,
        }),
    };
});

vi.mock('@tanstack/react-query', async (importOriginal) => {
    const original = await importOriginal<typeof import('@tanstack/react-query')>();
    return {
        ...original,
        useQuery: vi
            .fn()
            .mockImplementation((options: { queryKey: unknown[]; initialData?: unknown }) => {
                capturedKeys.push(options.queryKey);
                capturedInitial.push(options.initialData !== undefined);
                // The read behaves like the real cache: a seeded query answers
                // with SSR data, an unseen key with that key's own rows (as the
                // server fn would), and the sort never re-seeds the plot set.
                const [key, window, category] = options.queryKey as [string, number | null, string];
                let data: unknown = options.initialData;
                if (key === 'leaderboard-top-plots') {
                    data =
                        window === 7 ? sevenDayRows : category === 'llm' ? llmRows : payload.rows;
                } else if (key === 'leaderboard' && options.initialData === undefined) {
                    data =
                        window === 7
                            ? { ...payload, rows: sevenDayRows, totalCount: 1 }
                            : undefined;
                }
                return { data, isLoading: false, isFetching: false };
            }),
    };
});

vi.mock('~/features/home/backdrop/CedarRidgeBackdrop', () => ({
    CedarRidgeBackdrop: () => null,
}));
vi.mock('~/features/home/backdrop/SceneHudControls', () => ({
    SceneHudControls: () => null,
}));
vi.mock('~/features/home/backdrop/useDioramaStage', () => ({
    useDioramaStage: () => ({
        atmosphere: 'daylight',
        motion: 'reactive',
        cycleAtmosphere: vi.fn(),
        toggleMotion: vi.fn(),
    }),
}));
vi.mock('~/features/portfolios/components/PortfolioComparisonChart', () => ({
    assignPortfolioColors: () => ({}),
    PORTFOLIO_COLORS: [],
    PortfolioComparisonChart: ({ selectedIds }: { selectedIds?: string[] }) => (
        <div data-testid="comparison-chart">{selectedIds?.join(',') ?? ''}</div>
    ),
}));

function renderPage(initialData: typeof payload = payload, topWinners: LLMLeaderboardRow[] = []) {
    return render(
        <LeaderboardPage
            initialData={initialData}
            initialTopWinners={topWinners}
            initialComparisonData={comparison}
            comparisonFetchFn={async () => comparison}
        />,
    );
}

function chartIds(): string {
    return screen.getByTestId('comparison-chart').textContent ?? '';
}

describe('LeaderboardPage', () => {
    it('renders one heading, the three card numbers and no win-rate column', () => {
        renderPage();

        expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
        expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Audited Strategies');
        expect(screen.getByText('Standings')).toBeTruthy();
        expect(screen.getByTestId('comparison-chart')).toBeTruthy();

        expect(screen.getAllByText(/^Realized/).length).toBeGreaterThan(0);
        expect(screen.getAllByText(/^vs SPY/).length).toBeGreaterThan(0);
        expect(screen.queryByText('Win Rate')).toBeNull();
        expect(screen.queryByText('Up Days')).toBeNull();
    });

    it('opens with the window top three already plotted', () => {
        renderPage();

        expect(chartIds()).toBe('p-1,p-2,p-3');
    });

    it('keeps idle bots unranked, labelled and below the ranked rows', () => {
        renderPage();

        expect(screen.getByText('#1')).toBeTruthy();
        expect(screen.getByText('No trades this window')).toBeTruthy();

        const idleCard = screen.getByText('Sys Idle').closest('li') as HTMLElement;
        expect(within(idleCard).queryByText(/#\d/)).toBeNull();
        expect(idleCard.textContent).toContain('—');
    });

    it('re-plots the new window top three and clears a manual pick', () => {
        renderPage();

        fireEvent.click(screen.getByRole('button', { name: /Plot Sys Four/ }));
        expect(chartIds()).toContain('p-4');

        fireEvent.click(screen.getByRole('button', { name: '7D' }));

        expect(chartIds()).toBe('p-7d');
    });

    it('keeps the plotted set when the sort changes', () => {
        renderPage();
        const before = chartIds();

        fireEvent.click(screen.getByRole('button', { name: 'Sort by Win' }));

        expect(chartIds()).toBe(before);
    });

    it('toggles a card off the chart and offers nothing for rows it cannot plot', () => {
        renderPage();

        fireEvent.click(screen.getByRole('button', { name: /Remove Sys One/ }));
        expect(chartIds()).toBe('p-2,p-3');

        expect(screen.queryByRole('button', { name: /Plot Cedar Quality Momentum/ })).toBeNull();
        expect(screen.getAllByText('Not plottable').length).toBe(2);
    });

    it('restores the derived set with Top 3 and empties the chart with Clear', () => {
        renderPage();

        fireEvent.click(screen.getByRole('button', { name: 'Clear' }));
        expect(chartIds()).toBe('');

        fireEvent.click(screen.getByRole('button', { name: 'Top 3' }));
        expect(chartIds()).toBe('p-1,p-2,p-3');
    });

    it('puts the winning trio above the chart', () => {
        const winner = makeRow({
            model_name: 'sys-winner',
            display_name: 'Sys Winner',
            portfolio_id: 'p-win',
            return_pct: 9.87,
            win_rate: 66.7,
            total_trades: 21,
        });

        renderPage(payload, [winner]);

        const podium = screen.getByText('RANK 1').closest('ul');
        const chart = screen.getByTestId('comparison-chart');
        expect(podium).not.toBeNull();
        // Source order is what the reader sees: the cards must precede the curves.
        const relation = (podium as Node).compareDocumentPosition(chart as Node);
        expect(relation & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
        expect(screen.getByText('+9.87%')).toBeInTheDocument();
        expect(screen.getByText(/66\.7% win · 21 trades/)).toBeInTheDocument();
        expect(screen.getByRole('link', { name: /Sys Winner/ })).toHaveAttribute(
            'href',
            '/portfolios/p-win',
        );
    });

    it('re-queries the trio for the window the reader picked', () => {
        renderPage();
        capturedKeys.length = 0;

        fireEvent.click(screen.getByRole('button', { name: '7D' }));

        const winnerKeys = capturedKeys.filter((key) => key[0] === 'leaderboard-top-winners');
        expect(winnerKeys[0]?.[1]).toBe(7);
    });

    it('re-queries the standings under the new window', () => {
        renderPage();
        capturedKeys.length = 0;
        capturedInitial.length = 0;

        fireEvent.click(screen.getByRole('button', { name: '7D' }));

        const boardKeys = capturedKeys.filter((key) => key[0] === 'leaderboard');
        expect(boardKeys[0]?.[1]).toBe(7);
    });

    it('drops the SSR payload when the category leaves the default query', () => {
        renderPage();
        capturedKeys.length = 0;
        capturedInitial.length = 0;

        fireEvent.click(screen.getByRole('button', { name: /^LLMs/ }));

        const boardCalls = capturedKeys
            .map((key, index) => ({ key, hasInitialData: capturedInitial[index] }))
            .filter((call) => call.key[0] === 'leaderboard');
        const lastCall = boardCalls[boardCalls.length - 1];

        expect(lastCall?.key[2]).toBe('llm');
        expect(lastCall?.hasInitialData).toBe(false);
    });

    it('re-queries when the P&L sort is used', () => {
        renderPage();
        capturedKeys.length = 0;
        capturedInitial.length = 0;

        fireEvent.click(screen.getByRole('button', { name: 'Sort by P&L' }));

        const boardCalls = capturedKeys
            .map((key, index) => ({ key, hasInitialData: capturedInitial[index] }))
            .filter((call) => call.key[0] === 'leaderboard');
        const lastCall = boardCalls[boardCalls.length - 1];

        expect(lastCall?.key[3]).toBe('realized_pnl');
    });

    it('re-plots the category top three and drops a pick made in another cohort', () => {
        renderPage();

        fireEvent.click(screen.getByRole('button', { name: /Plot Sys Four/ }));
        expect(chartIds()).toContain('p-4');

        fireEvent.click(screen.getByRole('button', { name: /^LLMs/ }));

        expect(chartIds()).toBe('p-llm');
    });

    it('keeps a manual pick when only the sort changes', () => {
        renderPage();

        fireEvent.click(screen.getByRole('button', { name: /Remove Sys One/ }));
        expect(chartIds()).toBe('p-2,p-3');

        fireEvent.click(screen.getByRole('button', { name: 'Sort by Win' }));

        expect(chartIds()).toBe('p-2,p-3');
    });

    it('restores a window top three after a round trip through another window', () => {
        renderPage();

        fireEvent.click(screen.getByRole('button', { name: 'Clear' }));
        fireEvent.click(screen.getByRole('button', { name: '7D' }));
        expect(chartIds()).toBe('p-7d');

        fireEvent.click(screen.getByRole('button', { name: '30D' }));

        expect(chartIds()).toBe('p-1,p-2,p-3');
    });

    it('pages the standings and asks the server for the next page', () => {
        renderPage({ ...payload, totalCount: 25 });
        capturedKeys.length = 0;

        expect(screen.getByText('Page 1 of 3')).toBeTruthy();
        fireEvent.click(screen.getByRole('button', { name: 'Next →' }));

        const boardKeys = capturedKeys.filter((key) => key[0] === 'leaderboard');
        expect(boardKeys[boardKeys.length - 1]?.[5]).toBe(2);
    });

    it('keeps a fresh pick when the already-active window is clicked again', () => {
        renderPage();

        fireEvent.click(screen.getByRole('button', { name: /Plot Sys Four/ }));
        expect(chartIds()).toContain('p-4');

        // 30D is already the active window; the pill must not reset the chart.
        fireEvent.click(screen.getByRole('button', { name: '30D' }));

        expect(chartIds()).toBe('p-1,p-2,p-3,p-4');
    });

    it('names the selected benchmark in the card delta', () => {
        renderPage();

        fireEvent.change(screen.getByLabelText('Benchmark'), { target: { value: 'QQQ' } });

        expect(screen.getAllByText(/^vs QQQ/).length).toBeGreaterThan(0);
    });

    it('shows the cohort counts returned by the server, not hardcoded ones', () => {
        renderPage();

        expect(screen.getByRole('button', { name: 'All (6)' })).toBeTruthy();
        expect(screen.getByRole('button', { name: 'System (6)' })).toBeTruthy();
        expect(screen.queryByRole('button', { name: /User Bots/i })).toBeNull();
    });

    it('keeps the cohort count pills on the last known counts when the category changes', () => {
        renderPage();

        fireEvent.click(screen.getByRole('button', { name: /^LLMs/ }));
        fireEvent.click(screen.getByRole('button', { name: 'Sort by Win' }));

        expect(screen.getByRole('button', { name: 'All (6)' })).toBeTruthy();
        expect(screen.getByRole('button', { name: 'LLMs (0)' })).toBeTruthy();
        expect(screen.getByRole('button', { name: 'System (6)' })).toBeTruthy();
        expect(screen.queryByRole('button', { name: /User Bots/i })).toBeNull();
    });

    it('renders the mirror bar summary and in-flow trust audit verdict on cards', () => {
        render(
            <LeaderboardPage
                initialData={payload}
                initialComparisonData={comparison}
                initialTrustAudits={{
                    'p-1': {
                        portfolio_id: 'p-1',
                        as_of_date: '2026-12-11',
                        computed_at: '2026-12-11T21:00:00Z',
                        verdict: 'PROMOTED',
                        verdict_reason: 'Clears all bars.',
                        live_days: 260,
                        days_needed: 180,
                        total_trades: 45,
                        last_trade_at: '2026-12-11T15:50:00Z',
                        portfolio_return_pct: 22.0,
                        spy_return_pct: 10.0,
                        excess_return_pct: 12.0,
                        max_drawdown_pct: 6.4,
                        info_ratio: 1.9,
                        capm_alpha_annualized: 11.2,
                        capm_beta: 0.85,
                        p_hac: 0.008,
                        p_boot: 0.01,
                        p_seq: 0.019,
                        q_bh: 0.024,
                        p_holm: 0.024,
                        cohort_size: 2,
                        is_decaying: false,
                        cusum_z: 0.4,
                        rolling_60d_excess_pct: 3.1,
                        up_day_excess_bps: 4.0,
                        down_day_excess_bps: 2.0,
                        alpaca_match_pct: 99.0,
                        auditor_passed: true,
                        auditor_checked_at: '2026-12-11T21:00:00Z',
                    },
                }}
            />,
        );

        expect(screen.queryByText(/pass the mirror bar/i)).toBeNull();
        const receiptsSummary = screen.getByTestId('receipts-summary');
        expect(receiptsSummary.textContent).toContain('1 audited');
        expect(receiptsSummary.textContent).toContain('45 fills');
        expect(receiptsSummary.textContent).toContain('Alpaca 99%');
        expect(receiptsSummary.textContent).toContain('2026-12-11');
        const ledgerLink = within(receiptsSummary).getByRole('link', { name: /Ledger receipts/ });
        expect(ledgerLink.getAttribute('href')).toBe('/audits');
        expect(screen.getByText('PROMOTED')).toBeTruthy();
        expect(screen.getByText(/p-seq 0\.019/)).toBeTruthy();
        expect(screen.getAllByText(/Alpaca 99%/).length).toBeGreaterThanOrEqual(2);
        expect(screen.getByText(/DD -6\.4%/)).toBeTruthy();
    });

    it('defaults the initial standings sort to trust', () => {
        capturedKeys.length = 0;
        renderPage();

        const boardKeys = capturedKeys.filter((key) => key[0] === 'leaderboard');
        expect(boardKeys[0]?.[3]).toBe('trust');
    });
});
