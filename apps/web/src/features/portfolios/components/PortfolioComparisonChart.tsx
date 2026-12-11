import { Button } from '@llm-market-bench/ui-design-system';
import * as d3 from 'd3';
import * as React from 'react';
import type { BenchmarkDataPoint } from '../api/fetch-portfolios';
import { PORTFOLIO_COLORS } from '../lib/chart-colors';
import { assignPortfolioColors, type ChartLine, type TooltipData } from '../lib/chart-model';
import { BENCHMARK_OPTIONS } from './BenchmarkSelector';
import { CompactComparisonChart } from './CompactComparisonChart';
import { PortfolioComparisonSelector } from './PortfolioComparisonSelector';

export { assignPortfolioColors, PORTFOLIO_COLORS };

interface PortfolioSeries {
    portfolioId: string;
    ownerId: string;
    performance: { date: string; value: number }[];
}

interface PortfolioComparisonChartProps {
    data: PortfolioSeries[];
    benchmarkData?: Record<string, BenchmarkDataPoint[]>;
    selectedBenchmark?: string;
    timeframe?: string;
    onReset?: () => void;
    maxSelected?: number;
    isSettled?: boolean;
    /** Controlled series selection; when provided the internal picker is bypassed. */
    selectedIds?: string[];
    onSelectionChange?: (ids: string[]) => void;
    /** Hide the built-in agent picker (the standings table owns selection). */
    hideSelector?: boolean;
    /** Rendered at the bottom of the card, under the chart (legend chips). */
    legend?: React.ReactNode;
}

export function PortfolioComparisonChart({
    data: rawData,
    benchmarkData: rawBenchmarkData,
    selectedBenchmark = 'SPY',
    timeframe,
    onReset,
    maxSelected = 5,
    isSettled = true,
    selectedIds,
    onSelectionChange,
    hideSelector = false,
    legend,
}: PortfolioComparisonChartProps) {
    const isControlled = selectedIds !== undefined;
    const data = React.useMemo(() => {
        return rawData.map((portfolio) => {
            const cleanedPerformance = portfolio.performance
                .map((p) => ({
                    date: p.date,
                    value: p.value,
                }))
                .filter((d) => {
                    const parsedDate = new Date(d.date);
                    return (
                        d.date &&
                        d.date !== 'invalid-date' &&
                        parsedDate instanceof Date &&
                        !Number.isNaN(parsedDate.getTime()) &&
                        d.value !== null &&
                        !Number.isNaN(d.value)
                    );
                });

            const dateMap = new Map<string, { date: string; value: number }>();
            cleanedPerformance.forEach((pt) => {
                const parsedDate = new Date(pt.date);
                const dateKey = parsedDate.toISOString().split('T')[0];
                dateMap.set(dateKey, pt);
            });

            const deduplicated = Array.from(dateMap.values()).sort(
                (a, b) => new Date(a.date).getTime() - new Date(b.date).getTime(),
            );

            return {
                ...portfolio,
                performance: deduplicated,
            };
        });
    }, [rawData]);

    const benchmarkData = React.useMemo(() => {
        if (!rawBenchmarkData) return undefined;
        const result: Record<string, BenchmarkDataPoint[]> = {};
        for (const ticker of Object.keys(rawBenchmarkData)) {
            const points = rawBenchmarkData[ticker] || [];
            const cleanedPoints = points.filter((d) => {
                const parsedDate = new Date(d.date);
                return (
                    d.date &&
                    d.date !== 'invalid-benchmark-date' &&
                    parsedDate instanceof Date &&
                    !Number.isNaN(parsedDate.getTime()) &&
                    d.price !== null &&
                    !Number.isNaN(d.price)
                );
            });

            const dateMap = new Map<string, BenchmarkDataPoint>();
            cleanedPoints.forEach((pt) => {
                const parsedDate = new Date(pt.date);
                const dateKey = parsedDate.toISOString().split('T')[0];
                dateMap.set(dateKey, pt);
            });

            const deduplicated = Array.from(dateMap.values()).sort(
                (a, b) => new Date(a.date).getTime() - new Date(b.date).getTime(),
            );

            result[ticker] = deduplicated;
        }
        return result;
    }, [rawBenchmarkData]);

    const svgRef = React.useRef<SVGSVGElement>(null);
    const [userSelection, setUserSelection] = React.useState<{
        timeframe?: string;
        ids: string[] | null;
    }>({ timeframe, ids: null });
    const [clickedSelection, setClickedSelection] = React.useState<{
        timeframe?: string;
        data: TooltipData | null;
    }>({ timeframe, data: null });

    const customSelectedIds = userSelection.timeframe === timeframe ? userSelection.ids : null;
    const clickedData = clickedSelection.timeframe === timeframe ? clickedSelection.data : null;

    const setClickedData = React.useCallback(
        (action: TooltipData | null | ((prev: TooltipData | null) => TooltipData | null)) => {
            setClickedSelection((prev) => {
                const currentData = prev.timeframe === timeframe ? prev.data : null;
                const nextData = typeof action === 'function' ? action(currentData) : action;
                return { timeframe, data: nextData };
            });
        },
        [timeframe],
    );

    const defaultSelectedIds = React.useMemo(() => {
        const withData = data.filter((p) => p.performance.length > 0);
        const source = withData.length > 0 ? withData : data;
        return source.slice(0, maxSelected).map((p) => p.portfolioId);
    }, [data, maxSelected]);

    const validCustomSelectedIds = React.useMemo(() => {
        if (!customSelectedIds) return null;
        return customSelectedIds.filter((id) => data.some((p) => p.portfolioId === id));
    }, [customSelectedIds, data]);

    const selectedPortfolioIds = React.useMemo(
        () =>
            isControlled
                ? (selectedIds ?? []).filter((id) => data.some((p) => p.portfolioId === id))
                : (validCustomSelectedIds ?? defaultSelectedIds),
        [isControlled, selectedIds, data, validCustomSelectedIds, defaultSelectedIds],
    );

    const currentSelection = React.useMemo(
        () =>
            userSelection.timeframe === timeframe && userSelection.ids !== null
                ? userSelection.ids
                : defaultSelectedIds,
        [userSelection, timeframe, defaultSelectedIds],
    );

    const handleAddPortfolio = React.useCallback(
        (portfolioId: string) => {
            const base = isControlled ? (selectedIds ?? []) : currentSelection;
            if (base.includes(portfolioId) || base.length >= maxSelected) return;
            if (isControlled) {
                onSelectionChange?.([...base, portfolioId]);
                return;
            }
            setUserSelection({ timeframe, ids: [...base, portfolioId] });
        },
        [isControlled, selectedIds, onSelectionChange, currentSelection, timeframe, maxSelected],
    );

    const handleRemovePortfolio = React.useCallback(
        (portfolioId: string) => {
            const base = isControlled ? (selectedIds ?? []) : currentSelection;
            const next = base.filter((id) => id !== portfolioId);
            if (isControlled) {
                onSelectionChange?.(next);
                return;
            }
            setUserSelection({ timeframe, ids: next });
        },
        [isControlled, selectedIds, onSelectionChange, currentSelection, timeframe],
    );

    const handleResetSelection = React.useCallback(() => {
        setUserSelection({ timeframe, ids: null });
    }, [timeframe]);

    const isCustomSelection = React.useMemo(() => {
        if (!validCustomSelectedIds) return false;
        if (validCustomSelectedIds.length !== defaultSelectedIds.length) return true;
        const defaultSet = new Set(defaultSelectedIds);
        return validCustomSelectedIds.some((id) => !defaultSet.has(id));
    }, [validCustomSelectedIds, defaultSelectedIds]);

    const activeData = React.useMemo(() => {
        return data.filter((p) => selectedPortfolioIds.includes(p.portfolioId));
    }, [data, selectedPortfolioIds]);

    const portfolioColors = React.useMemo(
        () => assignPortfolioColors(activeData.map((portfolio) => portfolio.portfolioId)),
        [activeData],
    );

    const dateRange = React.useMemo(() => {
        if (activeData.length === 0) {
            if (selectedBenchmark && benchmarkData?.[selectedBenchmark]?.length) {
                const bDates = benchmarkData[selectedBenchmark].map((b) => new Date(b.date));
                return d3.extent(bDates) as [Date, Date];
            }
            return [new Date(), new Date()] as [Date, Date];
        }
        const allDates = activeData.flatMap((p) => p.performance.map((pp) => new Date(pp.date)));
        if (allDates.length === 0) return [new Date(), new Date()] as [Date, Date];
        return d3.extent(allDates) as [Date, Date];
    }, [activeData, selectedBenchmark, benchmarkData]);

    const getLatestData = React.useCallback((): TooltipData | null => {
        if (activeData.length === 0 && !selectedBenchmark) return null;

        const portfolioValues: { ownerId: string; value: number; color: string }[] = [];

        activeData.forEach((portfolio, index) => {
            if (portfolio.performance.length === 0) return;

            const latest = portfolio.performance[portfolio.performance.length - 1];
            portfolioValues.push({
                ownerId: portfolio.ownerId,
                value: latest.value,
                color:
                    portfolioColors[portfolio.portfolioId] ||
                    PORTFOLIO_COLORS[index % PORTFOLIO_COLORS.length],
            });
        });

        let benchmarkValue: number | undefined;
        if (selectedBenchmark && benchmarkData?.[selectedBenchmark]) {
            const [minDate, maxDate] = dateRange;
            const minTime = minDate.getTime();
            const maxTime = maxDate.getTime();
            const bPoints = benchmarkData[selectedBenchmark].filter((b) => {
                const t = new Date(b.date).getTime();
                return t >= minTime && t <= maxTime;
            });
            if (bPoints.length > 0) {
                const latest = bPoints[bPoints.length - 1];
                const base = bPoints[0].price || 1;
                benchmarkValue = ((latest.price - base) / base) * 100;
            }
        }

        const latestDate = activeData.reduce((latest, portfolio) => {
            if (portfolio.performance.length === 0) return latest;
            const d = portfolio.performance[portfolio.performance.length - 1].date;
            return !latest || d > latest ? d : latest;
        }, '');

        return {
            date: latestDate,
            portfolioValues: portfolioValues,
            benchmarkValue,
            benchmarkTicker: selectedBenchmark,
            x: 0,
            y: 0,
        };
    }, [activeData, portfolioColors, benchmarkData, selectedBenchmark, dateRange]);

    React.useEffect(() => {
        setClickedData((prev) => {
            if (!prev) return null;
            const remaining = prev.portfolioValues.filter((pv) =>
                selectedPortfolioIds.some((id) => {
                    const p = data.find((d) => d.portfolioId === id);
                    return p?.ownerId === pv.ownerId;
                }),
            );
            if (remaining.length === 0 && !prev.benchmarkValue) {
                return null;
            }
            return { ...prev, portfolioValues: remaining };
        });
    }, [selectedPortfolioIds, data, setClickedData]);

    const latestData = React.useMemo(() => getLatestData(), [getLatestData]);

    const handleReset = React.useCallback(() => {
        setClickedData(null);
        onReset?.();
    }, [setClickedData, onReset]);

    React.useEffect(() => {
        const handleKeyDown = (e: KeyboardEvent) => {
            if (e.key === 'Escape') {
                handleReset();
            }
        };
        window.addEventListener('keydown', handleKeyDown);
        return () => window.removeEventListener('keydown', handleKeyDown);
    }, [handleReset]);

    const displayData = clickedData || latestData;

    // In-SVG benchmark key lives in the right gutter; a caller-supplied `legend` makes it a duplicate.
    const wideMargin = React.useMemo(
        () => ({ top: 20, right: legend ? 16 : 150, bottom: 30, left: 60 }),
        [legend],
    );

    React.useEffect(() => {
        if (!svgRef.current) return;

        const margin = wideMargin;
        const width = 800 - margin.left - margin.right;
        const height = 400 - margin.top - margin.bottom;

        const svg = d3.select(svgRef.current);
        svg.selectAll('*').remove();

        const clipId = 'portfolio-comparison-clip';
        svg.append('defs')
            .append('clipPath')
            .attr('id', clipId)
            .append('rect')
            .attr('width', width)
            .attr('height', height);

        const g = svg.append('g').attr('transform', `translate(${margin.left},${margin.top})`);

        const portfolioGroups = new Map<string, ChartLine[]>();

        activeData.forEach((portfolio, index) => {
            const color =
                portfolioColors[portfolio.portfolioId] ||
                PORTFOLIO_COLORS[index % PORTFOLIO_COLORS.length];

            const points: ChartLine[] = portfolio.performance.map((p) => ({
                date: new Date(p.date),
                value: p.value,
                portfolioId: portfolio.portfolioId,
                color,
            }));

            portfolioGroups.set(portfolio.portfolioId, points);
        });

        let benchmarkLines: ChartLine[] = [];
        if (selectedBenchmark && benchmarkData?.[selectedBenchmark]) {
            const [minDate, maxDate] = dateRange;
            const minTime = minDate.getTime();
            const maxTime = maxDate.getTime();
            const filteredBenchmark = benchmarkData[selectedBenchmark].filter((d) => {
                const t = new Date(d.date).getTime();
                return t >= minTime && t <= maxTime;
            });

            benchmarkLines = filteredBenchmark.map((d) => ({
                date: new Date(d.date),
                value: d.price,
                ticker: selectedBenchmark,
            }));
        }

        const allLines: ChartLine[] = [];
        portfolioGroups.forEach((points) => {
            allLines.push(...points);
        });

        if (benchmarkLines.length > 0) {
            const benchmarkBase = benchmarkLines[0]?.value || 1;
            benchmarkLines = benchmarkLines.map((b) => ({
                ...b,
                value: ((b.value - benchmarkBase) / benchmarkBase) * 100,
            }));
        }

        const allValues = [...allLines.map((d) => d.value), ...benchmarkLines.map((d) => d.value)];

        if (allValues.length === 0) {
            g.append('text')
                .attr('x', width / 2)
                .attr('y', height / 2)
                .attr('text-anchor', 'middle')
                .attr('fill', '#94a3b8')
                .attr('font-size', '13px')
                .text('No agents selected. Check up to 5 cards in the standings.');
            return;
        }

        const x = d3.scaleTime().domain(dateRange).range([0, width]);

        const yMin = d3.min(allValues, (d) => d) ?? -10;
        const yMax = d3.max(allValues, (d) => d) ?? 10;
        const yPadding = Math.max((yMax - yMin) * 0.1, 1);

        const y = d3
            .scaleLinear()
            .domain([yMin - yPadding, yMax + yPadding])
            .nice()
            .range([height, 0]);

        g.append('g')
            .attr('transform', `translate(0,${height})`)
            .call(d3.axisBottom(x).ticks(5))
            .attr('color', '#94a3b8');

        g.append('g')
            .call(
                d3
                    .axisLeft(y)
                    .tickFormat((d) => `${Number(d) > 0 ? '+' : ''}${Number(d).toFixed(1)}%`),
            )
            .attr('color', '#94a3b8');

        g.append('g')
            .attr('class', 'grid')
            .attr('opacity', 0.1)
            .call(
                d3
                    .axisLeft(y)
                    .tickSize(-width)
                    .tickFormat(() => ''),
            );

        g.append('line')
            .attr('x1', 0)
            .attr('x2', width)
            .attr('y1', y(0))
            .attr('y2', y(0))
            .attr('stroke', '#a1a1aa')
            .attr('stroke-width', 1)
            .attr('stroke-dasharray', '4,4');

        const line = d3
            .line<ChartLine>()
            .defined(
                (d) =>
                    d.date instanceof Date &&
                    !Number.isNaN(d.date.getTime()) &&
                    !Number.isNaN(d.value),
            )
            .x((d) => x(d.date))
            .y((d) => y(d.value))
            .curve(d3.curveMonotoneX);

        portfolioGroups.forEach((points, portfolioId) => {
            const sorted = [...points].sort((a, b) => a.date.getTime() - b.date.getTime());
            const color = portfolioColors[portfolioId];

            g.append('path')
                .datum(sorted)
                .attr('class', `portfolio-line portfolio-line-${portfolioId}`)
                .attr('clip-path', `url(#${clipId})`)
                .attr('fill', 'none')
                .attr('stroke', color)
                .attr('stroke-width', 2.5)
                .attr('opacity', 0)
                .attr('d', line)
                .transition()
                .duration(350)
                .ease(d3.easeQuadInOut)
                .attr('opacity', 1);
        });

        if (benchmarkLines.length > 0) {
            const sortedBenchmark = [...benchmarkLines].sort(
                (a, b) => a.date.getTime() - b.date.getTime(),
            );

            g.append('path')
                .datum(sortedBenchmark)
                .attr('class', 'benchmark-line')
                .attr('clip-path', `url(#${clipId})`)
                .attr('fill', 'none')
                .attr('stroke', '#f59e0b')
                .attr('stroke-width', 2)
                .attr('stroke-dasharray', '6,3')
                .attr('opacity', 0)
                .attr('d', line)
                .transition()
                .duration(350)
                .ease(d3.easeQuadInOut)
                .attr('opacity', 1);
        }

        const bisector = d3.bisector<ChartLine, Date>((d) => d.date).left;

        const _overlay = g
            .append('rect')
            .attr('class', 'overlay')
            .attr('width', width)
            .attr('height', height)
            .attr('fill', 'none')
            .attr('pointer-events', 'all')
            .attr('cursor', 'crosshair')
            .on('click', (event) => {
                const [mouseX] = d3.pointer(event);
                const x0 = x.invert(mouseX);

                const portfolioValues: {
                    ownerId: string;
                    value: number;
                    color: string;
                    date: Date;
                }[] = [];
                let tooltipDate: Date | undefined;

                portfolioGroups.forEach((points, portfolioId) => {
                    const sorted = [...points].sort((a, b) => a.date.getTime() - b.date.getTime());
                    const x0Idx = bisector(sorted, x0, 1);
                    const d0 = sorted[x0Idx - 1];
                    const d1 = sorted[x0Idx];
                    const pt =
                        d0 && d1 ? (mouseX - x(d0.date) < x(d1.date) - mouseX ? d0 : d1) : d0 || d1;

                    if (pt) {
                        if (!tooltipDate) tooltipDate = pt.date;
                        const portfolio = activeData.find((p) => p.portfolioId === portfolioId);
                        portfolioValues.push({
                            ownerId: portfolio?.ownerId || portfolioId,
                            value: pt.value,
                            color: portfolioColors[portfolioId],
                            date: pt.date,
                        });
                    }
                });

                let benchmarkPt: ChartLine | undefined;
                if (benchmarkLines.length > 0) {
                    const sortedBenchmark = [...benchmarkLines].sort(
                        (a, b) => a.date.getTime() - b.date.getTime(),
                    );
                    const bX0 = bisector(sortedBenchmark, x0, 1);
                    const bD0 = sortedBenchmark[bX0 - 1];
                    const bD1 = sortedBenchmark[bX0];
                    benchmarkPt =
                        bD0 && bD1
                            ? mouseX - x(bD0.date) < x(bD1.date) - mouseX
                                ? bD0
                                : bD1
                            : bD0 || bD1;
                }

                if (portfolioValues.length > 0 && tooltipDate) {
                    const firstPt = portfolioValues[0];
                    setClickedData({
                        date: tooltipDate.toLocaleDateString('en-US', {
                            year: 'numeric',
                            month: 'short',
                            day: 'numeric',
                        }),
                        portfolioValues,
                        benchmarkValue: benchmarkPt?.value,
                        benchmarkTicker: benchmarkPt?.ticker,
                        x: x(tooltipDate),
                        y: y(firstPt.value),
                    });
                }
            });

        g.append('line')
            .attr('class', 'crosshair')
            .attr('stroke', '#64748b')
            .attr('stroke-width', 1)
            .attr('stroke-dasharray', '4,4')
            .attr('opacity', 0)
            .attr('x1', 0)
            .attr('x2', 0)
            .attr('y1', 0)
            .attr('y2', height);

        portfolioGroups.forEach((_points, portfolioId) => {
            const color = portfolioColors[portfolioId];
            g.append('circle')
                .attr('class', `dot-${portfolioId}`)
                .attr('r', 5)
                .attr('fill', color)
                .attr('stroke', '#fff')
                .attr('stroke-width', 2)
                .attr('opacity', 0);
        });

        g.append('circle')
            .attr('class', 'benchmark-dot')
            .attr('r', 5)
            .attr('fill', '#f59e0b')
            .attr('stroke', '#fff')
            .attr('stroke-width', 2)
            .attr('opacity', 0);

        if (benchmarkLines.length > 0 && !legend) {
            const key = g.append('g').attr('transform', `translate(${width + 20}, 20)`);

            key.append('line')
                .attr('x1', 0)
                .attr('x2', 16)
                .attr('y1', 2)
                .attr('y2', 2)
                .attr('stroke', '#f59e0b')
                .attr('stroke-width', 2)
                .attr('stroke-dasharray', '6,3');

            const benchmarkLabel =
                BENCHMARK_OPTIONS.find((b) => b.ticker === selectedBenchmark)?.label ||
                selectedBenchmark;
            key.append('text')
                .attr('x', 24)
                .attr('y', 6)
                .attr('font-size', '11px')
                .attr('fill', '#f59e0b')
                .text(benchmarkLabel);
        }
    }, [
        activeData,
        portfolioColors,
        benchmarkData,
        selectedBenchmark,
        dateRange,
        setClickedData,
        wideMargin,
        legend,
    ]);

    React.useEffect(() => {
        if (!svgRef.current) return;

        const svg = d3.select(svgRef.current);
        const margin = wideMargin;
        const width = 800 - margin.left - margin.right;
        const height = 400 - margin.top - margin.bottom;

        const x = d3.scaleTime().domain(dateRange).range([0, width]);

        const allValues = activeData.flatMap((p) => p.performance.map((pp) => pp.value));
        const yMin = d3.min(allValues, (d) => d) ?? -10;
        const yMax = d3.max(allValues, (d) => d) ?? 10;
        const yPadding = Math.max((yMax - yMin) * 0.1, 1);
        const y = d3
            .scaleLinear()
            .domain([yMin - yPadding, yMax + yPadding])
            .nice()
            .range([height, 0]);

        if (!displayData) return;

        if (clickedData) {
            svg.select('.crosshair')
                .attr('opacity', 1)
                .attr('transform', `translate(${clickedData.x},0)`);

            activeData.forEach((portfolio) => {
                const dot = svg.select(`.dot-${portfolio.portfolioId}`);
                const pv = clickedData.portfolioValues.find((p) => p.ownerId === portfolio.ownerId);
                if (dot.size() > 0 && pv) {
                    dot.attr('opacity', 1).attr('cx', clickedData.x).attr('cy', y(pv.value));
                }
            });

            if (clickedData.benchmarkValue !== undefined) {
                svg.select('.benchmark-dot')
                    .attr('opacity', 1)
                    .attr('cx', clickedData.x)
                    .attr('cy', y(clickedData.benchmarkValue));
            }
        } else {
            const latest = latestData;
            if (latest && activeData.length > 0) {
                const lastDate = new Date(latest.date || Date.now());
                const _xPos = x(lastDate);

                svg.select('.crosshair').attr('opacity', 0);

                activeData.forEach((portfolio, _index) => {
                    const dot = svg.select(`.dot-${portfolio.portfolioId}`);
                    const pv = latest.portfolioValues.find((p) => p.ownerId === portfolio.ownerId);
                    if (dot.size() > 0 && pv) {
                        dot.attr('opacity', 0);
                    }
                });

                svg.select('.benchmark-dot').attr('opacity', 0);
            }
        }
    }, [clickedData, latestData, displayData, activeData, dateRange, wideMargin]);

    const chipValues = React.useMemo(() => {
        const result: Record<string, number> = {};
        for (const pv of displayData?.portfolioValues ?? []) {
            const portfolio = data.find((p) => p.ownerId === pv.ownerId);
            if (portfolio) result[portfolio.portfolioId] = pv.value;
        }
        return result;
    }, [displayData, data]);

    return (
        <div className="voxel-card w-full bg-voxel-surface rounded-none p-4 overflow-hidden flex flex-col gap-4">
            <div className="flex flex-wrap items-center justify-between gap-2 min-w-0">
                <h3 className="text-sm font-bold text-voxel-muted uppercase tracking-wider">
                    Performance Comparison
                </h3>
                <div className="flex items-center gap-2">
                    <div className="text-xs font-normal text-voxel-muted">
                        Normalized to percentage returns
                    </div>
                    {isSettled && clickedData && (
                        <Button
                            variant="outline"
                            colorScheme="info"
                            size="sm"
                            onClick={handleReset}
                        >
                            Reset Crosshair
                        </Button>
                    )}
                </div>
            </div>

            {!hideSelector && data.length > 0 && (
                <PortfolioComparisonSelector
                    availablePortfolios={data.map((p) => ({
                        portfolioId: p.portfolioId,
                        ownerId: p.ownerId,
                    }))}
                    selectedIds={selectedPortfolioIds}
                    portfolioColors={portfolioColors}
                    values={chipValues}
                    onAdd={handleAddPortfolio}
                    onRemove={handleRemovePortfolio}
                    onReset={isSettled && isCustomSelection ? handleResetSelection : undefined}
                    maxSelected={maxSelected}
                />
            )}

            {displayData && displayData.portfolioValues.length > 0 && (
                <div className="voxel-trough p-3 flex flex-col gap-2">
                    <div className="text-xs font-normal text-voxel-muted">{displayData.date}</div>
                    {displayData.benchmarkValue !== undefined && (
                        <div className="flex flex-wrap items-center justify-between gap-4 text-sm min-w-0">
                            <div className="flex items-center gap-2 min-w-0">
                                <div className="w-2 h-2 rounded-none bg-accent shrink-0" />
                                <span className="text-accent font-bold">
                                    {BENCHMARK_OPTIONS.find((b) => b.ticker === selectedBenchmark)
                                        ?.label || selectedBenchmark}
                                </span>
                            </div>
                            <span
                                className={`font-bold font-mono tabular-nums ${
                                    displayData.benchmarkValue >= 0 ? 'text-success' : 'text-danger'
                                }`}
                            >
                                {displayData.benchmarkValue >= 0 ? '+' : ''}
                                {displayData.benchmarkValue.toFixed(2)}%
                            </span>
                        </div>
                    )}
                </div>
            )}
            <div className="chart-swap w-full">
                <div className="chart-wide flex flex-col gap-4">
                    <svg
                        ref={svgRef}
                        data-testid="portfolio-comparison-svg"
                        viewBox="0 0 800 400"
                        preserveAspectRatio="xMidYMid meet"
                        className="w-full h-auto block"
                    />
                    <div className="text-xs text-voxel-muted text-center">
                        Click on chart to see performance at a specific date · Press Esc to reset
                    </div>
                </div>
                <div className="chart-compact">
                    <CompactComparisonChart
                        series={activeData}
                        colors={portfolioColors}
                        benchmarkPoints={
                            selectedBenchmark ? benchmarkData?.[selectedBenchmark] : undefined
                        }
                        benchmarkTicker={selectedBenchmark}
                        dateRange={dateRange}
                    />
                </div>
            </div>
            {legend ? <div className="min-w-0">{legend}</div> : null}
        </div>
    );
}
