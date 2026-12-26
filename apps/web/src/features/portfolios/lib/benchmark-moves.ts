import type { BenchmarkDataPoint } from '../api/fetch-portfolios';

/** Overlay a live intraday quote onto the daily benchmark series, when it is newer. */
export function mergeLatestBenchmarkQuote(
    points: BenchmarkDataPoint[],
    latestQuote?: { price: number; date: string } | null,
    isMarketOpen = false,
): BenchmarkDataPoint[] {
    if (!latestQuote || latestQuote.price <= 0 || !latestQuote.date) {
        return points;
    }

    const sortedExisting = [...points].sort((a, b) => a.date.localeCompare(b.date));
    const lastExistingDate =
        sortedExisting.length > 0 ? sortedExisting[sortedExisting.length - 1].date : '';

    const merged = [...points];
    const existingIdx = merged.findIndex((p) => p.date === latestQuote.date);

    if (!lastExistingDate || latestQuote.date > lastExistingDate) {
        if (existingIdx !== -1) {
            merged[existingIdx] = { date: latestQuote.date, price: latestQuote.price };
        } else {
            merged.push({ date: latestQuote.date, price: latestQuote.price });
        }
    } else if (latestQuote.date === lastExistingDate && isMarketOpen && existingIdx !== -1) {
        merged[existingIdx] = { date: latestQuote.date, price: latestQuote.price };
    }

    return merged;
}

/** Today/week benchmark moves, computed from the merged daily series. */
export function calculateBenchmarkMoves(
    benchmarkData: BenchmarkDataPoint[],
    latestQuote?: { price: number; date: string } | null,
    isMarketOpen = false,
): {
    todayPct: number;
    weekPct: number;
} {
    const points = mergeLatestBenchmarkQuote(benchmarkData, latestQuote, isMarketOpen);
    if (points.length < 2) {
        return { todayPct: 0, weekPct: 0 };
    }
    const sortedBench = [...points].sort((a, b) => a.date.localeCompare(b.date));
    const last = sortedBench[sortedBench.length - 1].price;
    const prev = sortedBench[sortedBench.length - 2].price;
    const first = sortedBench[0].price;

    const benchToday = prev > 0 ? ((last - prev) / prev) * 100 : 0;
    const benchWeek = first > 0 ? ((last - first) / first) * 100 : 0;

    return {
        todayPct: Number(benchToday.toFixed(2)),
        weekPct: Number(benchWeek.toFixed(2)),
    };
}
