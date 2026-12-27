import type { ArenaPayload } from '@llm-market-bench/database';
import * as React from 'react';
import {
    type ArenaCurveState,
    type ArenaFrame,
    MUTED_SERIES_COLOR,
    SELECTED_MUTED_STROKE,
    type SpyBenchmarkPoint,
} from '../lib/arena-timeline';

export const CHART_HEIGHT = 336;
export const PAD_LEFT = 54;
export const PAD_RIGHT = 66;
export const PAD_TOP = 16;
export const EXCESS_BOTTOM = 216;
export const SPY_STRIP_TOP = 242;
export const SPY_STRIP_BOTTOM = 304;
export const X_AXIS_Y = 326;
export const ENDPOINT_PILL_WIDTH = 56;
export const ENDPOINT_PILL_HEIGHT = 16;
export const ENDPOINT_PILL_MIN_GAP = 18;

interface PlotCoord {
    idx: number;
    x: number;
    y: number;
    value: number;
}

export function formatSignedPct(value: number | null): string {
    if (value === null || !Number.isFinite(value)) return '—';
    const rounded = Math.round(value * 10) / 10;
    const sign = rounded >= 0 ? '+' : '-';
    return `${sign}${Math.abs(rounded).toFixed(1)}%`;
}

export function resolveInterpolatedHeadCoord(
    coords: PlotCoord[],
    playheadProgress: number,
    shouldInterpolate: boolean,
): PlotCoord {
    const lastCoord = coords[coords.length - 1];
    if (!shouldInterpolate) return lastCoord;

    let prevIdx = -1;
    for (let i = 0; i < coords.length; i++) {
        if (coords[i].idx <= playheadProgress) {
            prevIdx = i;
        } else {
            break;
        }
    }
    if (prevIdx < 0) return coords[0];

    const prevPt = coords[prevIdx];
    const nextPt = coords[prevIdx + 1];
    if (!nextPt || nextPt.idx <= prevPt.idx) return prevPt;

    const t = Math.max(0, Math.min(1, (playheadProgress - prevPt.idx) / (nextPt.idx - prevPt.idx)));
    return {
        idx: playheadProgress,
        x: prevPt.x + (nextPt.x - prevPt.x) * t,
        y: prevPt.y + (nextPt.y - prevPt.y) * t,
        value: prevPt.value + (nextPt.value - prevPt.value) * t,
    };
}

export function buildCurveCoords<T extends { date: string }>(
    pathSource: T[],
    getValue: (pt: T) => number,
    dateToIndex: Map<string, number>,
    xForIndex: (idx: number) => number,
    yForValue: (val: number) => number,
): PlotCoord[] {
    const coords: PlotCoord[] = [];
    for (const pt of pathSource) {
        const idx = dateToIndex.get(pt.date);
        if (idx !== undefined) {
            const value = getValue(pt);
            coords.push({ idx, x: xForIndex(idx), y: yForValue(value), value });
        }
    }
    return coords;
}

function resolveCurveAppearance(
    curve: ArenaCurveState,
    selectedPortfolioId: string | null,
    isSwapDwelling: boolean,
) {
    const isExiting = curve.status === 'exiting';
    const isEntering = curve.status === 'entering';
    const isSelected = selectedPortfolioId === curve.portfolioId;
    const isDimmed = selectedPortfolioId !== null && !isSelected;
    const isBackground = !isExiting && curve.trustRank !== null && curve.trustRank > 5;

    let groupOpacity = 1;
    if (isDimmed) groupOpacity = isBackground ? 0.12 : 0.25;
    else if (isExiting) groupOpacity = isSwapDwelling ? 0.7 : 0.3;
    else if (isBackground) groupOpacity = isSelected ? 1 : 0.35;

    let strokeWidth = 2;
    if (isSelected || (isEntering && isSwapDwelling)) strokeWidth = isBackground ? 2.5 : 3;
    else if (isExiting) strokeWidth = 1.5;
    else if (isBackground) strokeWidth = 1.1;

    const strokeColor = isBackground && isSelected ? SELECTED_MUTED_STROKE : curve.color.stroke;

    return {
        isExiting,
        isBackground,
        groupOpacity,
        strokeWidth,
        strokeColor,
        showExitPing: isExiting && isSwapDwelling,
        headFill: isExiting && isSwapDwelling ? '#b8371f' : strokeColor,
    };
}

export function ArenaCurveSvg({
    curve,
    fullPoints,
    playheadProgress,
    clipPathId,
    dateToIndex,
    xForIndex,
    yForValue,
    selectedPortfolioId,
    isSwapDwelling,
    svgWidth,
}: {
    curve: ArenaCurveState;
    fullPoints?: Array<{ date: string; excessPct: number }>;
    playheadProgress: number;
    clipPathId?: string;
    dateToIndex: Map<string, number>;
    xForIndex: (idx: number) => number;
    yForValue: (val: number) => number;
    selectedPortfolioId: string | null;
    isSwapDwelling: boolean;
    svgWidth: number;
}) {
    const style = resolveCurveAppearance(curve, selectedPortfolioId, isSwapDwelling);
    const shouldInterpolate = Boolean(fullPoints?.length && !style.isExiting);
    const pathSource = shouldInterpolate && fullPoints ? fullPoints : curve.points;
    if (pathSource.length === 0 || curve.points.length === 0) return null;

    const coords = buildCurveCoords(
        pathSource,
        (pt) => pt.excessPct,
        dateToIndex,
        xForIndex,
        yForValue,
    );
    if (coords.length === 0) return null;

    const headCoord = resolveInterpolatedHeadCoord(coords, playheadProgress, shouldInterpolate);
    const dAttr = coords
        .map((pt, i) => `${i === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`)
        .join(' ');
    const outLabelX = Math.min(headCoord.x + 7, svgWidth - PAD_RIGHT - 34);

    return (
        <g
            data-curve-status={curve.status}
            opacity={style.groupOpacity}
            className="arena-curve-fade"
        >
            <g clipPath={clipPathId && !style.isExiting ? `url(#${clipPathId})` : undefined}>
                <path
                    d={dAttr}
                    fill="none"
                    stroke={style.strokeColor}
                    strokeWidth={style.strokeWidth}
                    strokeDasharray={style.isExiting ? '4 4' : undefined}
                    strokeLinecap="square"
                    strokeLinejoin="miter"
                />
            </g>
            {style.showExitPing ? (
                <g>
                    <rect
                        className="arena-exit-ping"
                        x={headCoord.x - 7}
                        y={headCoord.y - 7}
                        width={14}
                        height={14}
                        fill="none"
                        stroke="#b8371f"
                        strokeWidth={1.5}
                    />
                    <text
                        x={outLabelX}
                        y={headCoord.y + 4}
                        fill="#b8371f"
                        fontSize={12}
                        fontFamily="JetBrains Mono, monospace"
                        fontWeight={500}
                    >
                        [OUT]
                    </text>
                </g>
            ) : null}
            {!style.isBackground || selectedPortfolioId === curve.portfolioId ? (
                <rect
                    x={headCoord.x - 3}
                    y={headCoord.y - 3}
                    width={6}
                    height={6}
                    fill={style.headFill}
                    stroke="#ffffff"
                    strokeWidth={1.5}
                />
            ) : null}
        </g>
    );
}

export function ArenaSpySubStripSvg({
    spySeries,
    currentDate,
    dateToIndex,
    xForIndex,
    playheadProgress,
    clipPathId,
    svgWidth,
}: {
    spySeries: SpyBenchmarkPoint[];
    currentDate: string;
    dateToIndex: Map<string, number>;
    xForIndex: (idx: number) => number;
    playheadProgress: number;
    clipPathId?: string;
    svgWidth: number;
}) {
    const stripH = SPY_STRIP_BOTTOM - SPY_STRIP_TOP;
    const values = spySeries.map((pt) => pt.cumReturnPct);
    const minVal = Math.min(0, ...values);
    const maxVal = Math.max(0, ...values);
    const pad = Math.max(0.5, (maxVal - minVal) * 0.15);
    const yMin = minVal - pad;
    const yMax = maxVal + pad;
    const span = Math.max(0.5, yMax - yMin);
    const yForSpy = (val: number) => SPY_STRIP_TOP + ((yMax - val) / span) * stripH;

    const visibleSpy =
        !clipPathId && currentDate ? spySeries.filter((pt) => pt.date <= currentDate) : spySeries;
    const coords = buildCurveCoords(
        visibleSpy,
        (pt) => pt.cumReturnPct,
        dateToIndex,
        xForIndex,
        yForSpy,
    );
    const zeroSpyY = yForSpy(0);

    if (coords.length === 0) {
        return (
            <g data-testid="arena-spy-strip">
                <line
                    x1={PAD_LEFT}
                    y1={zeroSpyY}
                    x2={svgWidth - PAD_RIGHT}
                    y2={zeroSpyY}
                    stroke="#e5e0d5"
                    strokeDasharray="3 3"
                    strokeWidth={1}
                />
                <text
                    x={PAD_LEFT + 6}
                    y={SPY_STRIP_TOP + 14}
                    fill="#5c586e"
                    fontSize={12}
                    fontFamily="JetBrains Mono, monospace"
                >
                    SPY ACTUAL: benchmark series pending
                </text>
            </g>
        );
    }

    const headCoord = resolveInterpolatedHeadCoord(coords, playheadProgress, true);
    const dAttr = coords
        .map((pt, i) => `${i === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`)
        .join(' ');
    const areaAttr = `${dAttr} L ${coords[coords.length - 1].x.toFixed(1)} ${zeroSpyY.toFixed(1)} L ${coords[0].x.toFixed(1)} ${zeroSpyY.toFixed(1)} Z`;

    return (
        <g data-testid="arena-spy-strip">
            <line
                x1={PAD_LEFT}
                y1={zeroSpyY}
                x2={svgWidth - PAD_RIGHT}
                y2={zeroSpyY}
                stroke="#e5e0d5"
                strokeDasharray="3 3"
                strokeWidth={1}
            />
            <g clipPath={clipPathId ? `url(#${clipPathId})` : undefined}>
                <path d={areaAttr} fill="#2b5b84" fillOpacity={0.14} />
                <path
                    d={dAttr}
                    fill="none"
                    stroke="#2b5b84"
                    strokeWidth={1.75}
                    strokeLinecap="square"
                    strokeLinejoin="miter"
                />
            </g>
            <rect
                x={headCoord.x - 2.5}
                y={headCoord.y - 2.5}
                width={5}
                height={5}
                fill="#2b5b84"
                stroke="#ffffff"
                strokeWidth={1}
            />
        </g>
    );
}

export interface EndpointPillInput {
    portfolioId: string;
    headX: number;
    rawY: number;
    excessPct: number;
    fill: string;
    isDimmed: boolean;
}

export interface EndpointPillLayout extends EndpointPillInput {
    y: number;
}

export function layoutEndpointPills(
    items: EndpointPillInput[],
    minY: number = PAD_TOP + ENDPOINT_PILL_HEIGHT / 2,
    maxY: number = EXCESS_BOTTOM - ENDPOINT_PILL_HEIGHT / 2,
    minGap: number = ENDPOINT_PILL_MIN_GAP,
): EndpointPillLayout[] {
    if (items.length === 0) return [];
    const sorted = [...items]
        .sort((a, b) => a.rawY - b.rawY || a.portfolioId.localeCompare(b.portfolioId))
        .map((item) => ({ ...item, y: item.rawY }));

    for (let i = 0; i < sorted.length; i++) {
        const floor = i === 0 ? minY : sorted[i - 1].y + minGap;
        if (sorted[i].y < floor) sorted[i].y = floor;
    }

    const lastIdx = sorted.length - 1;
    if (sorted[lastIdx].y > maxY) {
        sorted[lastIdx].y = maxY;
        for (let i = lastIdx - 1; i >= 0; i--) {
            const ceil = sorted[i + 1].y - minGap;
            if (sorted[i].y > ceil) sorted[i].y = ceil;
        }
    }

    for (let i = 0; i < sorted.length; i++) {
        if (sorted[i].y < minY) sorted[i].y = minY;
    }

    return sorted;
}

function ArenaEndpointPillsSvg({
    payload,
    frame,
    showSubSession,
    effectiveProgress,
    dateToIndex,
    xForIndex,
    yForValue,
    selectedPortfolioId,
    svgWidth,
}: {
    payload: ArenaPayload;
    frame: ArenaFrame;
    showSubSession: boolean;
    effectiveProgress: number;
    dateToIndex: Map<string, number>;
    xForIndex: (idx: number) => number;
    yForValue: (val: number) => number;
    selectedPortfolioId: string | null;
    svgWidth: number;
}) {
    const inputs: EndpointPillInput[] = [];
    for (const curve of frame.curves) {
        if (curve.status === 'exiting') continue;
        const isTop5 = curve.trustRank === null || curve.trustRank <= 5;
        const isSelected = selectedPortfolioId === curve.portfolioId;
        if (!isTop5 && !isSelected) continue;
        const fullPoints = showSubSession ? payload.excessSeries[curve.portfolioId] : undefined;
        const shouldInterpolate = Boolean(fullPoints?.length);
        const pathSource = shouldInterpolate && fullPoints ? fullPoints : curve.points;
        if (pathSource.length === 0 || curve.points.length === 0) continue;

        const coords = buildCurveCoords(
            pathSource,
            (pt) => pt.excessPct,
            dateToIndex,
            xForIndex,
            yForValue,
        );
        if (coords.length === 0) continue;
        const headCoord = resolveInterpolatedHeadCoord(
            coords,
            effectiveProgress,
            shouldInterpolate,
        );
        inputs.push({
            portfolioId: curve.portfolioId,
            headX: headCoord.x,
            rawY: headCoord.y,
            excessPct: headCoord.value,
            fill:
                curve.color.stroke === MUTED_SERIES_COLOR.stroke
                    ? SELECTED_MUTED_STROKE
                    : curve.color.stroke,
            isDimmed: selectedPortfolioId !== null && !isSelected,
        });
    }

    const pills = layoutEndpointPills(inputs);
    if (pills.length === 0) return null;

    const pillX = svgWidth - ENDPOINT_PILL_WIDTH - 2;
    const halfH = ENDPOINT_PILL_HEIGHT / 2;

    return (
        <g data-testid="arena-endpoint-pills">
            {pills.map((pill) => (
                <g
                    key={pill.portfolioId}
                    data-endpoint-pill={pill.portfolioId}
                    data-pill-y={pill.y.toFixed(1)}
                    opacity={pill.isDimmed ? 0.25 : 1}
                    className="arena-curve-fade"
                >
                    {Math.abs(pill.y - pill.rawY) > 2 ? (
                        <line
                            x1={pill.headX + 4}
                            y1={pill.rawY}
                            x2={pillX - 2}
                            y2={pill.y}
                            stroke={pill.fill}
                            strokeWidth={1}
                            strokeOpacity={0.55}
                        />
                    ) : null}
                    <rect
                        x={pillX}
                        y={pill.y - halfH}
                        width={ENDPOINT_PILL_WIDTH}
                        height={ENDPOINT_PILL_HEIGHT}
                        rx={3}
                        fill={pill.fill}
                    />
                    <text
                        x={pillX + ENDPOINT_PILL_WIDTH / 2}
                        y={pill.y + 4}
                        fill="#fdfcf9"
                        fontSize={12}
                        fontFamily="JetBrains Mono, monospace"
                        textAnchor="middle"
                    >
                        {formatSignedPct(pill.excessPct)}
                    </text>
                </g>
            ))}
        </g>
    );
}

export function ArenaPlotCanvas({
    svgWidth,
    plotW,
    totalSessions,
    payload,
    frame,
    spySeries,
    yTicks,
    xTicks,
    dateToIndex,
    xForIndex,
    yForValue,
    effectiveProgress,
    showSubSession,
    selectedPortfolioId,
    isSwapDwelling,
    onScrub,
}: {
    svgWidth: number;
    plotW: number;
    totalSessions: number;
    payload: ArenaPayload;
    frame: ArenaFrame;
    spySeries: SpyBenchmarkPoint[];
    yTicks: number[];
    xTicks: Array<{ idx: number; label: string }>;
    dateToIndex: Map<string, number>;
    xForIndex: (idx: number) => number;
    yForValue: (val: number) => number;
    effectiveProgress: number;
    showSubSession: boolean;
    selectedPortfolioId: string | null;
    isSwapDwelling: boolean;
    onScrub: (sessionIndex: number) => void;
}) {
    const clipId = React.useId();
    const draggingRef = React.useRef(false);
    const zeroY = yForValue(0);
    const playheadX = xForIndex(effectiveProgress);
    const clipActive = showSubSession || effectiveProgress < Math.max(0, totalSessions - 1) - 1e-6;
    const spyCoords = buildCurveCoords(
        clipActive || !frame.currentDate
            ? spySeries
            : spySeries.filter((pt) => pt.date <= frame.currentDate),
        (pt) => pt.cumReturnPct,
        dateToIndex,
        xForIndex,
        () => 0,
    );
    const liveSpyPct =
        spyCoords.length > 0
            ? resolveInterpolatedHeadCoord(spyCoords, effectiveProgress, true).value
            : null;

    const scrubFromClientX = (clientX: number, target: SVGSVGElement) => {
        if (totalSessions <= 1) return;
        const rect = target.getBoundingClientRect();
        if (rect.width <= 0) return;
        const relX = ((clientX - rect.left) / rect.width) * svgWidth - PAD_LEFT;
        const ratio = Math.max(0, Math.min(1, relX / plotW));
        onScrub(Math.round(ratio * (totalSessions - 1)));
    };

    const releaseDrag = (e: React.PointerEvent<SVGSVGElement>) => {
        draggingRef.current = false;
        if (e.currentTarget.hasPointerCapture?.(e.pointerId)) {
            e.currentTarget.releasePointerCapture?.(e.pointerId);
        }
    };

    return (
        <svg
            data-testid="portfolio-comparison-svg"
            width={svgWidth}
            height={CHART_HEIGHT}
            viewBox={`0 0 ${svgWidth} ${CHART_HEIGHT}`}
            className="w-full block select-none cursor-crosshair touch-none"
            role="img"
            aria-label="180-day live portfolio excess return against SPY benchmark"
            onPointerDown={(e) => {
                if (e.button !== 0) return;
                draggingRef.current = true;
                e.currentTarget.setPointerCapture?.(e.pointerId);
                scrubFromClientX(e.clientX, e.currentTarget);
            }}
            onPointerMove={(e) => {
                if (!draggingRef.current) return;
                scrubFromClientX(e.clientX, e.currentTarget);
            }}
            onPointerUp={releaseDrag}
            onPointerCancel={releaseDrag}
            onLostPointerCapture={releaseDrag}
        >
            {yTicks.map((tick) => {
                const y = yForValue(tick);
                return (
                    <g key={tick}>
                        <line
                            x1={PAD_LEFT}
                            y1={y}
                            x2={svgWidth - PAD_RIGHT}
                            y2={y}
                            stroke="#e5e0d5"
                            strokeWidth={1}
                            strokeDasharray="3 3"
                        />
                        <text
                            x={PAD_LEFT - 6}
                            y={y + 4}
                            fill="#5c586e"
                            fontSize={12}
                            fontFamily="JetBrains Mono, monospace"
                            textAnchor="end"
                        >
                            {tick > 0 ? `+${tick}%` : `${tick}%`}
                        </text>
                    </g>
                );
            })}

            <line
                x1={PAD_LEFT}
                y1={zeroY}
                x2={svgWidth - PAD_RIGHT}
                y2={zeroY}
                stroke="#5c586e"
                strokeWidth={1.75}
                strokeDasharray="5 4"
            />

            {xTicks.map((tick, idx) => (
                <text
                    key={tick.idx}
                    x={xForIndex(tick.idx)}
                    y={X_AXIS_Y}
                    fill="#5c586e"
                    fontSize={12}
                    fontFamily="JetBrains Mono, monospace"
                    textAnchor={idx === 0 ? 'start' : idx === xTicks.length - 1 ? 'end' : 'middle'}
                >
                    {tick.label}
                </text>
            ))}

            {clipActive ? (
                <defs>
                    <clipPath id={clipId}>
                        <rect x={0} y={0} width={Math.max(0, playheadX)} height={CHART_HEIGHT} />
                    </clipPath>
                </defs>
            ) : null}

            <g>
                {[...frame.curves]
                    .sort((a, b) => {
                        const selA = a.portfolioId === selectedPortfolioId ? 2 : 0;
                        const selB = b.portfolioId === selectedPortfolioId ? 2 : 0;
                        const topA = a.trustRank !== null && a.trustRank <= 5 ? 1 : 0;
                        const topB = b.trustRank !== null && b.trustRank <= 5 ? 1 : 0;
                        return topA + selA - (topB + selB);
                    })
                    .map((curve) => (
                        <ArenaCurveSvg
                            key={curve.portfolioId}
                            curve={curve}
                            fullPoints={
                                showSubSession ? payload.excessSeries[curve.portfolioId] : undefined
                            }
                            playheadProgress={effectiveProgress}
                            clipPathId={clipActive ? clipId : undefined}
                            dateToIndex={dateToIndex}
                            xForIndex={xForIndex}
                            yForValue={yForValue}
                            selectedPortfolioId={selectedPortfolioId}
                            isSwapDwelling={isSwapDwelling}
                            svgWidth={svgWidth}
                        />
                    ))}
            </g>

            <line
                x1={PAD_LEFT}
                y1={EXCESS_BOTTOM + 14}
                x2={svgWidth - PAD_RIGHT}
                y2={EXCESS_BOTTOM + 14}
                stroke="#e5e0d5"
                strokeWidth={1}
            />

            <ArenaSpySubStripSvg
                spySeries={spySeries}
                currentDate={frame.currentDate}
                dateToIndex={dateToIndex}
                xForIndex={xForIndex}
                playheadProgress={effectiveProgress}
                clipPathId={clipActive ? clipId : undefined}
                svgWidth={svgWidth}
            />

            <line
                x1={playheadX}
                y1={PAD_TOP}
                x2={playheadX}
                y2={SPY_STRIP_BOTTOM}
                stroke="#1e1b2e"
                strokeWidth={1.5}
                strokeOpacity={0.85}
            />

            <ArenaEndpointPillsSvg
                payload={payload}
                frame={frame}
                showSubSession={showSubSession}
                effectiveProgress={effectiveProgress}
                dateToIndex={dateToIndex}
                xForIndex={xForIndex}
                yForValue={yForValue}
                selectedPortfolioId={selectedPortfolioId}
                svgWidth={svgWidth}
            />

            {liveSpyPct !== null ? (
                <g data-testid="arena-spy-readout">
                    <rect
                        x={PAD_LEFT + 4}
                        y={SPY_STRIP_TOP + 2}
                        width={Math.min(142, Math.max(0, plotW - 6))}
                        height={14}
                        fill="#ffffff"
                        fillOpacity={0.94}
                    />
                    <text
                        x={PAD_LEFT + 8}
                        y={SPY_STRIP_TOP + 13}
                        fill={liveSpyPct >= 0 ? '#166534' : '#b8371f'}
                        fontSize={12}
                        fontFamily="JetBrains Mono, monospace"
                    >
                        SPY ACTUAL {formatSignedPct(liveSpyPct)}
                    </text>
                </g>
            ) : null}
        </svg>
    );
}
