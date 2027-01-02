import { Button } from '@llm-market-bench/ui-design-system';
import * as d3 from 'd3';
import * as React from 'react';
import { formatEasternExactTime, formatEasternShortDateWithYear } from '~/utils/date';
import {
    drawCandlesticks,
    drawGridAndAxes,
    drawOpenPositionLines,
    drawPriceAxis,
    drawTradeMarkers,
    drawVolumeBars,
    openPositionColor,
    updateMarkerSelection,
} from './spy-candlestick-d3';

const PRICE_AXIS_WIDTH = 60;
const MIN_BAR_STEP = 9;
const CHART_MARGIN = { top: 16, right: 0, bottom: 24, left: 12 };
const VISIBLE_BAR_PADDING = 2;

export interface VisibleBarRange {
    start: number;
    end: number;
}

export function getVisibleBarRange(
    barCount: number,
    scrollLeft: number,
    viewportWidth: number,
    plotWidth: number,
): VisibleBarRange {
    if (barCount <= 0 || plotWidth <= 0) return { start: 0, end: 0 };

    const leftPx = Math.max(0, scrollLeft - CHART_MARGIN.left);
    const rightPx = Math.min(
        plotWidth,
        Math.max(0, scrollLeft + viewportWidth - CHART_MARGIN.left),
    );
    const start = Math.max(0, Math.floor((leftPx / plotWidth) * barCount) - VISIBLE_BAR_PADDING);
    const end = Math.min(
        barCount,
        Math.ceil((rightPx / plotWidth) * barCount) + VISIBLE_BAR_PADDING,
    );

    if (end <= start) {
        const fallbackStart = Math.min(
            barCount - 1,
            Math.max(0, Math.floor((leftPx / plotWidth) * barCount)),
        );
        return { start: fallbackStart, end: fallbackStart + 1 };
    }

    return { start, end };
}

export interface CandlestickBar {
    time: string;
    open: number;
    high: number;
    low: number;
    close: number;
    volume: number;
}

export type ChartTradeAgent = 'auto' | 'Jev';

export interface ChartTradeMarker {
    id?: string;
    time: string;
    action: 'BUY' | 'SELL' | 'SHORT' | 'COVER';
    price: number;
    shares?: number;
    agent?: ChartTradeAgent;
}

export interface ChartOpenPosition {
    agent: ChartTradeAgent;
    price: number;
    side?: 'LONG' | 'SHORT';
}

export interface SPYCandlestickChartProps {
    ticker?: string;
    bars: CandlestickBar[];
    trades?: ChartTradeMarker[];
    openPositions?: ChartOpenPosition[];
    height?: number;
    className?: string;
}

const EMPTY_OPEN_POSITIONS: ChartOpenPosition[] = [];

function getOpenPositionRange(positions: ChartOpenPosition[]): [number, number] {
    let low = Number.POSITIVE_INFINITY;
    let high = Number.NEGATIVE_INFINITY;
    for (const position of positions) {
        if (!Number.isFinite(position.price) || position.price <= 0) continue;
        low = Math.min(low, position.price);
        high = Math.max(high, position.price);
    }
    return [low, high];
}

interface ChartHeaderHUDProps {
    tickerLabel: string;
    activeDisplay: CandlestickBar | null;
    priceChange: number;
    pctChange: number;
}

function ChartHeaderHUD({
    tickerLabel,
    activeDisplay,
    priceChange,
    pctChange,
}: ChartHeaderHUDProps) {
    const timeET = React.useMemo(() => {
        if (!activeDisplay?.time) return null;
        try {
            return new Date(activeDisplay.time).toLocaleTimeString('en-US', {
                timeZone: 'America/New_York',
                hour: '2-digit',
                minute: '2-digit',
                second: '2-digit',
                hour12: false,
            });
        } catch {
            return null;
        }
    }, [activeDisplay?.time]);
    const dateET = React.useMemo(() => {
        if (!activeDisplay?.time) return null;
        try {
            return formatEasternShortDateWithYear(activeDisplay.time);
        } catch {
            return null;
        }
    }, [activeDisplay?.time]);

    return (
        <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-xs font-mono">
            <div className="flex items-center gap-2">
                <span className="text-muted font-bold tracking-wider bg-surface border border-rule px-1.5 py-0.5">
                    {tickerLabel} 1m
                </span>
                {activeDisplay ? (
                    <>
                        <span className="font-bold text-ink text-sm">
                            ${activeDisplay.close.toFixed(2)}
                        </span>
                        <span
                            className={`font-bold ${priceChange >= 0 ? 'text-success' : 'text-danger'}`}
                        >
                            {priceChange >= 0 ? '+' : ''}
                            {priceChange.toFixed(2)} ({pctChange >= 0 ? '+' : ''}
                            {pctChange.toFixed(2)}%)
                        </span>
                    </>
                ) : (
                    <span className="text-muted">Syncing market tape...</span>
                )}
            </div>
            {activeDisplay && (
                <div className="flex flex-wrap items-center gap-2 text-muted">
                    <span>
                        <strong className="text-ink font-bold">O:</strong> $
                        {activeDisplay.open.toFixed(2)}
                    </span>
                    <span>
                        <strong className="text-ink font-bold">H:</strong> $
                        {activeDisplay.high.toFixed(2)}
                    </span>
                    <span>
                        <strong className="text-ink font-bold">L:</strong> $
                        {activeDisplay.low.toFixed(2)}
                    </span>
                    <span>
                        <strong className="text-ink font-bold">C:</strong> $
                        {activeDisplay.close.toFixed(2)}
                    </span>
                    <span className="border-l border-rule pl-2">
                        <strong className="text-ink font-bold">Vol:</strong>{' '}
                        {activeDisplay.volume.toLocaleString('en-US')}
                    </span>
                    {(timeET || dateET) && (
                        <span className="border-l border-rule pl-2 text-xs font-normal">
                            {dateET && dateET} {timeET && timeET} ET
                        </span>
                    )}
                </div>
            )}
        </div>
    );
}

function OpenPositionLegend({ positions }: { positions: ChartOpenPosition[] }) {
    const visiblePositions = positions.filter(
        (position) => Number.isFinite(position.price) && position.price > 0,
    );
    if (visiblePositions.length === 0) return null;
    return (
        <div
            data-testid="open-position-legend"
            className="flex flex-wrap items-center gap-3 px-1 text-xs font-mono"
        >
            {visiblePositions.map((position) => (
                <span key={position.agent} className="flex items-center gap-1.5">
                    <svg
                        width="22"
                        height="8"
                        viewBox="0 0 22 8"
                        aria-hidden="true"
                        className="shrink-0"
                    >
                        <line
                            x1="0"
                            y1="4"
                            x2="22"
                            y2="4"
                            stroke={openPositionColor(position.agent)}
                            strokeWidth="2"
                            strokeDasharray="3 4"
                        />
                    </svg>
                    <span className="font-bold text-ink">
                        {position.side === 'SHORT' ? 'SHORT' : 'ENTRY'} {position.agent}
                    </span>
                    <span className="text-muted">
                        $
                        {position.price.toLocaleString('en-US', {
                            minimumFractionDigits: 2,
                            maximumFractionDigits: 2,
                        })}
                    </span>
                </span>
            ))}
        </div>
    );
}

function TradeMarkerLegend({ agents }: { agents: ChartTradeAgent[] }) {
    if (agents.length === 0) return null;
    return (
        <div
            data-testid="trade-marker-legend"
            className="flex flex-wrap items-center gap-3 px-1 text-xs font-mono text-muted"
        >
            {agents.map((agent) => (
                <span key={agent} className="flex items-center gap-1">
                    <svg
                        width="12"
                        height="12"
                        viewBox="-6 -6 12 12"
                        aria-hidden="true"
                        className="shrink-0"
                    >
                        {agent === 'Jev' ? (
                            <path d="M 0,-5 L 5,0 L 0,5 L -5,0 Z" fill="currentColor" />
                        ) : (
                            <path d="M -4,4 L 4,4 L 0,-4 Z" fill="currentColor" />
                        )}
                    </svg>
                    {agent}
                </span>
            ))}
        </div>
    );
}

function selectedActionBadgeClass(action: ChartTradeMarker['action']): string {
    return action === 'BUY' || action === 'COVER'
        ? 'text-success bg-surface border border-success/40'
        : 'text-danger bg-surface border border-danger/40';
}

export function SPYCandlestickChart({
    ticker = 'SPY',
    bars: inputBars,
    trades = [],
    openPositions = EMPTY_OPEN_POSITIONS,
    height = 380,
    className = '',
}: SPYCandlestickChartProps) {
    const isCrypto = ticker.includes('/');
    const tickerLabel = isCrypto ? ticker.split('/')[0] : ticker;
    const bars = React.useMemo(() => (inputBars ? inputBars : []), [inputBars]);
    const svgRef = React.useRef<SVGSVGElement>(null);
    const axisRef = React.useRef<SVGSVGElement>(null);
    const scrollRef = React.useRef<HTMLDivElement>(null);
    const containerRef = React.useRef<HTMLDivElement>(null);
    const shouldFollowLatestRef = React.useRef(true);
    const prevTickerRef = React.useRef(ticker);
    const selectedTradeRef = React.useRef<ChartTradeMarker | null>(null);
    const [containerWidth, setContainerWidth] = React.useState(600);
    const [hoveredBar, setHoveredBar] = React.useState<CandlestickBar | null>(null);
    const [selectedTrade, setSelectedTrade] = React.useState<ChartTradeMarker | null>(null);
    const viewportWidth = Math.max(containerWidth - PRICE_AXIS_WIDTH, 240);
    const plotWidth = Math.max(viewportWidth - CHART_MARGIN.left, bars.length * MIN_BAR_STEP);
    const svgWidth = CHART_MARGIN.left + plotWidth;
    const [visibleRange, setVisibleRange] = React.useState<VisibleBarRange>(() =>
        getVisibleBarRange(
            bars.length,
            Math.max(0, svgWidth - viewportWidth),
            viewportWidth,
            plotWidth,
        ),
    );
    const updateVisibleRange = React.useCallback(
        (scrollLeft: number) => {
            const next = getVisibleBarRange(bars.length, scrollLeft, viewportWidth, plotWidth);
            setVisibleRange((prev) =>
                prev.start === next.start && prev.end === next.end ? prev : next,
            );
        },
        [bars.length, plotWidth, viewportWidth],
    );

    React.useEffect(() => {
        if (prevTickerRef.current === ticker) return;
        prevTickerRef.current = ticker;
        shouldFollowLatestRef.current = true;
        setHoveredBar(null);
        setSelectedTrade(null);
        const el = scrollRef.current;
        const paneWidth = el && el.clientWidth > 0 ? el.clientWidth : viewportWidth;
        const maxScroll = Math.max(0, svgWidth - paneWidth);
        if (el) el.scrollLeft = maxScroll;
        updateVisibleRange(maxScroll);
    }, [ticker, svgWidth, viewportWidth, updateVisibleRange]);

    React.useEffect(() => {
        const el = scrollRef.current;
        if (!el) return;
        if (shouldFollowLatestRef.current) {
            const paneWidth = el.clientWidth > 0 ? el.clientWidth : viewportWidth;
            const maxScroll = Math.max(0, svgWidth - paneWidth);
            el.scrollLeft = maxScroll;
            updateVisibleRange(maxScroll);
        } else {
            updateVisibleRange(el.scrollLeft);
        }
    }, [svgWidth, viewportWidth, updateVisibleRange]);

    React.useEffect(() => {
        if (visibleRange.end > visibleRange.start) {
            setHoveredBar(null);
        }
    }, [visibleRange]);

    const handleScroll = React.useCallback(
        (event: React.UIEvent<HTMLDivElement>) => {
            const el = event.currentTarget;
            shouldFollowLatestRef.current = el.scrollWidth - el.clientWidth - el.scrollLeft <= 24;
            updateVisibleRange(el.scrollLeft);
        },
        [updateVisibleRange],
    );

    const handleToggleTrade = React.useCallback((trade: ChartTradeMarker) => {
        setSelectedTrade((prev) => {
            const isMatch =
                prev !== null &&
                (prev.id && trade.id
                    ? prev.id === trade.id
                    : prev.time === trade.time &&
                      prev.action === trade.action &&
                      prev.price === trade.price);
            return isMatch ? null : trade;
        });
    }, []);

    React.useEffect(() => {
        if (!containerRef.current || typeof ResizeObserver === 'undefined') return;
        const observer = new ResizeObserver((entries) => {
            for (const entry of entries) {
                if (entry.contentRect.width > 0) {
                    setContainerWidth(entry.contentRect.width);
                }
            }
        });
        observer.observe(containerRef.current);
        return () => observer.disconnect();
    }, []);

    const lastBar = bars.length > 0 ? bars[bars.length - 1] : null;
    const firstBar = bars.length > 0 ? bars[0] : null;
    const priceChange =
        lastBar && firstBar ? Number((lastBar.close - firstBar.open).toFixed(2)) : 0;
    const pctChange =
        lastBar && firstBar && firstBar.open > 0
            ? Number(((priceChange / firstBar.open) * 100).toFixed(2))
            : 0;

    React.useEffect(() => {
        selectedTradeRef.current = selectedTrade;
    }, [selectedTrade]);

    const emptyAssetLabel = ticker === 'BTC/USD' ? 'BTC' : 'SPY';

    // Primary chart rendering effect (isolated from selection state to prevent canvas teardown)
    React.useEffect(() => {
        if (!svgRef.current || !axisRef.current) return;

        const plotHeight = height - CHART_MARGIN.top - CHART_MARGIN.bottom;
        const volumeHeight = Math.floor(plotHeight * 0.2);
        const candleHeight = plotHeight - volumeHeight - 10;

        const svg = d3.select(svgRef.current);
        svg.selectAll('*').remove();
        svg.on('click', () => setSelectedTrade(null));

        const axisSvg = d3.select(axisRef.current);
        axisSvg.selectAll('*').remove();

        const g = svg
            .append('g')
            .attr('transform', `translate(${CHART_MARGIN.left},${CHART_MARGIN.top})`);
        const axisG = axisSvg.append('g').attr('transform', `translate(0,${CHART_MARGIN.top})`);

        if (bars.length === 0) {
            const emptyYScale = d3.scaleLinear().domain([580, 585]).range([candleHeight, 0]);
            drawGridAndAxes(g, emptyYScale, plotWidth, false);
            drawPriceAxis(axisG, emptyYScale);
            g.append('text')
                .attr('class', 'chart-empty-message')
                .attr('x', plotWidth / 2)
                .attr('y', candleHeight / 2)
                .attr('text-anchor', 'middle')
                .attr('fill', '#5c586e')
                .attr('font-size', '12px')
                .attr('font-family', 'ui-monospace, monospace')
                .text(`Awaiting live ${emptyAssetLabel} market tape...`);
            return;
        }

        const xScale = d3
            .scaleBand<string>()
            .domain(bars.map((b) => b.time))
            .range([0, plotWidth])
            .padding(0.25);

        const visibleBars = bars.slice(visibleRange.start, visibleRange.end);
        const scaleBars = visibleBars.length > 0 ? visibleBars : bars;
        const [openMinPrice, openMaxPrice] = getOpenPositionRange(openPositions);

        const barMinLow = d3.min(scaleBars, (b) => b.low) ?? 760;
        const barMaxHigh = d3.max(scaleBars, (b) => b.high) ?? 770;
        const minLow = Math.min(barMinLow, openMinPrice);
        const maxHigh = Math.max(barMaxHigh, openMaxPrice);
        const pricePadding = (maxHigh - minLow) * 0.12 || 0.8;

        const yScale = d3
            .scaleLinear()
            .domain([minLow - pricePadding, maxHigh + pricePadding])
            .range([candleHeight, 0]);

        const maxVolume = d3.max(scaleBars, (b) => b.volume) ?? 1;
        const yVolScale = d3
            .scaleLinear()
            .domain([0, maxVolume])
            .range([plotHeight, plotHeight - volumeHeight]);

        drawGridAndAxes(g, yScale, plotWidth, false);
        drawPriceAxis(axisG, yScale);
        drawVolumeBars(g, scaleBars, xScale, yVolScale, plotHeight);
        drawCandlesticks(g, scaleBars, xScale, yScale, setHoveredBar);
        drawOpenPositionLines(g, openPositions, yScale, plotWidth);
        drawTradeMarkers(
            g,
            trades,
            scaleBars,
            xScale,
            yScale,
            plotHeight,
            volumeHeight,
            plotWidth,
            handleToggleTrade,
        );

        const selectedMarkerTrade = selectedTradeRef.current;
        if (selectedMarkerTrade) {
            svg.selectAll<SVGGElement, unknown>('.trade-marker').each(function () {
                const el = d3.select(this);
                const markerTrade = el.datum() as ChartTradeMarker | undefined;
                if (markerTrade) {
                    updateMarkerSelection(el, markerTrade, selectedMarkerTrade);
                }
            });
        }
    }, [
        bars,
        trades,
        openPositions,
        plotWidth,
        height,
        handleToggleTrade,
        visibleRange,
        emptyAssetLabel,
    ]);

    // Fast selection-state toggle effect (preserves SVG DOM without redrawing grid/axes/candles)
    React.useEffect(() => {
        if (!svgRef.current) return;
        const svg = d3.select(svgRef.current);
        svg.selectAll<SVGGElement, unknown>('.trade-marker').each(function () {
            const el = d3.select(this);
            const markerTrade = el.datum() as ChartTradeMarker | undefined;
            if (markerTrade) {
                updateMarkerSelection(el, markerTrade, selectedTrade);
            }
        });
    }, [selectedTrade]);

    const activeDisplay = hoveredBar || lastBar;
    const legendAgents = React.useMemo(() => {
        const seen = new Set<ChartTradeAgent>();
        for (const trade of trades) {
            seen.add(trade.agent === 'Jev' ? 'Jev' : 'auto');
        }
        const ordered: ChartTradeAgent[] = [];
        if (seen.has('auto')) ordered.push('auto');
        if (seen.has('Jev')) ordered.push('Jev');
        return ordered;
    }, [trades]);
    const selectedTradeTimeET = React.useMemo(
        () => (selectedTrade?.time ? formatEasternExactTime(selectedTrade.time) : null),
        [selectedTrade?.time],
    );

    return (
        <div ref={containerRef} className={`flex flex-col gap-2 w-full ${className}`}>
            <ChartHeaderHUD
                tickerLabel={tickerLabel}
                activeDisplay={activeDisplay}
                priceChange={priceChange}
                pctChange={pctChange}
            />
            <TradeMarkerLegend agents={legendAgents} />
            <OpenPositionLegend positions={openPositions} />
            <div className="paper-slot w-full relative flex overflow-hidden">
                <div
                    ref={scrollRef}
                    data-testid="candle-scroll"
                    onScroll={handleScroll}
                    className="min-w-0 flex-1 overflow-x-auto overflow-y-hidden"
                >
                    <svg
                        ref={svgRef}
                        width={svgWidth}
                        height={height}
                        className="block max-w-none"
                    />
                </div>
                <svg
                    ref={axisRef}
                    width={PRICE_AXIS_WIDTH}
                    height={height}
                    className="block shrink-0 border-l border-rule"
                    aria-hidden="true"
                />
            </div>
            {selectedTrade && (
                <div
                    data-testid="selected-trade-slot"
                    className="paper-slot p-2 flex flex-wrap items-center justify-between gap-2 text-xs font-mono"
                >
                    <div className="flex flex-wrap items-center gap-2 min-w-0">
                        <span
                            className={`font-bold px-1.5 py-0.5 text-sm ${selectedActionBadgeClass(selectedTrade.action)}`}
                        >
                            {selectedTrade.action}
                        </span>
                        <span className="text-ink whitespace-nowrap">
                            <strong className="text-muted font-bold">AGENT:</strong>{' '}
                            {selectedTrade.agent === 'Jev' ? 'Jev' : 'auto'}
                        </span>
                        {selectedTrade.shares !== undefined && (
                            <span className="text-ink whitespace-nowrap">
                                <strong className="text-muted font-bold">QTY:</strong>{' '}
                                {isCrypto
                                    ? `${Number(selectedTrade.shares.toFixed(6))} ${tickerLabel}`
                                    : `${selectedTrade.shares} sh`}
                            </span>
                        )}
                        <span className="text-ink whitespace-nowrap">
                            <strong className="text-muted font-bold">PRICE:</strong> $
                            {selectedTrade.price.toFixed(2)}
                        </span>
                        {selectedTrade.shares !== undefined && (
                            <span className="text-ink whitespace-nowrap">
                                <strong className="text-muted font-bold">TOTAL:</strong> $
                                {(selectedTrade.shares * selectedTrade.price).toLocaleString(
                                    'en-US',
                                    {
                                        minimumFractionDigits: 2,
                                        maximumFractionDigits: 2,
                                    },
                                )}
                            </span>
                        )}
                        {selectedTradeTimeET && (
                            <span className="border-l border-rule pl-2 text-muted whitespace-nowrap">
                                {selectedTradeTimeET}
                            </span>
                        )}
                    </div>
                    <Button
                        type="button"
                        variant="outline"
                        colorScheme="neutral"
                        size="sm"
                        aria-label="Close trade details"
                        onClick={() => setSelectedTrade(null)}
                        className="text-xs px-2 py-0.5 cursor-pointer"
                    >
                        ✕
                    </Button>
                </div>
            )}
        </div>
    );
}
