import type { MarketBarometer, MarketFeeling } from '@llm-market-bench/database';
import { getDbServerClient } from '~/lib/db';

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
            console.error('Error fetching latest market barometer:', error);
            return cachedLatestBarometer;
        }

        const barometer = (data?.[0] || null) as MarketBarometer | null;
        if (barometer) {
            cachedLatestBarometer = barometer;
        }
        return barometer ?? cachedLatestBarometer;
    } catch (err) {
        console.warn('Network or database timeout fetching latest market barometer:', err);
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
            console.error('Error fetching market barometer dates:', error);
            return [];
        }

        return (data || []).map((row) => row.date);
    } catch (err) {
        console.warn('Network or database timeout fetching market barometer dates:', err);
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
            console.error(`Error fetching market barometer for date ${date}:`, error);
            return null;
        }

        return data as MarketBarometer | null;
    } catch (err) {
        console.warn(
            `Network or database timeout fetching market barometer for date ${date}:`,
            err,
        );
        return null;
    }
}

let cachedMarketFeeling: MarketFeeling | null = null;

/**
 * Fetches the latest market feeling snapshot with last-known good fallback.
 */
export async function fetchLatestMarketFeeling(): Promise<MarketFeeling | null> {
    try {
        const db = getDbServerClient();
        const { data, error } = await db
            .from('market_feeling')
            .select('*')
            .order('created_at', { ascending: false })
            .limit(1);

        if (error) {
            console.error('Error fetching latest market feeling:', error);
            return cachedMarketFeeling;
        }

        const feeling = (data?.[0] || null) as MarketFeeling | null;
        if (feeling) {
            cachedMarketFeeling = feeling;
        }
        return feeling ?? cachedMarketFeeling;
    } catch (err) {
        console.warn('Network or database timeout fetching latest market feeling:', err);
        return cachedMarketFeeling;
    }
}
