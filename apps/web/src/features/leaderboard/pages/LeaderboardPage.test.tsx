import type { LLMLeaderboardRow } from '@llm-market-bench/database';
import { fireEvent, render, screen, within } from '@testing-library/react';
import type * as React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { LeaderboardPage } from './LeaderboardPage';

const capturedKeys: unknown[][] = [];
const capturedInitial: boolean[] = [];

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
                return {
                    data: options.initialData,
                    isLoading: false,
                    isFetching: false,
                };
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
    PortfolioComparisonChart: ({ selectedIds }: { selectedIds?: string[] }) => (
        <div data-testid="comparison-chart">{selectedIds?.join(',') ?? ''}</div>
    ),
}));

const activeRow: LLMLeaderboardRow = {
    model_name: 'sys-max-pain',
    display_name: 'Sys Max Pain',
    entity_type: 'system',
    portfolio_id: 'p-max-pain',
    recipe_id: null,
    is_live: true,
    total_equity: 10433.25,
    return_pct: 4.33,
    realized_pnl: 358.59,
    win_rate: 73.7,
    total_trades: 12,
    average_confidence: null,
    conviction_score: null,
    api_success_rate: 100,
    trading_activity_rate: 80,
    trading_performance_score: 60,
    reasoning_quality_score: null,
    consistency_score: 62.5,
    up_days: 8,
    active_days: 12,
    composite_score: 64.5,
    rank: 1,
    is_active: true,
};

const idleRow: LLMLeaderboardRow = {
    ...activeRow,
    model_name: 'user-bot-idle',
    display_name: 'Cedar Quality Momentum',
    entity_type: 'user_bot',
    portfolio_id: null,
    recipe_id: 'r-idle',
    total_equity: 10000,
    return_pct: 0,
    realized_pnl: 0,
    win_rate: 50,
    total_trades: 0,
    active_days: 0,
    composite_score: 0,
    rank: undefined,
    is_active: false,
};

const payload = {
    rows: [activeRow, idleRow],
    podium: [],
    totalCount: 2,
    counts: { all: 2, llm: 0, system: 1, user_bot: 1 },
};

function renderPage() {
    return render(
        <LeaderboardPage
            initialData={payload}
            initialComparisonData={{
                portfolios: [],
                benchmarkData: {},
                startDate: '',
                endDate: '',
            }}
            comparisonFetchFn={async () => ({
                portfolios: [],
                benchmarkData: {},
                startDate: '',
                endDate: '',
            })}
        />,
    );
}

describe('LeaderboardPage', () => {
    it('renders one heading, the three-stat standings and no composite score column', () => {
        renderPage();

        expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
        expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Leaderboard');
        expect(screen.getByText('Standings')).toBeTruthy();
        expect(screen.getByTestId('comparison-chart')).toBeTruthy();

        expect(screen.getByText('Realized P&L')).toBeTruthy();
        expect(screen.getByText('Win Rate')).toBeTruthy();
        expect(screen.queryByText(/^Score/)).toBeNull();
        expect(screen.queryByText('Up Days')).toBeNull();
    });

    it('ranks only active rows and pins idle bots below with a label', () => {
        renderPage();

        const rows = screen.getAllByRole('row');
        // header + 2 data rows
        expect(rows).toHaveLength(3);
        const activeCells = within(rows[1]).getAllByRole('cell');
        const idleCells = within(rows[2]).getAllByRole('cell');

        expect(activeCells[1].textContent).toContain('#1');
        expect(activeCells[3].textContent).toContain('+4.33%');
        expect(activeCells[4].textContent).toContain('73.7%');
        expect(activeCells[5].textContent).toContain('$358.59');

        expect(idleCells[1].textContent).not.toContain('#');
        expect(within(rows[2]).getByText('No trades this window')).toBeTruthy();
        expect(idleCells[3].textContent).toBe('—');
    });

    it('re-queries under the new window when a window tab is clicked', () => {
        renderPage();
        capturedKeys.length = 0;
        capturedInitial.length = 0;

        fireEvent.click(screen.getByRole('button', { name: '7D' }));

        expect(capturedKeys[0]?.[1]).toBe(7);
    });

    it('re-queries instead of replaying the SSR payload when the default sort flips to ascending', () => {
        renderPage();
        capturedKeys.length = 0;
        capturedInitial.length = 0;

        // "Return" is the default sort field, so this click only flips the direction.
        fireEvent.click(screen.getByRole('button', { name: 'Sort by Return' }));

        const boardCalls = capturedKeys
            .map((key, index) => ({ key, hasInitialData: capturedInitial[index] }))
            .filter((call) => call.key[0] === 'leaderboard');
        const lastCall = boardCalls[boardCalls.length - 1];

        expect(lastCall?.key[4]).toBe('asc');
        expect(lastCall?.hasInitialData).toBe(false);
    });

    it.each([
        ['7D', 1, 7],
        ['LLMs', 2, 'llm'],
    ])('drops the SSR payload when %s leaves the default query', (label, keyIndex, expected) => {
        renderPage();
        capturedKeys.length = 0;
        capturedInitial.length = 0;

        fireEvent.click(screen.getByRole('button', { name: new RegExp(`^${label}`) }));

        const boardCalls = capturedKeys
            .map((key, index) => ({ key, hasInitialData: capturedInitial[index] }))
            .filter((call) => call.key[0] === 'leaderboard');
        const lastCall = boardCalls[boardCalls.length - 1];

        expect(lastCall?.key[keyIndex]).toBe(expected);
        expect(lastCall?.hasInitialData).toBe(false);
    });

    it('re-queries when the realized P&L header is used to sort', () => {
        renderPage();
        capturedKeys.length = 0;
        capturedInitial.length = 0;

        fireEvent.click(screen.getByRole('button', { name: 'Sort by Realized P&L' }));

        const boardCalls = capturedKeys
            .map((key, index) => ({ key, hasInitialData: capturedInitial[index] }))
            .filter((call) => call.key[0] === 'leaderboard');
        const lastCall = boardCalls[boardCalls.length - 1];

        expect(lastCall?.key[3]).toBe('realized_pnl');
        expect(lastCall?.hasInitialData).toBe(false);
    });

    it('plots a row on the chart when its checkbox is checked', () => {
        renderPage();

        const plotBoxes = screen.getAllByRole('checkbox');
        fireEvent.click(plotBoxes[0]);

        expect(screen.getByTestId('comparison-chart').textContent).toContain('p-max-pain');
    });

    it('cannot plot a row that has no portfolio to sample', () => {
        renderPage();

        const plotBoxes = screen.getAllByRole('checkbox');
        // Row 1 is a system portfolio; row 2 is a user bot, which has no portfolio_id.
        expect((plotBoxes[1] as HTMLInputElement).disabled).toBe(true);
        fireEvent.click(plotBoxes[1]);
        expect(screen.getByTestId('comparison-chart').textContent).toBe('');
    });

    it('shows the cohort counts returned by the server, not hardcoded ones', () => {
        renderPage();

        expect(screen.getByRole('button', { name: 'All (2)' })).toBeTruthy();
        expect(screen.getByRole('button', { name: 'System (1)' })).toBeTruthy();
        expect(screen.getByRole('button', { name: 'User Bots (1)' })).toBeTruthy();
    });
});
