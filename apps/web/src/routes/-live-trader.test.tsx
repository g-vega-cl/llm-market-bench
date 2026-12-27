import { describe, expect, it } from 'vitest';
import { Route, validateLiveTraderSearch } from './live-trader';

describe('Live Trader route', () => {
    it('exposes a loader and a component now that it lives under /live-trader', () => {
        expect(Route.options.loader).toBeTypeOf('function');
        expect(Route.options.component).toBeTypeOf('function');
    });

    it('keeps loader deps stable across SPY/BTC switches on page 1', () => {
        const loaderDeps = Route.options.loaderDeps as unknown as (ctx: {
            search: { asset?: 'spy' | 'btc'; page?: number };
        }) => { asset?: string; page: number };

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
    });
});

describe('validateLiveTraderSearch', () => {
    it('normalizes asset and pagination while omitting defaults', () => {
        expect(validateLiveTraderSearch({})).toEqual({});
        expect(validateLiveTraderSearch({ asset: 'BTC', page: '2' })).toEqual({
            asset: 'btc',
            page: 2,
        });
        expect(validateLiveTraderSearch({ asset: 'spy', page: '1' })).toEqual({ asset: 'spy' });
        expect(validateLiveTraderSearch({ asset: 'eth', page: 'nope' })).toEqual({});
        expect(validateLiveTraderSearch({ page: 3 })).toEqual({ page: 3 });
    });
});
