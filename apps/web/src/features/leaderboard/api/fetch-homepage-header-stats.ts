import type { HomepageHeaderStat } from '@llm-market-bench/database';
import { getDbServerClient } from '~/lib/db';

const HEADER_WINDOWS = [1, 7, 30, 90, 0] as const;
type HeaderWindow = (typeof HEADER_WINDOWS)[number];

function toNumberOrNull(value: unknown): number | null {
    if (typeof value === 'number' && Number.isFinite(value)) return value;
    if (typeof value === 'string' && value.trim() !== '') {
        const parsed = Number(value);
        if (Number.isFinite(parsed)) return parsed;
    }
    return null;
}

function toDateOrNull(value: unknown): string | null {
    if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}/.test(value)) return value.slice(0, 10);
    return null;
}

function emptyStat(windowDays: HeaderWindow): HomepageHeaderStat {
    return {
        windowDays,
        anchorDate: null,
        asOf: null,
        cohortSize: 0,
        bestExcessPct: null,
        avgExcessPct: null,
        medExcessPct: null,
        spyPct: null,
    };
}

/**
 * Normalise the `get_homepage_header_stats` reply at the route boundary: a
 * cached bundle may meet a newer/older payload, so every field is coerced and
 * the five windows are always returned in order (empty windows → nulls).
 */
export function normalizeHomepageHeaderStats(value: unknown): HomepageHeaderStat[] {
    const rows = Array.isArray(value) ? value : [];
    const byWindow = new Map<number, Record<string, unknown>>();
    for (const row of rows) {
        if (!row || typeof row !== 'object') continue;
        const record = row as Record<string, unknown>;
        const days = toNumberOrNull(record.window_days);
        if (days === 1 || days === 7 || days === 30 || days === 90 || days === 0) {
            byWindow.set(days, record);
        }
    }

    return HEADER_WINDOWS.map((windowDays) => {
        const row = byWindow.get(windowDays);
        if (!row) return emptyStat(windowDays);
        const cohortSize = toNumberOrNull(row.cohort_size);
        return {
            windowDays,
            anchorDate: toDateOrNull(row.anchor_date),
            asOf: toDateOrNull(row.as_of),
            cohortSize: cohortSize === null ? 0 : Math.max(0, Math.trunc(cohortSize)),
            bestExcessPct: toNumberOrNull(row.best_excess_pct),
            avgExcessPct: toNumberOrNull(row.avg_excess_pct),
            medExcessPct: toNumberOrNull(row.med_excess_pct),
            spyPct: toNumberOrNull(row.spy_pct),
        };
    });
}

export async function fetchHomepageHeaderStats(): Promise<HomepageHeaderStat[]> {
    try {
        const db = getDbServerClient();
        const { data, error } = await db.rpc('get_homepage_header_stats');
        if (error) {
            console.error('Error in fetchHomepageHeaderStats:', error);
            return [];
        }
        return normalizeHomepageHeaderStats(data);
    } catch (error) {
        console.error('Error in fetchHomepageHeaderStats:', error);
        return [];
    }
}
