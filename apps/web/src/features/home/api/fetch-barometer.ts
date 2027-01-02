import type { MarketBarometer, MarketFeeling } from '@llm-market-bench/database';
import { getDbServerClient } from '~/lib/db';

export function logHomeApiError(message: string, err: unknown): void {
    console.error(message, err);
}

export function logHomeApiWarn(message: string, err?: unknown): void {
    if (err === undefined) {
        console.warn(message);
    } else {
        console.warn(message, err);
    }
}

let cachedLatestBarometer: MarketBarometer | null = null;

/**
 * Fetches the latest S&P 500 Market Health Barometer snapshot from the database.
 */
export async function fetchLatestMarketBarometer(): Promise<MarketBarometer | null> {
    try {
        const db = getDbServerClient();
        const { data, error } = await db
            .from('market_barometer_history')
            .select('*')
            .order('date', { ascending: false })
            .limit(1);

        if (error) {
            logHomeApiError('Error fetching latest market barometer:', error);
            return cachedLatestBarometer;
        }

        const barometer = (data?.[0] || null) as MarketBarometer | null;
        if (barometer) {
            cachedLatestBarometer = barometer;
        }
        return barometer ?? cachedLatestBarometer;
    } catch (err) {
        logHomeApiWarn('Network or database timeout fetching latest market barometer:', err);
        return cachedLatestBarometer;
    }
}

/**
 * Fetches all available historical barometer dates.
 */
export async function fetchMarketBarometerDates(): Promise<string[]> {
    try {
        const db = getDbServerClient();
        const { data, error } = await db
            .from('market_barometer_history')
            .select('date')
            .order('date', { ascending: false });

        if (error) {
            logHomeApiError('Error fetching market barometer dates:', error);
            return [];
        }

        return (data || []).map((row) => row.date);
    } catch (err) {
        logHomeApiWarn('Network or database timeout fetching market barometer dates:', err);
        return [];
    }
}

/**
 * Fetches the market barometer snapshot for a specific date.
 */
export async function fetchMarketBarometerForDate(date: string): Promise<MarketBarometer | null> {
    try {
        const db = getDbServerClient();
        const { data, error } = await db
            .from('market_barometer_history')
            .select('*')
            .eq('date', date)
            .maybeSingle();

        if (error) {
            logHomeApiError(`Error fetching market barometer for date ${date}:`, error);
            return null;
        }

        return data as MarketBarometer | null;
    } catch (err) {
        logHomeApiWarn(
            `Network or database timeout fetching market barometer for date ${date}:`,
            err,
        );
        return null;
    }
}

const cachedMarketFeelings = new Map<string, MarketFeeling>();

/**
 * Fetches the latest market feeling snapshot for a ticker/owner with last-known good fallback.
 */
export async function fetchLatestMarketFeeling(
    ticker = 'SPY',
    ownerId?: string,
): Promise<MarketFeeling | null> {
    const cacheKey = `${ticker}::${ownerId ?? '*'}`;
    try {
        const db = getDbServerClient();
        let query = db.from('market_feeling').select('*').eq('ticker', ticker);
        if (ownerId) {
            query = query.eq('owner_id', ownerId);
        }
        const { data, error } = await query.order('created_at', { ascending: false }).limit(1);

        if (error) {
            logHomeApiError(`Error fetching latest market feeling (${cacheKey}):`, error);
            return cachedMarketFeelings.get(cacheKey) ?? null;
        }

        const feeling = (data?.[0] || null) as MarketFeeling | null;
        if (feeling) {
            cachedMarketFeelings.set(cacheKey, feeling);
        }
        return feeling ?? cachedMarketFeelings.get(cacheKey) ?? null;
    } catch (err) {
        logHomeApiWarn(
            `Network or database timeout fetching latest market feeling (${cacheKey}):`,
            err,
        );
        return cachedMarketFeelings.get(cacheKey) ?? null;
    }
}
