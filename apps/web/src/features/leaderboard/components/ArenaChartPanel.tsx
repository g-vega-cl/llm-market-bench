import type { ArenaPayload, PortfolioTrustAudit } from '@llm-market-bench/database';
import { Badge, Button, Skeleton } from '@llm-market-bench/ui-design-system';
import * as React from 'react';
import { useChartFrameSize } from '~/features/portfolios/lib/use-chart-frame-size';
import {
    ARENA_MIN_LIVE_DAYS,
    ARENA_MIN_TRADES,
    type ArenaCurveState,
    type ArenaFrame,
    filterArenaEligibleAudits,
    type SpyBenchmarkPoint,
} from '../lib/arena-timeline';
import {
    formatLedgerMatchPct,
    formatNextVerdictGap,
    summarizeNextVerdict,
    summarizeSignificance,
} from '../lib/significance-summary';
import {
    ArenaPlotCanvas,
    EXCESS_BOTTOM,
    formatSignedPct,
    PAD_LEFT,
    PAD_RIGHT,
    PAD_TOP,
} from './ArenaChartSvg';

interface ArenaChartPanelProps {
    payload: ArenaPayload;
    frame: ArenaFrame;
    spySeries?: SpyBenchmarkPoint[];
    trustAudits: Record<string, PortfolioTrustAudit>;
    isPlaying: boolean;
    isSwapDwelling?: boolean;
    playheadProgress?: number;
    selectedPortfolioId: string | null;
    onTogglePlay: () => void;
    onScrub: (sessionIndex: number) => void;
    onSelectPortfolio: (portfolioId: string | null) => void;
}

function formatShortDate(isoDate: string): string {
    if (!isoDate || isoDate.length < 10) return isoDate;
    const [year, month, day] = isoDate.slice(0, 10).split('-').map(Number);
    if (!year || !month || !day) return isoDate;
    const d = new Date(Date.UTC(year, month - 1, day));
    return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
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
    portfolios,
}: {
    trustAudits: Record<string, PortfolioTrustAudit>;
    portfolios: ArenaPayload['portfolios'];
}) {
    const sig = React.useMemo(() => summarizeSignificance(trustAudits), [trustAudits]);
    const nextVerdict = React.useMemo(() => summarizeNextVerdict(trustAudits), [trustAudits]);
    const eligibleCount = React.useMemo(
        () => filterArenaEligibleAudits(trustAudits).length,
        [trustAudits],
    );
    if (!sig) return null;
    const values = Object.values(trustAudits);
    const noEdge = values.filter((a) => a.verdict === 'NO EDGE').length;
    const collecting = values.filter((a) => a.verdict === 'COLLECTING DATA').length;
    const next = nextVerdict?.next ?? null;
    const nextName = next ? (portfolios[next.portfolioId]?.name ?? next.portfolioId) : null;

    return (
        <div className="voxel-trough px-3 py-2 flex flex-col gap-2 min-w-0 font-mono text-xs font-normal text-voxel-muted">
            <div
                data-testid="arena-significance-bar"
                className="flex flex-wrap items-baseline gap-x-4 gap-y-1 min-w-0"
            >
                <span className="text-voxel-ink whitespace-nowrap">
                    {sig.promotedCount}/{sig.auditedCount} PROMOTED
                </span>
                <span className="text-accent whitespace-nowrap">
                    {eligibleCount}/{sig.auditedCount} cleared Arena bar
                </span>
                <span className="whitespace-nowrap">
                    Leader {formatSignedPct(sig.best.excessReturnPct)}
                </span>
                <span className="whitespace-nowrap">
                    Chance it's luck {sig.best.pSeq.toFixed(3)}
                </span>
                <span className="whitespace-nowrap">{noEdge} NO EDGE</span>
                <span className="whitespace-nowrap">{collecting} COLLECTING</span>
            </div>
            {next && nextName && nextVerdict ? (
                <div
                    data-testid="arena-next-verdict"
                    className="flex flex-wrap items-baseline gap-x-2 gap-y-1 min-w-0 tabular-nums"
                >
                    <span className="flex flex-wrap items-baseline gap-x-1 min-w-0">
                        <span className="text-voxel-ink">
                            Next verdict {formatNextVerdictGap(next)}:
                        </span>
                        <span className="text-accent min-w-0 break-words">{nextName}</span>
                    </span>
                    <span className="flex flex-wrap items-baseline gap-x-2 gap-y-1 min-w-0">
                        <span className="whitespace-nowrap">
                            {next.liveDays}/{ARENA_MIN_LIVE_DAYS} sessions
                        </span>
                        <span className="whitespace-nowrap">
                            {next.totalTrades}/{ARENA_MIN_TRADES} trades
                        </span>
                        <span className="whitespace-nowrap">
                            {formatLedgerMatchPct(next.ledgerMatchPct)} ledger
                        </span>
                        <span className="whitespace-nowrap">
                            {nextVerdict.collectingCount}/{nextVerdict.auditedCount} collecting
                        </span>
                    </span>
                </div>
            ) : null}
        </div>
    );
}

function buildExitStatusText(payload: ArenaPayload, frame: ArenaFrame): string {
    const formatNames = (ids: string[]) =>
        ids.map((id) => payload.portfolios[id]?.name ?? id).join(', ');

    if (frame.exitingIds.length > 0 && frame.enteringIds.length > 0) {
        return `SWAP: OUT ${formatNames(frame.exitingIds)} -> IN ${formatNames(frame.enteringIds)}`;
    }
    if (frame.exitingIds.length > 0) {
        return `Exited Top 5: ${formatNames(frame.exitingIds)}`;
    }
    if (frame.enteringIds.length > 0) {
        return `Entered Top 5: ${formatNames(frame.enteringIds)}`;
    }
    return 'Arena cohort requires >=60 live sessions (~90 cal days), >=10 trades, >=95% independent ledger match since Dec 14';
}

function ArenaLegendGrid({
    activeCurves,
    selectedPortfolioId,
    isSwapDwelling,
    onSelectPortfolio,
    onHoverPortfolio,
}: {
    activeCurves: ArenaCurveState[];
    selectedPortfolioId: string | null;
    isSwapDwelling: boolean;
    onSelectPortfolio: (portfolioId: string | null) => void;
    onHoverPortfolio: (portfolioId: string | null) => void;
}) {
    return (
        <div
            data-testid="arena-top5-legend"
            className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,15rem),1fr))] gap-2 content-start min-w-0"
        >
            {activeCurves.map((curve) => {
                const isSelected = selectedPortfolioId === curve.portfolioId;
                const highlightIn = curve.status === 'entering' && isSwapDwelling;
                const colorScheme = isSelected ? 'accent' : highlightIn ? 'success' : 'neutral';
                return (
                    <Button
                        key={curve.portfolioId}
                        type="button"
                        size="sm"
                        variant={isSelected ? 'solid' : 'outline'}
                        colorScheme={colorScheme}
                        aria-pressed={isSelected}
                        onClick={() => onSelectPortfolio(isSelected ? null : curve.portfolioId)}
                        onPointerEnter={(e) => {
                            if (e.pointerType === 'mouse') onHoverPortfolio(curve.portfolioId);
                        }}
                        onPointerLeave={(e) => {
                            if (e.pointerType === 'mouse') onHoverPortfolio(null);
                        }}
                        className="font-mono w-full min-h-14 !justify-between items-center text-left gap-2"
                    >
                        <span className="flex items-center gap-2 min-w-0">
                            <span
                                className={`inline-block w-2 h-2 shrink-0 ${curve.color.swatchClass}`}
                                aria-hidden="true"
                            />
                            <span className="break-words text-left">
                                #{curve.trustRank} {curve.name}
                            </span>
                        </span>
                        <span
                            className={`shrink-0 whitespace-nowrap tabular-nums ${
                                (curve.latestExcessPct ?? 0) >= 0 ? 'text-success' : 'text-danger'
                            }`}
                        >
                            {formatSignedPct(curve.latestExcessPct)}
                            {curve.status === 'entering' ? ' [IN]' : ''}
                        </span>
                    </Button>
                );
            })}
        </div>
    );
}

function playButtonLabel(isPlaying: boolean, atEnd: boolean): string {
    if (isPlaying) return 'Pause';
    return atEnd ? 'Replay 180D' : 'Play';
}

export function ArenaChartPanel({
    payload,
    frame,
    spySeries = [],
    trustAudits,
    isPlaying,
    isSwapDwelling = false,
    playheadProgress,
    selectedPortfolioId,
    onTogglePlay,
    onScrub,
    onSelectPortfolio,
}: ArenaChartPanelProps) {
    const { frameRef, size } = useChartFrameSize();
    const [hoveredPortfolioId, setHoveredPortfolioId] = React.useState<string | null>(null);
    const activeCurves = frame.curves.filter((c) => c.status !== 'exiting');
    const validHoverId =
        hoveredPortfolioId && activeCurves.some((c) => c.portfolioId === hoveredPortfolioId)
            ? hoveredPortfolioId
            : null;
    const highlightedPortfolioId = selectedPortfolioId ?? validHoverId;
    // Until the frame is measured (SSR and the first hydrated render) we show a
    // height-matched skeleton instead of drawing at a guessed 600-unit viewBox;
    // the SVG only mounts once its box width is known.
    const isMeasured = size.width > 120;
    const svgWidth = size.width;
    const plotW = Math.max(80, svgWidth - PAD_LEFT - PAD_RIGHT);
    const excessPlotH = EXCESS_BOTTOM - PAD_TOP;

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
        return PAD_TOP + ((frame.yMax - val) / span) * excessPlotH;
    };

    const yTicks = React.useMemo(() => {
        const midPos = Math.round((frame.yMax / 2) * 2) / 2;
        const midNeg = Math.round((frame.yMin / 2) * 2) / 2;
        return Array.from(new Set([frame.yMax, midPos, 0, midNeg, frame.yMin])).sort(
            (a, b) => b - a,
        );
    }, [frame.yMax, frame.yMin]);

    const xTicks = React.useMemo(() => buildXTicks(payload.sessions), [payload.sessions]);
    const showSubSession = isPlaying || effectiveProgress > frame.sessionIndex + 1e-6;
    const atEnd = totalSessions > 0 && frame.sessionIndex >= totalSessions - 1;
    const playLabel = playButtonLabel(isPlaying, atEnd);
    const exitStatusText = buildExitStatusText(payload, frame);

    return (
        <section
            aria-labelledby="arena-chart-heading"
            className="voxel-card rounded-none p-4 flex flex-col gap-4 h-full min-w-0"
        >
            <div className="flex flex-wrap items-baseline justify-between gap-2 min-w-0">
                <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <h2 id="arena-chart-heading" className="text-sm font-bold text-voxel-ink">
                        180D Top 5 Trustworthy vs SPY
                    </h2>
                    <Badge variant="soft" colorScheme="neutral" size="xs">
                        {totalSessions > 0 ? `${totalSessions} live sessions` : 'Pending history'}
                    </Badge>
                </div>
                <span className="text-xs font-normal font-mono text-voxel-muted flex flex-wrap items-baseline gap-x-1 min-w-0">
                    <span className="whitespace-nowrap">Active excess d_t = r_p - r_SPY</span>
                    <span className="whitespace-nowrap">(0.0% = SPY)</span>
                </span>
            </div>

            <ArenaSignificanceBanner trustAudits={trustAudits} portfolios={payload.portfolios} />

            <div ref={frameRef} className="voxel-trough p-2 min-w-0">
                {!isMeasured ? (
                    <Skeleton variant="block" className="h-84" data-testid="arena-chart-skeleton" />
                ) : totalSessions === 0 || activeCurves.length === 0 ? (
                    <div className="h-84 flex items-center justify-center px-4 text-center text-xs font-normal text-voxel-muted">
                        Awaiting portfolios clearing 60+ live sessions (~90 calendar days), 10+
                        trades, and 95%+ independent ledger match since Dec 14.
                    </div>
                ) : (
                    <ArenaPlotCanvas
                        svgWidth={svgWidth}
                        plotW={plotW}
                        totalSessions={totalSessions}
                        payload={payload}
                        frame={frame}
                        spySeries={spySeries}
                        yTicks={yTicks}
                        xTicks={xTicks}
                        dateToIndex={dateToIndex}
                        xForIndex={xForIndex}
                        yForValue={yForValue}
                        effectiveProgress={effectiveProgress}
                        showSubSession={showSubSession}
                        selectedPortfolioId={highlightedPortfolioId}
                        isSwapDwelling={isSwapDwelling}
                        onScrub={onScrub}
                    />
                )}
            </div>

            <div className="flex flex-col gap-2 min-w-0">
                <ArenaLegendGrid
                    activeCurves={activeCurves}
                    selectedPortfolioId={selectedPortfolioId}
                    isSwapDwelling={isSwapDwelling}
                    onSelectPortfolio={onSelectPortfolio}
                    onHoverPortfolio={setHoveredPortfolioId}
                />
                <p
                    data-testid="arena-exit-status"
                    className={`text-xs font-normal font-mono truncate min-h-4 ${
                        isSwapDwelling ? 'text-accent' : 'text-voxel-muted'
                    }`}
                >
                    {exitStatusText}
                </p>
            </div>

            <div className="voxel-trough px-3 py-2 flex flex-wrap items-center gap-2 mt-auto min-w-0">
                <Button
                    type="button"
                    size="sm"
                    variant="solid"
                    colorScheme="accent"
                    disabled={totalSessions <= 1}
                    onClick={onTogglePlay}
                    className="shrink-0"
                >
                    {playLabel}
                </Button>

                <span
                    data-testid="arena-session-readout"
                    className="text-xs font-normal font-mono text-voxel-ink tabular-nums whitespace-nowrap"
                >
                    Session {totalSessions > 0 ? frame.sessionIndex + 1 : 0} / {totalSessions}
                    {frame.currentDate ? ` · ${frame.currentDate}` : ''}
                </span>

                <div className="flex-1 basis-40 flex items-center min-w-0">
                    <label htmlFor="arena-session-scrubber" className="sr-only">
                        Scrub 180-day trading session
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
