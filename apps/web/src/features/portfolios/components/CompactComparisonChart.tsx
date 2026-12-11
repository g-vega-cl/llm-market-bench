import * as React from 'react';
import type { BenchmarkDataPoint } from '../api/fetch-portfolios';
import { BENCHMARK_STROKE, PORTFOLIO_COLORS } from '../lib/chart-colors';
import { buildChartGeometry } from '../lib/chart-geometry';

const VIEW_BOX = { width: 300, height: 160 };
const MARGIN = { top: 10, right: 4, bottom: 22, left: 36 };
const PLOT = {
    width: VIEW_BOX.width - MARGIN.left - MARGIN.right,
    height: VIEW_BOX.height - MARGIN.top - MARGIN.bottom,
};
const AXIS_FONT = 14;
const TICK_FONT = 13;

interface CompactSeries {
    portfolioId: string;
    performance: { date: string; value: number }[];
}

interface CompactComparisonChartProps {
    /** The chart's own `activeData`; colours come from the same map the wide frame uses. */
    series: CompactSeries[];
    colors: Record<string, string>;
    benchmarkPoints?: BenchmarkDataPoint[];
    benchmarkTicker?: string;
    dateRange: [Date, Date];
}

/**
 * The narrow-container frame: same geometry as the d3 chart, drawn at a viewBox
 * close to the rendered width so the axis labels land on the 12 px type tier
 * instead of being scaled to four pixels. Null-safe when nothing is selected.
 */
export function CompactComparisonChart({
    series,
    colors,
    benchmarkPoints,
    benchmarkTicker,
    dateRange,
}: CompactComparisonChartProps) {
    const geometrySeries = React.useMemo(
        () =>
            series.map((s) => ({
                portfolioId: s.portfolioId,
                color: colors[s.portfolioId] ?? PORTFOLIO_COLORS[0],
                points: s.performance.map((point) => ({ date: point.date, value: point.value })),
            })),
        [series, colors],
    );

    const geometry = React.useMemo(
        () =>
            buildChartGeometry({
                series: geometrySeries,
                benchmark:
                    benchmarkPoints && benchmarkPoints.length > 0 && benchmarkTicker
                        ? { ticker: benchmarkTicker, points: benchmarkPoints }
                        : null,
                dateRange,
                width: PLOT.width,
                height: PLOT.height,
                xTickCount: 3,
                yTickCount: 3,
                yTickDecimals: 0,
            }),
        [geometrySeries, benchmarkPoints, benchmarkTicker, dateRange],
    );

    return (
        <svg
            data-testid="portfolio-comparison-svg-compact"
            viewBox={`0 0 ${VIEW_BOX.width} ${VIEW_BOX.height}`}
            className="w-full max-w-96 h-auto block"
            role="img"
            aria-label="Performance comparison, compact view"
        >
            <g transform={`translate(${MARGIN.left},${MARGIN.top})`}>
                {geometry.domain ? (
                    <>
                        {geometry.yTicks.map((tick) => (
                            <g key={`y-${tick.y}`} className="text-voxel-muted">
                                <line
                                    x1={0}
                                    x2={PLOT.width}
                                    y1={tick.y}
                                    y2={tick.y}
                                    stroke="currentColor"
                                    strokeOpacity={tick.label.startsWith('+0.0') ? 1 : 0.25}
                                    strokeDasharray={
                                        tick.label.startsWith('+0.0') ? '3 3' : undefined
                                    }
                                />
                                <text
                                    x={-6}
                                    y={tick.y + 3}
                                    textAnchor="end"
                                    fontSize={TICK_FONT}
                                    fill="currentColor"
                                >
                                    {tick.label}
                                </text>
                            </g>
                        ))}

                        {geometry.xTicks.map((tick) => (
                            <text
                                key={`x-${tick.x}`}
                                x={tick.x}
                                y={PLOT.height + 16}
                                textAnchor="middle"
                                fontSize={AXIS_FONT}
                                className="text-voxel-muted"
                                fill="currentColor"
                            >
                                {tick.label}
                            </text>
                        ))}

                        {geometry.benchmark ? (
                            <path
                                d={geometry.benchmark.path}
                                fill="none"
                                stroke={BENCHMARK_STROKE}
                                strokeWidth={2}
                                strokeDasharray="5 4"
                                strokeLinecap="round"
                                strokeLinejoin="round"
                            />
                        ) : null}

                        {geometry.series.map((line) => (
                            <g key={line.portfolioId}>
                                <path
                                    d={line.path}
                                    fill="none"
                                    stroke={line.color}
                                    strokeWidth={2.25}
                                    strokeLinecap="round"
                                    strokeLinejoin="round"
                                />
                                {line.last ? (
                                    <circle
                                        cx={line.last.x}
                                        cy={line.last.y}
                                        r={2.5}
                                        fill={line.color}
                                    />
                                ) : null}
                            </g>
                        ))}
                    </>
                ) : (
                    <text
                        x={PLOT.width / 2}
                        y={PLOT.height / 2}
                        textAnchor="middle"
                        fontSize={TICK_FONT}
                        className="text-voxel-muted"
                        fill="currentColor"
                    >
                        No curves plotted
                    </text>
                )}
            </g>
        </svg>
    );
}
