import { describe, expect, it } from 'vitest';
import { Route, validateLiveTraderSearch } from './live-trader';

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
