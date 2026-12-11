import * as d3 from 'd3';

const AXIS_COLOR = '#94a3b8';

/**
 * Draws the comparison chart's three axes.
 *
 * Tick density follows the measured box, not a viewport band: a 160px plot gets
 * weekly date ticks and three value ticks, a 1100px plot gets six and eight.
 * d3's axis sets `font-size: 10` on the group it draws into — that attribute,
 * not the chart's own text, is what once rendered axis labels at 3.8px — so the
 * size is set explicitly on all three, including the grid whose empty tick
 * labels would otherwise be measured as real ones.
 */
export function drawChartAxes(
    layer: d3.Selection<SVGGElement, unknown, null, undefined>,
    x: d3.ScaleTime<number, number>,
    y: d3.ScaleLinear<number, number>,
    width: number,
    height: number,
): void {
    layer
        .append('g')
        .attr('transform', `translate(0,${height})`)
        .call(
            width < 420
                ? d3.axisBottom(x).ticks(d3.timeWeek.every(1))
                : d3.axisBottom(x).ticks(Math.min(6, Math.max(3, Math.floor(width / 170)))),
        )
        .attr('color', AXIS_COLOR)
        .attr('font-size', 12);

    const yTickCount = Math.max(3, Math.floor(height / 70));

    layer
        .append('g')
        .call(
            d3
                .axisLeft(y)
                .ticks(yTickCount)
                .tickFormat((d) => `${Number(d) > 0 ? '+' : ''}${Number(d).toFixed(1)}%`),
        )
        .attr('color', AXIS_COLOR)
        .attr('font-size', 12);

    layer
        .append('g')
        .attr('class', 'grid')
        .attr('opacity', 0.1)
        .call(
            d3
                .axisLeft(y)
                .ticks(yTickCount)
                .tickSize(-width)
                .tickFormat(() => ''),
        )
        .attr('font-size', 12);
}
