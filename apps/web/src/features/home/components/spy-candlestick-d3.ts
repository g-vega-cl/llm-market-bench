import * as d3 from 'd3';
import type {
    CandlestickBar,
    ChartOpenPosition,
    ChartTradeAgent,
    ChartTradeMarker,
} from './SPYCandlestickChart';

const TRADE_LABEL_FONT_SIZE = 10;
const TRADE_LABEL_LINE_HEIGHT = 16;
const TRADE_LABEL_HEIGHT = 14;

function markerAgent(trade: ChartTradeMarker): ChartTradeAgent {
    return trade.agent === 'Jev' ? 'Jev' : 'auto-go';
}

function isBuySideAction(action: ChartTradeMarker['action']): boolean {
    return action === 'BUY' || action === 'COVER';
}

function markerShapePath(trade: ChartTradeMarker, isSelected: boolean): string {
    if (markerAgent(trade) === 'Jev') {
        return isSelected ? 'M 0,-8 L 8,0 L 0,8 L -8,0 Z' : 'M 0,-6 L 6,0 L 0,6 L -6,0 Z';
    }

    const isBuy = isBuySideAction(trade.action);
    return isBuy
        ? isSelected
            ? 'M -7,10 L 7,10 L 0,-2 Z'
            : 'M -5,8 L 5,8 L 0,-1 Z'
        : isSelected
          ? 'M -7,-10 L 7,-10 L 0,2 Z'
          : 'M -5,-8 L 5,-8 L 0,1 Z';
}

function formatMarkerPrice(price: number): string {
    return `$${price.toLocaleString('en-US', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    })}`;
}

interface MarkerLabel {
    text: string;
    x: number;
    y: number;
}

interface LabelBox {
    left: number;
    right: number;
    top: number;
    bottom: number;
}

function boxesOverlap(a: LabelBox, b: LabelBox): boolean {
    return a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
}

function placeMarkerLabel(
    trade: ChartTradeMarker,
    candleX: number,
    candleY: number,
    plotWidth: number,
    plotHeight: number,
    placedLabels: LabelBox[],
): MarkerLabel {
    const labelMinY = 8;
    const labelMaxY = Math.max(labelMinY, plotHeight - 6);
    const labelText = formatMarkerPrice(trade.price);
    const labelHalfWidth = (labelText.length * TRADE_LABEL_FONT_SIZE * 0.62 + 4) / 2;
    const labelCenterX = Math.max(
        labelHalfWidth + 2,
        Math.min(plotWidth - labelHalfWidth - 2, candleX),
    );
    const isBuy = isBuySideAction(trade.action);
    const baseLabelY = isBuy ? candleY + 22 : candleY - 16;
    const labelDirection = isBuy ? 1 : -1;
    let labelY = Math.max(labelMinY, Math.min(labelMaxY, baseLabelY));
    for (let row = 0; row < 4; row++) {
        const candidateY = Math.max(
            labelMinY,
            Math.min(labelMaxY, baseLabelY + labelDirection * row * TRADE_LABEL_LINE_HEIGHT),
        );
        const box: LabelBox = {
            left: labelCenterX - labelHalfWidth,
            right: labelCenterX + labelHalfWidth,
            top: candidateY - TRADE_LABEL_HEIGHT / 2,
            bottom: candidateY + TRADE_LABEL_HEIGHT / 2,
        };
        if (!placedLabels.some((placed) => boxesOverlap(placed, box))) {
            labelY = candidateY;
            break;
        }
    }
    placedLabels.push({
        left: labelCenterX - labelHalfWidth,
        right: labelCenterX + labelHalfWidth,
        top: labelY - TRADE_LABEL_HEIGHT / 2,
        bottom: labelY + TRADE_LABEL_HEIGHT / 2,
    });
    return { text: labelText, x: labelCenterX - candleX, y: labelY - candleY };
}

export function drawPriceAxis(
    g: d3.Selection<SVGGElement, unknown, null, undefined>,
    yScale: d3.ScaleLinear<number, number>,
) {
    const yTicks = yScale.ticks(5);
    const yAxis = d3
        .axisRight(yScale)
        .tickValues(yTicks)
        .tickFormat((d) => Number(d).toFixed(2));

    g.call(yAxis)
        .call((sel) => sel.select('.domain').remove())
        .selectAll('text')
        .attr('fill', '#5c586e')
        .attr('font-size', '10px')
        .attr('font-family', 'ui-monospace, monospace');
}

export function drawGridAndAxes(
    g: d3.Selection<SVGGElement, unknown, null, undefined>,
    yScale: d3.ScaleLinear<number, number>,
    width: number,
    drawAxis = true,
) {
    const yTicks = yScale.ticks(5);
    g.append('g')
        .selectAll('line.grid-line')
        .data(yTicks)
        .enter()
        .append('line')
        .attr('class', 'grid-line')
        .attr('x1', 0)
        .attr('x2', width)
        .attr('y1', (d) => yScale(d))
        .attr('y2', (d) => yScale(d))
        .attr('stroke', '#e5e0d5')
        .attr('stroke-dasharray', '2,2')
        .attr('stroke-width', 1);

    if (drawAxis) {
        drawPriceAxis(g.append('g').attr('transform', `translate(${width}, 0)`), yScale);
    }
}

export function openPositionColor(agent: ChartTradeAgent): string {
    return agent === 'Jev' ? '#6B3FA0' : '#92400E';
}

export function drawOpenPositionLines(
    g: d3.Selection<SVGGElement, unknown, null, undefined>,
    openPositions: ChartOpenPosition[],
    yScale: d3.ScaleLinear<number, number>,
    plotWidth: number,
) {
    for (const position of openPositions) {
        if (!Number.isFinite(position.price) || position.price <= 0) continue;
        const agentClass = position.agent === 'Jev' ? 'jev' : 'auto-go';
        g.append('line')
            .attr('class', `open-position-line open-position-line--${agentClass}`)
            .attr('data-agent', position.agent)
            .attr('x1', 0)
            .attr('x2', plotWidth)
            .attr('y1', yScale(position.price))
            .attr('y2', yScale(position.price))
            .attr('stroke', openPositionColor(position.agent))
            .attr('stroke-width', 2)
            .attr('stroke-dasharray', '3 4')
            .attr('pointer-events', 'none');
    }
}

export function drawVolumeBars(
    g: d3.Selection<SVGGElement, unknown, null, undefined>,
    bars: CandlestickBar[],
    xScale: d3.ScaleBand<string>,
    yVolScale: d3.ScaleLinear<number, number>,
    plotHeight: number,
) {
    g.selectAll('rect.volume-bar')
        .data(bars)
        .enter()
        .append('rect')
        .attr('class', 'volume-bar')
        .attr('x', (d) => xScale(d.time) ?? 0)
        .attr('y', (d) => yVolScale(d.volume))
        .attr('width', xScale.bandwidth())
        .attr('height', (d) => plotHeight - yVolScale(d.volume))
        .attr('fill', (d) => (d.close >= d.open ? '#bbf7d0' : '#fecaca'))
        .attr('opacity', 0.6);
}

export function drawCandlesticks(
    g: d3.Selection<SVGGElement, unknown, null, undefined>,
    bars: CandlestickBar[],
    xScale: d3.ScaleBand<string>,
    yScale: d3.ScaleLinear<number, number>,
    onHover: (b: CandlestickBar | null) => void,
) {
    g.selectAll('line.candlestick-wick')
        .data(bars)
        .enter()
        .append('line')
        .attr('class', 'candlestick-wick')
        .attr('x1', (d) => (xScale(d.time) ?? 0) + xScale.bandwidth() / 2)
        .attr('x2', (d) => (xScale(d.time) ?? 0) + xScale.bandwidth() / 2)
        .attr('y1', (d) => yScale(d.high))
        .attr('y2', (d) => yScale(d.low))
        .attr('stroke', (d) => (d.close >= d.open ? '#166534' : '#b8371f'))
        .attr('stroke-width', 1.5);

    g.selectAll('rect.candlestick-body')
        .data(bars)
        .enter()
        .append('rect')
        .attr('class', 'candlestick-body')
        .attr('x', (d) => xScale(d.time) ?? 0)
        .attr('y', (d) => yScale(Math.max(d.open, d.close)))
        .attr('width', xScale.bandwidth())
        .attr('height', (d) => Math.max(3, Math.abs(yScale(d.open) - yScale(d.close))))
        .attr('fill', (d) => (d.close >= d.open ? '#166534' : '#b8371f'))
        .attr('stroke', (d) => (d.close >= d.open ? '#48bb78' : '#c53030'))
        .attr('stroke-width', 1)
        .style('cursor', 'crosshair')
        .on('mouseenter', (_, d) => onHover(d))
        .on('mouseleave', () => onHover(null));
}

interface BarTimestamp {
    bar: CandlestickBar;
    timeMs: number;
}

function findBarByTimestamp(tradeMs: number, barTimeList: BarTimestamp[]): CandlestickBar | null {
    if (Number.isNaN(tradeMs)) return null;

    for (const item of barTimeList) {
        if (
            !Number.isNaN(item.timeMs) &&
            tradeMs >= item.timeMs &&
            tradeMs < item.timeMs + 60_000
        ) {
            return item.bar;
        }
    }

    let closestBar: CandlestickBar | null = null;
    let minDiff = 60_000;
    for (const item of barTimeList) {
        if (!Number.isNaN(item.timeMs)) {
            const diff = Math.abs(tradeMs - item.timeMs);
            if (diff < minDiff) {
                minDiff = diff;
                closestBar = item.bar;
            }
        }
    }
    return closestBar;
}

export function matchTradesToBars(
    trades: ChartTradeMarker[],
    bars: CandlestickBar[],
): Map<string, ChartTradeMarker[]> {
    const map = new Map<string, ChartTradeMarker[]>();
    if (!bars.length || !trades.length) return map;

    const barTimeList: BarTimestamp[] = bars.map((b) => ({
        bar: b,
        timeMs: new Date(b.time).getTime(),
    }));

    for (const trade of trades) {
        const exact = bars.find((b) => b.time === trade.time);
        const matched = exact ?? findBarByTimestamp(new Date(trade.time).getTime(), barTimeList);

        if (matched) {
            const existing = map.get(matched.time) ?? [];
            existing.push(trade);
            map.set(matched.time, existing);
        }
    }

    return map;
}

function renderMarker(
    g: d3.Selection<SVGGElement, unknown, null, undefined>,
    trade: ChartTradeMarker,
    candleX: number,
    candleY: number,
    isSelected: boolean,
    label: MarkerLabel,
    onToggleTrade: (trade: ChartTradeMarker) => void,
) {
    const isBuy = isBuySideAction(trade.action);
    const agent = markerAgent(trade);
    const agentClass = agent === 'Jev' ? 'jev' : 'auto-go';
    const markerGroup = g
        .append('g')
        .datum(trade)
        .attr(
            'class',
            `trade-marker trade-marker--${agentClass}${isSelected ? ' is-selected' : ''}`,
        )
        .attr('data-agent', agent)
        .attr('transform', `translate(${candleX}, ${candleY})`)
        .attr('role', 'button')
        .attr('tabindex', 0)
        .attr(
            'aria-label',
            `${agent} ${trade.action} trade at $${trade.price.toFixed(2)}${trade.shares ? ` for ${trade.shares} shares` : ''}`,
        )
        .style('cursor', 'pointer')
        .on('click', (event) => {
            event.stopPropagation();
            onToggleTrade(trade);
        })
        .on('keydown', (event: KeyboardEvent) => {
            if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                event.stopPropagation();
                onToggleTrade(trade);
            }
        });

    // 24x24 hit target to ensure accessible click/touch target size (WCAG 2.5.5)
    markerGroup
        .append('rect')
        .attr('x', -12)
        .attr('y', -12)
        .attr('width', 24)
        .attr('height', 24)
        .attr('fill', 'transparent');

    markerGroup
        .append('path')
        .attr('d', markerShapePath(trade, isSelected))
        .attr('fill', isBuy ? '#166534' : '#b8371f')
        .attr('stroke', isSelected ? '#92400e' : '#ffffff')
        .attr('stroke-width', isSelected ? 2.5 : 1.5);

    markerGroup
        .append('text')
        .attr('class', 'trade-marker-price')
        .attr('x', label.x)
        .attr('y', label.y)
        .attr('text-anchor', 'middle')
        .attr('dominant-baseline', 'middle')
        .attr('font-family', 'ui-monospace, monospace')
        .attr('font-size', `${TRADE_LABEL_FONT_SIZE}px`)
        .attr('fill', '#5c586e')
        .text(label.text);
}

export function updateMarkerSelection(
    el: d3.Selection<SVGGElement, unknown, null, undefined>,
    markerTrade: ChartTradeMarker,
    selectedTrade: ChartTradeMarker | null,
) {
    const isSelected =
        selectedTrade !== null &&
        (selectedTrade.id && markerTrade.id
            ? selectedTrade.id === markerTrade.id
            : selectedTrade.time === markerTrade.time &&
              selectedTrade.action === markerTrade.action &&
              selectedTrade.price === markerTrade.price);

    el.classed('is-selected', isSelected);
    el.select('path')
        .attr('d', markerShapePath(markerTrade, isSelected))
        .attr('stroke', isSelected ? '#92400e' : '#ffffff')
        .attr('stroke-width', isSelected ? 2.5 : 1.5);
}

export function drawTradeMarkers(
    g: d3.Selection<SVGGElement, unknown, null, undefined>,
    trades: ChartTradeMarker[],
    bars: CandlestickBar[],
    xScale: d3.ScaleBand<string>,
    yScale: d3.ScaleLinear<number, number>,
    plotHeight: number,
    volumeHeight: number,
    plotWidth: number,
    onToggleTrade: (trade: ChartTradeMarker) => void,
) {
    const tradesByBar = matchTradesToBars(trades, bars);
    const minY = 14;
    const maxY = Math.max(minY, plotHeight - volumeHeight - 14);
    const placedLabels: LabelBox[] = [];

    for (const [barTime, barTrades] of tradesByBar.entries()) {
        const xPos = xScale(barTime);
        if (xPos === undefined) continue;

        const matchingBar = bars.find((b) => b.time === barTime);
        if (!matchingBar) continue;

        const candleCenterX = xPos + xScale.bandwidth() / 2;
        const count = barTrades.length;

        barTrades.forEach((trade, index) => {
            let candleX = candleCenterX;
            if (count > 1) {
                const step = Math.max(14, Math.min(18, xScale.bandwidth() * 0.7));
                const maxSpread = (count - 1) * step;
                candleX = candleCenterX - maxSpread / 2 + index * step;
            }

            const isBuy = isBuySideAction(trade.action);
            const rawCandleY = isBuy ? yScale(matchingBar.low) + 12 : yScale(matchingBar.high) - 12;
            const candleY = Math.max(minY, Math.min(maxY, rawCandleY));

            const label = placeMarkerLabel(
                trade,
                candleX,
                candleY,
                plotWidth,
                plotHeight,
                placedLabels,
            );
            renderMarker(g, trade, candleX, candleY, false, label, onToggleTrade);
        });
    }
}
