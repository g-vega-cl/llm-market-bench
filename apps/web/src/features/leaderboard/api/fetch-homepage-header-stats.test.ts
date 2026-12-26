import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
    fetchHomepageHeaderStats,
    normalizeHomepageHeaderStats,
} from './fetch-homepage-header-stats';

const mockRpc = vi.fn();

vi.mock('~/lib/db', () => ({
    getDbServerClient: () => ({ rpc: mockRpc }),
}));

const EMPTY_WINDOW = {
    anchorDate: null,
    asOf: null,
    cohortSize: 0,
    bestExcessPct: null,
    avgExcessPct: null,
    medExcessPct: null,
    spyPct: null,
};

describe('normalizeHomepageHeaderStats', () => {
    it('maps snake_case rows, coerces numeric strings, and fills missing windows', () => {
        const stats = normalizeHomepageHeaderStats([
            {
                window_days: 30,
                anchor_date: '2026-11-16',
                as_of: '2026-12-16',
                cohort_size: '24',
                best_excess_pct: '13.62',
                avg_excess_pct: 6.49,
                med_excess_pct: 6.6,
                spy_pct: -5.86,
            },
            {
                window_days: 90,
                anchor_date: '2026-09-17',
                as_of: '2026-12-16',
                cohort_size: 11,
                best_excess_pct: 18.4,
                avg_excess_pct: 1.3,
                med_excess_pct: 0.4,
                spy_pct: 3.8,
            },
            {
                window_days: 0,
                anchor_date: null,
                as_of: '2026-12-16',
                cohort_size: 24,
                best_excess_pct: 31.3,
                avg_excess_pct: 4.2,
                med_excess_pct: 1.9,
                spy_pct: null,
            },
            {
                window_days: 7,
                anchor_date: null,
                as_of: '2026-12-16',
                cohort_size: 24,
                best_excess_pct: null,
                avg_excess_pct: null,
                med_excess_pct: null,
                spy_pct: -3.89,
            },
        ]);

        expect(stats.map((stat) => stat.windowDays)).toEqual([1, 7, 30, 90, 0]);
        expect(stats[0]).toEqual({ windowDays: 1, ...EMPTY_WINDOW });
        expect(stats[1].spyPct).toBe(-3.89);
        expect(stats[1].bestExcessPct).toBeNull();
        expect(stats[2]).toEqual({
            windowDays: 30,
            anchorDate: '2026-11-16',
            asOf: '2026-12-16',
            cohortSize: 24,
            bestExcessPct: 13.62,
            avgExcessPct: 6.49,
            medExcessPct: 6.6,
            spyPct: -5.86,
        });
        expect(stats[3]).toEqual({
            windowDays: 90,
            anchorDate: '2026-09-17',
            asOf: '2026-12-16',
            cohortSize: 11,
            bestExcessPct: 18.4,
            avgExcessPct: 1.3,
            medExcessPct: 0.4,
            spyPct: 3.8,
        });
        expect(stats[4]).toEqual({
            windowDays: 0,
            anchorDate: null,
            asOf: '2026-12-16',
            cohortSize: 24,
            bestExcessPct: 31.3,
            avgExcessPct: 4.2,
            medExcessPct: 1.9,
            spyPct: null,
        });
    });

    it('ignores junk rows and bad fields', () => {
        const stats = normalizeHomepageHeaderStats([
            null,
            'nope',
            { window_days: 2, spy_pct: 1 },
            {
                window_days: 7,
                anchor_date: 'not-a-date',
                cohort_size: -5,
                best_excess_pct: 'abc',
                avg_excess_pct: null,
                med_excess_pct: Number.NaN,
                spy_pct: 2,
            },
        ]);

        expect(stats).toHaveLength(5);
        expect(stats.map((stat) => stat.windowDays)).toEqual([1, 7, 30, 90, 0]);
        expect(stats[0]).toEqual({ windowDays: 1, ...EMPTY_WINDOW });
        expect(stats[1]).toEqual({
            windowDays: 7,
            anchorDate: null,
            asOf: null,
            cohortSize: 0,
            bestExcessPct: null,
            avgExcessPct: null,
            medExcessPct: null,
            spyPct: 2,
        });
    });

    it('returns five empty windows for a non-array payload', () => {
        const stats = normalizeHomepageHeaderStats(undefined);
        expect(stats.map((stat) => stat.windowDays)).toEqual([1, 7, 30, 90, 0]);
        expect(stats.every((stat) => stat.cohortSize === 0)).toBe(true);
    });
});

describe('fetchHomepageHeaderStats', () => {
    beforeEach(() => {
        vi.clearAllMocks();
    });

    it('reads the homepage header RPC and normalises the reply', async () => {
        mockRpc.mockResolvedValue({
            data: [
                {
                    window_days: 30,
                    anchor_date: '2026-11-16',
                    as_of: '2026-12-16',
                    cohort_size: 24,
                    best_excess_pct: 13.62,
                    avg_excess_pct: 6.49,
                    med_excess_pct: 6.6,
                    spy_pct: -5.86,
                },
            ],
            error: null,
        });

        const stats = await fetchHomepageHeaderStats();

        expect(mockRpc).toHaveBeenCalledWith('get_homepage_header_stats');
        expect(stats).toHaveLength(5);
        expect(stats[2].bestExcessPct).toBe(13.62);
        expect(stats[0].bestExcessPct).toBeNull();
        expect(stats[3].bestExcessPct).toBeNull();
        expect(stats[4].bestExcessPct).toBeNull();
    });

    it('degrades to [] when the RPC errors', async () => {
        const errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
        mockRpc.mockResolvedValue({ data: null, error: { message: 'boom' } });

        await expect(fetchHomepageHeaderStats()).resolves.toEqual([]);
        errorSpy.mockRestore();
    });

    it('degrades to [] when the client throws', async () => {
        const errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
        mockRpc.mockRejectedValue(new Error('offline'));

        await expect(fetchHomepageHeaderStats()).resolves.toEqual([]);
        errorSpy.mockRestore();
    });
});
