import * as d3 from 'd3';

export interface GeometrySeries {
    portfolioId: string;
    color: string;
    /** SVG path in the frame's user units. */
    path: string;
    /** Last plotted point, for an end marker. */
    last: { x: number; y: number } | null;
}

export interface ChartGeometry {
    width: number;
    height: number;
    series: GeometrySeries[];
    benchmark: { path: string } | null;
    xTicks: { x: number; label: string }[];
    yTicks: { y: number; label: string }[];
    /** `null` when there is nothing to draw; the caller renders the empty state. */
    domain: { min: number; max: number } | null;
}

export interface BuildGeometryInput {
    series: { portfolioId: string; color: string; points: { date: string; value: number }[] }[];
    benchmark?: { ticker: string; points: { date: string; price: number }[] } | null;
    dateRange: [Date, Date];
    width: number;
    height: number;
    xTickCount?: number;
    yTickCount?: number;
    /** Decimal places on the y tick labels. Phones get whole percent. */
    yTickDecimals?: number;
}

const X_TICK_FORMAT = d3.timeFormat('%b %d');
const yTickLabel = (value: number, decimals: number) =>
    value === 0 ? '0%' : `${value > 0 ? '+' : ''}${value.toFixed(decimals)}%`;

/**
 * The scales both chart frames share, so they cannot disagree about where a
 * line goes: the y domain pads by 10 % of the spread (minimum one point) and
 * snaps to nice ticks, and the benchmark is re-based to its first plotted
 * point. Points outside `dateRange` are dropped — a series that starts late
 * draws from its first in-range point instead of overshooting the axis.
 */
export function buildChartGeometry({
    series,
    benchmark,
    dateRange,
    width,
    height,
    xTickCount = 4,
    yTickCount = 5,
    yTickDecimals = 1,
}: BuildGeometryInput): ChartGeometry {
    const [from, to] = dateRange;
    const fromTime = from.getTime();
    const toTime = to.getTime();
    const inRange = (date: Date) => date.getTime() >= fromTime && date.getTime() <= toTime;

    const seriesPoints = series.map((s) => ({
        portfolioId: s.portfolioId,
        color: s.color,
        points: s.points
            .map((point) => ({ date: new Date(point.date), value: point.value }))
            .filter((point) => inRange(point.date)),
    }));

    const benchmarkPoints = (benchmark?.points ?? [])
        .map((point) => ({ date: new Date(point.date), price: point.price }))
        .filter((point) => inRange(point.date));

    // Re-base to the first plotted point BEFORE the domain is collected: the
    // axis measures percent, not the benchmark's price level.
    const benchmarkBase = benchmarkPoints[0]?.price || 1;
    const rebasedBenchmark = benchmarkPoints.map((point) => ({
        date: point.date,
        value: ((point.price - benchmarkBase) / benchmarkBase) * 100,
    }));

    const values: number[] = [];
    for (const s of seriesPoints) values.push(...s.points.map((point) => point.value));
    values.push(...rebasedBenchmark.map((point) => point.value));

    if (values.length === 0) {
        return { width, height, series: [], benchmark: null, xTicks: [], yTicks: [], domain: null };
    }

    const x = d3.scaleTime().domain(dateRange).range([0, width]);

    const yMin = d3.min(values) ?? -10;
    const yMax = d3.max(values) ?? 10;
    const yPadding = Math.max((yMax - yMin) * 0.1, 1);
    const y = d3
        .scaleLinear()
        .domain([yMin - yPadding, yMax + yPadding])
        .nice()
        .range([height, 0]);

    const line = d3
        .line<{ date: Date; value: number }>()
        .x((point) => x(point.date))
        .y((point) => y(point.value))
        .curve(d3.curveMonotoneX);

    const geometrySeries = seriesPoints.map((s) => {
        const lastPoint = s.points[s.points.length - 1];
        return {
            portfolioId: s.portfolioId,
            color: s.color,
            path: line(s.points) ?? '',
            last: lastPoint ? { x: x(lastPoint.date), y: y(lastPoint.value) } : null,
        };
    });

    let benchmarkPath: string | null = null;
    if (rebasedBenchmark.length > 0) {
        benchmarkPath = line(rebasedBenchmark) ?? null;
    }

    const xTicks = x.ticks(xTickCount).map((tick) => ({
        x: x(tick),
        label: X_TICK_FORMAT(tick),
    }));

    const yTicks = y.ticks(yTickCount).map((tick) => ({
        y: y(tick),
        label: yTickLabel(tick, yTickDecimals),
    }));

    const yDomain = y.domain() as [number, number];

    return {
        width,
        height,
        series: geometrySeries,
        benchmark: benchmarkPath ? { path: benchmarkPath } : null,
        xTicks,
        yTicks,
        domain: { min: yDomain[0], max: yDomain[1] },
    };
}
