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
    isIntroSweep?: boolean;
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

function ArenaCurveSvg({
    curve,
    fullPoints,
    dateToIndex,
    xForIndex,
    yForValue,
    selectedPortfolioId,
}: {
    curve: ArenaCurveState;
    fullPoints?: Array<{ date: string; excessPct: number }>;
    dateToIndex: Map<string, number>;
    xForIndex: (idx: number) => number;
    yForValue: (val: number) => number;
    selectedPortfolioId: string | null;
}) {
    const pathSource = fullPoints && fullPoints.length > 0 ? fullPoints : curve.points;
    if (pathSource.length === 0 || curve.points.length === 0) return null;
    const coords = pathSource
        .map((pt) => {
            const idx = dateToIndex.get(pt.date);
            return idx === undefined ? null : { x: xForIndex(idx), y: yForValue(pt.excessPct) };
        })
        .filter((pt): pt is { x: number; y: number } => pt !== null);

    const headPoint = curve.points[curve.points.length - 1];
    const headIdx = headPoint ? dateToIndex.get(headPoint.date) : undefined;
    const headCoord =
        headIdx !== undefined
            ? { x: xForIndex(headIdx), y: yForValue(headPoint.excessPct) }
            : coords[coords.length - 1];

    if (coords.length === 0 || !headCoord) return null;
    const dAttr = coords
        .map((pt, i) => `${i === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`)
        .join(' ');
    const isExiting = curve.status === 'exiting';
    const isSelected = selectedPortfolioId === curve.portfolioId;
    const isDimmed = selectedPortfolioId !== null && !isSelected;

    return (
        <g
            data-curve-status={curve.status}
            opacity={isExiting || isDimmed ? 0.25 : 1}
            className="transition-opacity duration-300"
        >
            <path
                d={dAttr}
                fill="none"
                stroke={curve.color.stroke}
                strokeWidth={isSelected ? 3 : isExiting ? 1.5 : 2}
                strokeDasharray={isExiting ? '4 4' : undefined}
                strokeLinecap="square"
                strokeLinejoin="miter"
            />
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
    isIntroSweep = false,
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
    const playheadX = xForIndex(frame.sessionIndex);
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

                        {isIntroSweep ? (
                            <defs>
                                <clipPath id={clipId}>
                                    <rect x={0} y={0} width={playheadX + 4} height={CHART_HEIGHT} />
                                </clipPath>
                            </defs>
                        ) : null}

                        <g clipPath={isIntroSweep ? `url(#${clipId})` : undefined}>
                            {frame.curves.map((curve) => (
                                <ArenaCurveSvg
                                    key={curve.portfolioId}
                                    curve={curve}
                                    fullPoints={
                                        isIntroSweep
                                            ? payload.excessSeries[curve.portfolioId]
                                            : undefined
                                    }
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

            <div
                data-testid="arena-top5-legend"
                className="flex flex-wrap items-center gap-2 min-w-0"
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
                                className="font-mono"
                            >
                                <span
                                    className={`inline-block w-2 h-2 shrink-0 ${curve.color.swatchClass}`}
                                    aria-hidden="true"
                                />
                                <span>
                                    #{curve.trustRank} {curve.name}{' '}
                                    {formatSignedExcess(curve.latestExcessPct)}
                                    {curve.status === 'entering' ? ' [IN]' : ''}
                                </span>
                            </Button>
                        );
                    })}
                {frame.exitingIds.length > 0 ? (
                    <span className="text-xs font-normal font-mono text-voxel-muted whitespace-nowrap">
                        Exited Top 5:{' '}
                        {frame.exitingIds
                            .map((id) => payload.portfolios[id]?.name ?? id.slice(0, 8))
                            .join(', ')}
                    </span>
                ) : null}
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
                        value={frame.sessionIndex}
                        disabled={totalSessions <= 1}
                        onChange={(e) => onScrub(Number.parseInt(e.target.value, 10))}
                        className="w-full accent-accent cursor-pointer"
                    />
                </div>
            </div>
        </section>
    );
}
