import type { ArenaPayload, PortfolioTrustAudit } from '@llm-market-bench/database';
import { Badge, Button } from '@llm-market-bench/ui-design-system';
import * as React from 'react';
import { useChartFrameSize } from '~/features/portfolios/lib/use-chart-frame-size';
import type { ArenaCurveState, ArenaFrame } from '../lib/arena-timeline';
import { summarizeSignificance } from '../lib/significance-summary';

interface ArenaChartPanelProps {
    payload: ArenaPayload;
    frame: ArenaFrame;
    trustAudits: Record<string, PortfolioTrustAudit>;
    isPlaying: boolean;
    playheadProgress?: number;
    speed: 1 | 2 | 5;
    selectedPortfolioId: string | null;
    onTogglePlay: () => void;
    onCycleSpeed: () => void;
    onScrub: (sessionIndex: number) => void;
    onSelectPortfolio: (portfolioId: string | null) => void;
}

const CHART_HEIGHT = 280;
const PAD_LEFT = 46;
const PAD_RIGHT = 14;
const PAD_TOP = 16;
const PAD_BOTTOM = 28;

function formatSignedExcess(value: number | null): string {
    if (value === null || !Number.isFinite(value)) return '—';
    const rounded = Math.round(value * 10) / 10;
    const sign = rounded >= 0 ? '+' : '-';
    return `${sign}${Math.abs(rounded).toFixed(1)}%`;
}

function formatShortDate(isoDate: string): string {
    if (!isoDate || isoDate.length < 10) return isoDate;
    const [year, month, day] = isoDate.slice(0, 10).split('-').map(Number);
    if (!year || !month || !day) return isoDate;
    const d = new Date(Date.UTC(year, month - 1, day));
    return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
}

interface PlotCoord {
    idx: number;
    x: number;
    y: number;
}

function resolveInterpolatedHeadCoord(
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
    };
}

function buildCurveCoords(
    pathSource: Array<{ date: string; excessPct: number }>,
    dateToIndex: Map<string, number>,
    xForIndex: (idx: number) => number,
    yForValue: (val: number) => number,
): PlotCoord[] {
    const coords: PlotCoord[] = [];
    for (const pt of pathSource) {
        const idx = dateToIndex.get(pt.date);
        if (idx !== undefined) {
            coords.push({ idx, x: xForIndex(idx), y: yForValue(pt.excessPct) });
        }
    }
    return coords;
}

function ArenaCurveSvg({
    curve,
    fullPoints,
    playheadProgress,
    clipPathId,
    dateToIndex,
    xForIndex,
    yForValue,
    selectedPortfolioId,
}: {
    curve: ArenaCurveState;
    fullPoints?: Array<{ date: string; excessPct: number }>;
    playheadProgress: number;
    clipPathId?: string;
    dateToIndex: Map<string, number>;
    xForIndex: (idx: number) => number;
    yForValue: (val: number) => number;
    selectedPortfolioId: string | null;
}) {
    const isExiting = curve.status === 'exiting';
    const shouldInterpolate = Boolean(fullPoints?.length && !isExiting);
    const pathSource = shouldInterpolate && fullPoints ? fullPoints : curve.points;
    if (pathSource.length === 0 || curve.points.length === 0) return null;

    const coords = buildCurveCoords(pathSource, dateToIndex, xForIndex, yForValue);
    if (coords.length === 0) return null;

    const headCoord = resolveInterpolatedHeadCoord(coords, playheadProgress, shouldInterpolate);
    const dAttr = coords
        .map((pt, i) => `${i === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`)
        .join(' ');
    const isSelected = selectedPortfolioId === curve.portfolioId;
    const isDimmed = selectedPortfolioId !== null && !isSelected;

    return (
        <g
            data-curve-status={curve.status}
            opacity={isExiting || isDimmed ? 0.25 : 1}
            className="transition-opacity duration-300"
        >
            <g clipPath={clipPathId && !isExiting ? `url(#${clipPathId})` : undefined}>
                <path
                    d={dAttr}
                    fill="none"
                    stroke={curve.color.stroke}
                    strokeWidth={isSelected ? 3 : isExiting ? 1.5 : 2}
                    strokeDasharray={isExiting ? '4 4' : undefined}
                    strokeLinecap="square"
                    strokeLinejoin="miter"
                />
            </g>
            <rect
                x={headCoord.x - 3}
                y={headCoord.y - 3}
                width={6}
                height={6}
                fill={curve.color.stroke}
                stroke="#101713"
                strokeWidth={1.5}
            />
        </g>
    );
}

function buildXTicks(sessions: string[]): Array<{ idx: number; label: string }> {
    const total = sessions.length;
    if (total === 0) return [];
    if (total === 1) return [{ idx: 0, label: formatShortDate(sessions[0]) }];
    if (total === 2) {
        return [
            { idx: 0, label: formatShortDate(sessions[0]) },
            { idx: 1, label: formatShortDate(sessions[1]) },
        ];
    }
    const mid = Math.floor((total - 1) / 2);
    return [
        { idx: 0, label: formatShortDate(sessions[0]) },
        { idx: mid, label: formatShortDate(sessions[mid]) },
        { idx: total - 1, label: formatShortDate(sessions[total - 1]) },
    ];
}

function ArenaSignificanceBanner({
    trustAudits,
}: {
    trustAudits: Record<string, PortfolioTrustAudit>;
}) {
    const sig = React.useMemo(() => summarizeSignificance(trustAudits), [trustAudits]);
    if (!sig) return null;
    const values = Object.values(trustAudits);
    const noEdge = values.filter((a) => a.verdict === 'NO EDGE').length;
    const collecting = values.filter((a) => a.verdict === 'COLLECTING DATA').length;
    const horizon = sig.best.daysNeeded
        ? `(${sig.best.liveDays}/${sig.best.daysNeeded}d)`
        : `(${sig.best.liveDays}d)`;

    return (
        <div
            data-testid="arena-significance-bar"
            className="voxel-trough px-3 py-2 flex flex-wrap items-baseline gap-x-3 gap-y-1 font-mono text-xs font-normal text-voxel-muted min-w-0"
        >
            <span className="text-voxel-ink whitespace-nowrap">
                {sig.promotedCount}/{sig.auditedCount} PROMOTED
            </span>
            <span className="whitespace-nowrap">
                · Leader {formatSignedExcess(sig.best.excessReturnPct)}
            </span>
            <span className="whitespace-nowrap">
                · p_seq {sig.best.pSeq.toFixed(3)} {horizon}
            </span>
            <span className="whitespace-nowrap">· {noEdge} NO EDGE</span>
            <span className="whitespace-nowrap">· {collecting} COLLECTING</span>
        </div>
    );
}

export function ArenaChartPanel({
    payload,
    frame,
    trustAudits,
    isPlaying,
    playheadProgress,
    speed,
    selectedPortfolioId,
    onTogglePlay,
    onCycleSpeed,
    onScrub,
    onSelectPortfolio,
}: ArenaChartPanelProps) {
    const clipId = React.useId();
    const { frameRef, size } = useChartFrameSize();
    const draggingRef = React.useRef(false);
    const svgWidth = size.width > 120 ? size.width : 600;
    const plotW = Math.max(80, svgWidth - PAD_LEFT - PAD_RIGHT);
    const plotH = CHART_HEIGHT - PAD_TOP - PAD_BOTTOM;

    const totalSessions = payload.sessions.length;
    const effectiveProgress =
        playheadProgress !== undefined && Number.isFinite(playheadProgress)
            ? Math.max(0, Math.min(Math.max(0, totalSessions - 1), playheadProgress))
            : frame.sessionIndex;
    const dateToIndex = React.useMemo(() => {
        const map = new Map<string, number>();
        payload.sessions.forEach((d, idx) => {
            map.set(d, idx);
        });
        return map;
    }, [payload.sessions]);

    const xForIndex = (idx: number): number => {
        if (totalSessions <= 1) return PAD_LEFT + plotW;
        return PAD_LEFT + (idx / (totalSessions - 1)) * plotW;
    };

    const yForValue = (val: number): number => {
        const span = Math.max(1, frame.yMax - frame.yMin);
        return PAD_TOP + ((frame.yMax - val) / span) * plotH;
    };

    const scrubFromClientX = (clientX: number, target: SVGSVGElement) => {
        if (totalSessions <= 1) return;
        const rect = target.getBoundingClientRect();
        if (rect.width <= 0) return;
        const relX = ((clientX - rect.left) / rect.width) * svgWidth - PAD_LEFT;
        const ratio = Math.max(0, Math.min(1, relX / plotW));
        onScrub(Math.round(ratio * (totalSessions - 1)));
    };

    const yTicks = React.useMemo(() => {
        const midPos = Math.round((frame.yMax / 2) * 2) / 2;
        const midNeg = Math.round((frame.yMin / 2) * 2) / 2;
        const raw = [frame.yMax, midPos, 0, midNeg, frame.yMin];
        return Array.from(new Set(raw)).sort((a, b) => b - a);
    }, [frame.yMax, frame.yMin]);

    const xTicks = React.useMemo(() => buildXTicks(payload.sessions), [payload.sessions]);
    const zeroY = yForValue(0);
    const playheadX = xForIndex(effectiveProgress);
    const showSubSession = isPlaying || effectiveProgress > frame.sessionIndex + 1e-6;
    const atEnd = totalSessions > 0 && frame.sessionIndex >= totalSessions - 1;
    const playLabel = isPlaying ? 'Pause' : atEnd ? 'Replay' : 'Play';

    return (
        <section
            aria-labelledby="arena-chart-heading"
            className="voxel-card rounded-none p-4 flex flex-col gap-4 h-full min-w-0"
        >
            <div className="flex flex-wrap items-baseline justify-between gap-2 min-w-0">
                <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <h2 id="arena-chart-heading" className="text-sm font-bold text-voxel-ink">
                        90D Top 5 Trustworthy vs SPY
                    </h2>
                    <Badge variant="soft" colorScheme="neutral" size="xs">
                        {totalSessions > 0 ? `${totalSessions} live sessions` : 'Pending history'}
                    </Badge>
                </div>
                <span className="text-xs font-normal font-mono text-voxel-muted whitespace-nowrap">
                    Active excess d_t = r_p - r_SPY
                </span>
            </div>

            <ArenaSignificanceBanner trustAudits={trustAudits} />

            <p className="text-xs font-normal text-voxel-muted min-w-0">
                Ranked by Benchify Trustworthy (statistical proof plus Alpaca receipts, not raw
                return). Higher-return books with shorter samples sit in the audit table below.
            </p>

            <div ref={frameRef} className="voxel-trough p-2 min-w-0">
                {totalSessions === 0 ? (
                    <div className="h-64 flex items-center justify-center text-xs font-normal text-voxel-muted">
                        Awaiting overlapping SPY live sessions.
                    </div>
                ) : (
                    <svg
                        data-testid="portfolio-comparison-svg"
                        width={svgWidth}
                        height={CHART_HEIGHT}
                        viewBox={`0 0 ${svgWidth} ${CHART_HEIGHT}`}
                        className="w-full block select-none cursor-crosshair touch-none"
                        role="img"
                        aria-label="90-day live Top 5 Trustworthy active excess return against SPY"
                        onPointerDown={(e) => {
                            draggingRef.current = true;
                            scrubFromClientX(e.clientX, e.currentTarget);
                        }}
                        onPointerMove={(e) => {
                            if (!draggingRef.current) return;
                            scrubFromClientX(e.clientX, e.currentTarget);
                        }}
                        onPointerUp={() => {
                            draggingRef.current = false;
                        }}
                        onPointerCancel={() => {
                            draggingRef.current = false;
                        }}
                        onPointerLeave={() => {
                            draggingRef.current = false;
                        }}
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
                                        stroke="#26362e"
                                        strokeWidth={1}
                                        strokeDasharray="3 3"
                                    />
                                    <text
                                        x={PAD_LEFT - 6}
                                        y={y + 4}
                                        fill="#9eb0a3"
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
                            stroke="#9eb0a3"
                            strokeWidth={1.5}
                            strokeDasharray="5 4"
                        />

                        {xTicks.map((tick, idx) => (
                            <text
                                key={tick.idx}
                                x={xForIndex(tick.idx)}
                                y={CHART_HEIGHT - 8}
                                fill="#9eb0a3"
                                fontSize={12}
                                fontFamily="JetBrains Mono, monospace"
                                textAnchor={
                                    idx === 0
                                        ? 'start'
                                        : idx === xTicks.length - 1
                                          ? 'end'
                                          : 'middle'
                                }
                            >
                                {tick.label}
                            </text>
                        ))}

                        {showSubSession ? (
                            <defs>
                                <clipPath id={clipId}>
                                    <rect
                                        x={0}
                                        y={0}
                                        width={Math.max(0, playheadX)}
                                        height={CHART_HEIGHT}
                                    />
                                </clipPath>
                            </defs>
                        ) : null}

                        <g>
                            {frame.curves.map((curve) => (
                                <ArenaCurveSvg
                                    key={curve.portfolioId}
                                    curve={curve}
                                    fullPoints={
                                        showSubSession
                                            ? payload.excessSeries[curve.portfolioId]
                                            : undefined
                                    }
                                    playheadProgress={effectiveProgress}
                                    clipPathId={showSubSession ? clipId : undefined}
                                    dateToIndex={dateToIndex}
                                    xForIndex={xForIndex}
                                    yForValue={yForValue}
                                    selectedPortfolioId={selectedPortfolioId}
                                />
                            ))}
                        </g>

                        <rect
                            x={PAD_LEFT + 4}
                            y={zeroY - 18}
                            width={68}
                            height={15}
                            fill="#101713"
                            fillOpacity={0.92}
                        />
                        <text
                            x={PAD_LEFT + 8}
                            y={zeroY - 6}
                            fill="#9eb0a3"
                            fontSize={12}
                            fontFamily="JetBrains Mono, monospace"
                            textAnchor="start"
                        >
                            SPY 0.0%
                        </text>

                        <line
                            x1={playheadX}
                            y1={PAD_TOP}
                            x2={playheadX}
                            y2={CHART_HEIGHT - PAD_BOTTOM}
                            stroke="#f0a830"
                            strokeWidth={1.5}
                            strokeOpacity={0.85}
                        />
                    </svg>
                )}
            </div>

            <div className="flex flex-col gap-2 min-w-0">
                <div
                    data-testid="arena-top5-legend"
                    className="flex flex-wrap items-start content-start gap-2 min-h-32 min-w-0"
                >
                    {frame.curves
                        .filter((c) => c.status !== 'exiting')
                        .map((curve) => {
                            const isSelected = selectedPortfolioId === curve.portfolioId;
                            return (
                                <Button
                                    key={curve.portfolioId}
                                    type="button"
                                    size="sm"
                                    variant={isSelected ? 'solid' : 'outline'}
                                    colorScheme={isSelected ? 'accent' : 'neutral'}
                                    aria-pressed={isSelected}
                                    onClick={() =>
                                        onSelectPortfolio(isSelected ? null : curve.portfolioId)
                                    }
                                    className="font-mono max-w-full"
                                >
                                    <span
                                        className={`inline-block w-2 h-2 shrink-0 ${curve.color.swatchClass}`}
                                        aria-hidden="true"
                                    />
                                    <span className="truncate max-w-64">
                                        #{curve.trustRank} {curve.name}{' '}
                                        {formatSignedExcess(curve.latestExcessPct)}
                                        {curve.status === 'entering' ? ' [IN]' : ''}
                                    </span>
                                </Button>
                            );
                        })}
                </div>
                <p
                    data-testid="arena-exit-status"
                    className="text-xs font-normal font-mono text-voxel-muted truncate min-h-4"
                >
                    {frame.exitingIds.length > 0
                        ? `Exited Top 5: ${frame.exitingIds
                              .map((id) => payload.portfolios[id]?.name ?? id.slice(0, 8))
                              .join(', ')}`
                        : 'Exited Top 5 books remain dashed for one session'}
                </p>
            </div>

            <div className="voxel-trough px-3 py-2 flex flex-wrap items-center gap-3 mt-auto min-w-0">
                <div className="flex items-center gap-2 shrink-0">
                    <Button
                        type="button"
                        size="sm"
                        variant="solid"
                        colorScheme="accent"
                        onClick={onTogglePlay}
                    >
                        {playLabel}
                    </Button>
                    <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        colorScheme="neutral"
                        onClick={onCycleSpeed}
                        className="font-mono"
                    >
                        {speed}x
                    </Button>
                </div>

                <span
                    data-testid="arena-session-readout"
                    className="text-xs font-normal font-mono text-voxel-ink tabular-nums whitespace-nowrap"
                >
                    Session {totalSessions > 0 ? frame.sessionIndex + 1 : 0} / {totalSessions}
                    {frame.currentDate ? ` · ${frame.currentDate}` : ''}
                </span>

                <div className="flex-1 basis-40 flex items-center min-w-0">
                    <label htmlFor="arena-session-scrubber" className="sr-only">
                        Scrub 90-day trading session
                    </label>
                    <input
                        id="arena-session-scrubber"
                        type="range"
                        min={0}
                        max={Math.max(0, totalSessions - 1)}
                        step="any"
                        value={effectiveProgress}
                        disabled={totalSessions <= 1}
                        onChange={(e) => onScrub(Math.round(Number.parseFloat(e.target.value)))}
                        className="w-full accent-accent cursor-pointer"
                    />
                </div>
            </div>
        </section>
    );
}
