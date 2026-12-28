import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
    invalidateLiveTraderRoute,
    type LiveTraderSearch,
    Route,
    RouteComponent,
    validateLiveTraderSearch,
} from './live-trader';

vi.mock('@posthog/react', () => ({
    usePostHog: () => ({
        capture: vi.fn(),
        reloadFeatureFlags: vi.fn(),
    }),
}));

vi.mock('@tanstack/react-router', async (importOriginal) => {
    const actual = await importOriginal<typeof import('@tanstack/react-router')>();
    return {
        ...actual,
        useRouter: () => ({ invalidate: vi.fn() }),
        useRouterState: ({ select }: { select?: (state: { isLoading: boolean }) => unknown }) =>
            select?.({ isLoading: false }) ?? false,
    };
});

vi.mock('~/features/home/pages/HomePage', () => ({
    HomePage: ({
        data,
        onTickerChange,
        onLedgerPageChange,
        onLedgerFilterChange,
    }: {
        data: { activeTicker?: string };
        onTickerChange?: (asset: 'SPY' | 'BTC/USD') => void;
        onLedgerPageChange?: (page: number) => void;
        onLedgerFilterChange?: (filter: 'all' | 'auto-go' | 'Jev' | 'exits') => void;
    }) => (
        <div data-testid="home-page">
            <span data-testid="active-ticker">{data.activeTicker}</span>
            <button type="button" onClick={() => onTickerChange?.('BTC/USD')}>
                switch-btc
            </button>
            <button type="button" onClick={() => onTickerChange?.('SPY')}>
                switch-spy
            </button>
            <button type="button" onClick={() => onLedgerFilterChange?.('exits')}>
                filter-exits
            </button>
            <button type="button" onClick={() => onLedgerFilterChange?.('all')}>
                filter-all
            </button>
            <button type="button" onClick={() => onLedgerPageChange?.(3)}>
                page-3
            </button>
            <button type="button" onClick={() => onLedgerPageChange?.(1)}>
                page-1
            </button>
        </div>
    ),
}));

const navigateMock = vi.fn();
const loaderData = {} as never;

function setupRoute(search: LiveTraderSearch) {
    vi.spyOn(Route, 'useLoaderData').mockReturnValue(loaderData);
    vi.spyOn(Route, 'useSearch').mockReturnValue(search as never);
    vi.spyOn(Route, 'useNavigate').mockReturnValue(navigateMock as never);
    return render(<RouteComponent />);
}

function lastNavigateOptions() {
    const call = navigateMock.mock.calls.at(-1)?.[0] as {
        search: (prev: LiveTraderSearch) => LiveTraderSearch;
        replace?: boolean;
        resetScroll?: boolean;
    };
    return call;
}

afterEach(() => {
    vi.restoreAllMocks();
    navigateMock.mockReset();
});

describe('Live Trader route', () => {
    it('exposes a loader and a component now that it lives under /live-trader', () => {
        expect(Route.options.loader).toBeTypeOf('function');
        expect(Route.options.component).toBeTypeOf('function');
    });

    it('keeps loader deps stable across SPY/BTC switches on page 1', () => {
        const loaderDeps = Route.options.loaderDeps as unknown as (ctx: {
            search: {
                asset?: 'spy' | 'btc';
                page?: number;
                filter?: 'auto-go' | 'jev' | 'exits';
            };
        }) => { asset?: string; page: number; filter?: string };

        expect(loaderDeps({ search: { asset: 'spy' } })).toEqual({ page: 1 });
        expect(loaderDeps({ search: { asset: 'btc' } })).toEqual({ page: 1 });
        expect(loaderDeps({ search: { asset: 'spy', page: 2 } })).toEqual({
            asset: 'spy',
            page: 2,
        });
        expect(loaderDeps({ search: { asset: 'btc', page: 3 } })).toEqual({
            asset: 'btc',
            page: 3,
        });
        expect(loaderDeps({ search: { asset: 'spy', filter: 'exits' } })).toEqual({
            page: 1,
            filter: 'exits',
        });
        expect(loaderDeps({ search: { asset: 'btc', filter: 'exits' } })).toEqual({
            page: 1,
            filter: 'exits',
        });
        expect(loaderDeps({ search: { asset: 'btc', page: 2, filter: 'jev' } })).toEqual({
            asset: 'btc',
            page: 2,
            filter: 'jev',
        });
    });
});

describe('Live Trader route handlers', () => {
    it('resets the page and sets or clears filter params', () => {
        setupRoute({ asset: 'btc', page: 3, filter: 'jev' });

        fireEvent.click(screen.getByRole('button', { name: 'filter-exits' }));
        let options = lastNavigateOptions();
        expect(options.search({ asset: 'btc', page: 3, filter: 'jev' })).toEqual({
            asset: 'btc',
            page: undefined,
            filter: 'exits',
        });
        expect(options.resetScroll).toBe(false);

        navigateMock.mockClear();
        fireEvent.click(screen.getByRole('button', { name: 'filter-all' }));
        options = lastNavigateOptions();
        const next = options.search({ asset: 'btc', page: 3, filter: 'exits' });
        expect(next.asset).toBe('btc');
        expect(next.page).toBeUndefined();
        expect(next.filter).toBeUndefined();
    });

    it('clears a Jev filter and page when switching from BTC to SPY', () => {
        setupRoute({ asset: 'btc', page: 2, filter: 'jev' });

        fireEvent.click(screen.getByRole('button', { name: 'switch-spy' }));

        const options = lastNavigateOptions();
        expect(options.search({ asset: 'btc', page: 2, filter: 'jev' })).toEqual({
            asset: 'spy',
            page: undefined,
            filter: undefined,
        });
        expect(options.replace).toBe(true);
        expect(options.resetScroll).toBe(false);
    });

    it('preserves non-Jev filters and resets page when switching from SPY to BTC', () => {
        setupRoute({ asset: 'spy', page: 2, filter: 'exits' });

        fireEvent.click(screen.getByRole('button', { name: 'switch-btc' }));

        const options = lastNavigateOptions();
        expect(options.search({ asset: 'spy', page: 2, filter: 'exits' })).toEqual({
            asset: 'btc',
            page: undefined,
            filter: 'exits',
        });
        expect(options.replace).toBe(true);
    });

    it('updates pagination search state and removes page 1', () => {
        setupRoute({ asset: 'btc', filter: 'exits' });

        fireEvent.click(screen.getByRole('button', { name: 'page-3' }));
        let options = lastNavigateOptions();
        expect(options.search({ asset: 'btc', filter: 'exits' })).toEqual({
            asset: 'btc',
            filter: 'exits',
            page: 3,
        });
        expect(options.resetScroll).toBe(false);

        navigateMock.mockClear();
        fireEvent.click(screen.getByRole('button', { name: 'page-1' }));
        options = lastNavigateOptions();
        const next = options.search({ asset: 'btc', filter: 'exits', page: 3 });
        expect(next.page).toBeUndefined();
        expect(next.filter).toBe('exits');
    });
});

describe('invalidateLiveTraderRoute', () => {
    it('invalidates only the live-trader match and leaves the root match untouched', () => {
        const invalidate = vi.fn();
        invalidateLiveTraderRoute({ invalidate });

        expect(invalidate).toHaveBeenCalledTimes(1);
        const opts = invalidate.mock.calls[0]?.[0];
        expect(opts.filter({ routeId: '/live-trader' })).toBe(true);
        expect(opts.filter({ routeId: '__root__' })).toBe(false);
    });
});

describe('validateLiveTraderSearch', () => {
    it('normalizes asset, pagination, and filter while omitting defaults', () => {
        expect(validateLiveTraderSearch({})).toEqual({});
        expect(validateLiveTraderSearch({ asset: 'BTC', page: '2' })).toEqual({
            asset: 'btc',
            page: 2,
        });
        expect(validateLiveTraderSearch({ asset: 'spy', page: '1' })).toEqual({ asset: 'spy' });
        expect(validateLiveTraderSearch({ asset: 'eth', page: 'nope' })).toEqual({});
        expect(validateLiveTraderSearch({ page: 3 })).toEqual({ page: 3 });
        expect(validateLiveTraderSearch({ filter: 'JEV' })).toEqual({ filter: 'jev' });
        expect(validateLiveTraderSearch({ asset: 'spy', filter: 'auto-go', page: '1' })).toEqual({
            asset: 'spy',
            filter: 'auto-go',
        });
        expect(validateLiveTraderSearch({ filter: 'exits' })).toEqual({ filter: 'exits' });
        expect(validateLiveTraderSearch({ filter: 'all' })).toEqual({});
        expect(validateLiveTraderSearch({ filter: 'bogus' })).toEqual({});
    });
});
