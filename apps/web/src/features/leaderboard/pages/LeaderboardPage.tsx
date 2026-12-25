import type {
    ArenaPayload,
    DailyLedgerSeal,
    HomepageHeaderStat,
    LeaderboardPagePayload,
    PortfolioTrustAudit,
} from '@llm-market-bench/database';
import { InteractiveRow, PageLayout } from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import * as React from 'react';
import type { ComparisonPayload } from '~/features/portfolios/api/fetch-portfolios';
import { ArenaChartPanel } from '../components/ArenaChartPanel';
import { ArenaReceiptsTape } from '../components/ArenaReceiptsTape';
import { HomepageHeaderBar } from '../components/HomepageHeaderBar';
import { LeaderboardReceiptsStrip } from '../components/LeaderboardReceiptsStrip';
import { PortfolioTrustAuditsTable } from '../components/PortfolioTrustAuditsTable';
import {
    buildAlignedSpyReturnSeries,
    buildArenaFrame,
    buildFallbackArenaPayload,
} from '../lib/arena-timeline';

interface LeaderboardPageProps {
    initialData?: LeaderboardPagePayload;
    initialComparisonData?: ComparisonPayload;
    initialTrustAudits?: Record<string, PortfolioTrustAudit>;
    initialLatestSeal?: DailyLedgerSeal | null;
    initialArenaPayload?: ArenaPayload;
    initialHeaderStats?: HomepageHeaderStat[];
}

const SWEEP_DURATION_MS = 16_000;
const SWAP_DWELL_MS = 900;

type PlaybackPhase =
    | { kind: 'sweep' }
    | { kind: 'swap_dwell'; remainingMs: number; sessionIdx: number };

function findFirstCrossedSwap(
    prevProgress: number,
    nextProgress: number,
    swapSessions: Set<number>,
    lastDwelledIdx: number,
): number | null {
    const startIdx = Math.max(Math.floor(prevProgress) + 1, lastDwelledIdx + 1);
    const endIdx = Math.floor(nextProgress + 1e-6);
    for (let idx = startIdx; idx <= endIdx; idx++) {
        if (swapSessions.has(idx)) return idx;
    }
    return null;
}

interface StepResult {
    phase: PlaybackPhase;
    progress: number;
    dwelledSessionIdx: number;
    dwelling: boolean;
    finished: boolean;
}

function advancePlaybackStep({
    dt,
    phase,
    progress,
    dwelledSessionIdx,
    finalIndex,
    swapSessions,
}: {
    dt: number;
    phase: PlaybackPhase;
    progress: number;
    dwelledSessionIdx: number;
    finalIndex: number;
    swapSessions: Set<number>;
}): StepResult {
    let remainingDt = dt;
    let activePhase = phase;

    if (activePhase.kind === 'swap_dwell') {
        const nextRemain = activePhase.remainingMs - remainingDt;
        if (nextRemain > 0) {
            return {
                phase: { ...activePhase, remainingMs: nextRemain },
                progress,
                dwelledSessionIdx,
                dwelling: true,
                finished: false,
            };
        }
        activePhase = { kind: 'sweep' };
        remainingDt = -nextRemain;
    }

    const rawNext = Math.min(finalIndex, progress + (remainingDt / SWEEP_DURATION_MS) * finalIndex);
    const swapIdx = findFirstCrossedSwap(progress, rawNext, swapSessions, dwelledSessionIdx);
    if (swapIdx !== null) {
        return {
            phase: { kind: 'swap_dwell', remainingMs: SWAP_DWELL_MS, sessionIdx: swapIdx },
            progress: swapIdx,
            dwelledSessionIdx: swapIdx,
            dwelling: true,
            finished: false,
        };
    }

    if (rawNext >= finalIndex) {
        return {
            phase: activePhase,
            progress: finalIndex,
            dwelledSessionIdx,
            dwelling: false,
            finished: true,
        };
    }

    return {
        phase: activePhase,
        progress: rawNext,
        dwelledSessionIdx,
        dwelling: false,
        finished: false,
    };
}

function sessionPortfolioIds(payload: ArenaPayload, sessionDate: string): Set<string> {
    return new Set((payload.dailyTop5[sessionDate] ?? []).map((r) => r.portfolio_id));
}

function setsDiffer(a: Set<string>, b: Set<string>): boolean {
    if (a.size !== b.size) return true;
    for (const id of a) {
        if (!b.has(id)) return true;
    }
    return false;
}

function computeSwapSessionIndices(payload: ArenaPayload): Set<number> {
    const indices = new Set<number>();
    if (payload.sessions.length <= 1) return indices;
    let prevIds = sessionPortfolioIds(payload, payload.sessions[0]);
    for (let idx = 1; idx < payload.sessions.length; idx++) {
        const currIds = sessionPortfolioIds(payload, payload.sessions[idx]);
        if (setsDiffer(prevIds, currIds)) indices.add(idx);
        prevIds = currIds;
    }
    return indices;
}

function formatSignedPct(value: number | null): string {
    if (value === null || !Number.isFinite(value)) return '—';
    return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
}

export function LeaderboardPage({
    initialData,
    initialComparisonData,
    initialTrustAudits = {},
    initialLatestSeal = null,
    initialArenaPayload,
    initialHeaderStats = [],
}: LeaderboardPageProps) {
    const arenaPayload = React.useMemo<ArenaPayload>(() => {
        if (initialArenaPayload) return initialArenaPayload;
        return buildFallbackArenaPayload({
            comparison: initialComparisonData,
            trustAudits: initialTrustAudits,
            trades: [],
        });
    }, [initialArenaPayload, initialComparisonData, initialTrustAudits]);

    const spySeries = React.useMemo(
        () =>
            buildAlignedSpyReturnSeries(
                arenaPayload.sessions,
                initialComparisonData?.benchmarkData?.SPY ?? [],
            ),
        [arenaPayload.sessions, initialComparisonData],
    );

    const totalSessions = arenaPayload.sessions.length;
    const finalIndex = Math.max(0, totalSessions - 1);

    const swapSessionIndices = React.useMemo(
        () => computeSwapSessionIndices(arenaPayload),
        [arenaPayload],
    );

    const [playheadProgress, setPlayheadProgress] = React.useState<number>(finalIndex);
    const [isPlaying, setIsPlaying] = React.useState<boolean>(false);
    const [isSwapDwelling, setIsSwapDwelling] = React.useState<boolean>(false);
    const [tapeMode, setTapeMode] = React.useState<'playhead' | 'latest'>('playhead');
    const [selectedPortfolioId, setSelectedPortfolioId] = React.useState<string | null>(null);

    const progressRef = React.useRef<number>(finalIndex);
    const phaseRef = React.useRef<PlaybackPhase>({ kind: 'sweep' });
    const dwelledSessionRef = React.useRef<number>(-1);
    const swapSessionsRef = React.useRef<Set<number>>(swapSessionIndices);
    swapSessionsRef.current = swapSessionIndices;

    const sessionIndex = Math.min(finalIndex, Math.max(0, Math.floor(playheadProgress + 1e-6)));

    React.useEffect(() => {
        if (!isPlaying || totalSessions <= 1) return;

        let rafId = 0;
        let lastTs = performance.now();
        const tick = (now: number) => {
            const dt = Math.max(0, now - lastTs);
            lastTs = now;
            const next = advancePlaybackStep({
                dt,
                phase: phaseRef.current,
                progress: progressRef.current,
                dwelledSessionIdx: dwelledSessionRef.current,
                finalIndex,
                swapSessions: swapSessionsRef.current,
            });
            phaseRef.current = next.phase;
            dwelledSessionRef.current = next.dwelledSessionIdx;
            if (next.progress !== progressRef.current) {
                progressRef.current = next.progress;
                setPlayheadProgress(next.progress);
            }
            setIsSwapDwelling(next.dwelling);
            if (next.finished) {
                setIsPlaying(false);
                return;
            }
            rafId = window.requestAnimationFrame(tick);
        };
        rafId = window.requestAnimationFrame(tick);
        return () => window.cancelAnimationFrame(rafId);
    }, [isPlaying, finalIndex, totalSessions]);

    const frame = React.useMemo(
        () => buildArenaFrame(arenaPayload, sessionIndex, tapeMode, selectedPortfolioId),
        [arenaPayload, sessionIndex, tapeMode, selectedPortfolioId],
    );

    const stopPlayback = React.useCallback(() => {
        setIsPlaying(false);
        setIsSwapDwelling(false);
        phaseRef.current = { kind: 'sweep' };
    }, []);

    const handleScrub = React.useCallback(
        (nextIdx: number) => {
            if (!Number.isFinite(nextIdx)) return;
            const clamped = Math.max(0, Math.min(finalIndex, nextIdx));
            stopPlayback();
            progressRef.current = clamped;
            dwelledSessionRef.current = Math.floor(clamped);
            setPlayheadProgress(clamped);
        },
        [finalIndex, stopPlayback],
    );

    const handleTogglePlay = React.useCallback(() => {
        if (totalSessions <= 1) return;
        if (isPlaying) {
            stopPlayback();
            return;
        }
        if (progressRef.current >= finalIndex) {
            progressRef.current = 0;
            dwelledSessionRef.current = -1;
            setPlayheadProgress(0);
        }
        phaseRef.current = { kind: 'sweep' };
        setIsSwapDwelling(false);
        setIsPlaying(true);
    }, [isPlaying, finalIndex, totalSessions, stopPlayback]);

    const handleSelectPortfolio = React.useCallback(
        (portfolioId: string | null) => {
            setSelectedPortfolioId(portfolioId);
            if (portfolioId !== null) {
                stopPlayback();
            }
        },
        [stopPlayback],
    );

    const handleClearModelFilter = React.useCallback(() => {
        setSelectedPortfolioId(null);
    }, []);

    const leadCards = React.useMemo(() => frame.curves.slice(0, 4), [frame.curves]);

    return (
        <div className="min-h-svh bg-ground text-ink flex flex-col">
            <PageLayout
                maxWidth="xl"
                withPadding={false}
                className="flex flex-col gap-6 px-6 pt-6 pb-10"
            >
                <HomepageHeaderBar stats={initialHeaderStats} />

                {leadCards.length > 0 && (
                    <section
                        aria-label="Featured standings"
                        className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,15rem),1fr))] gap-4 items-stretch min-w-0"
                    >
                        {leadCards.map((curve, idx) => {
                            const isSelected = selectedPortfolioId === curve.portfolioId;
                            const isPos = (curve.latestExcessPct ?? 0) >= 0;
                            const rank = String(idx + 1).padStart(2, '0');
                            return (
                                <InteractiveRow
                                    key={curve.portfolioId}
                                    isSelected={isSelected}
                                    hideChevron
                                    onClick={() =>
                                        handleSelectPortfolio(isSelected ? null : curve.portfolioId)
                                    }
                                    className={`h-full rounded border ${
                                        isSelected ? 'border-ink' : 'border-rule'
                                    } p-4 items-stretch`}
                                >
                                    <div className="flex h-full flex-col justify-between gap-3 min-w-0">
                                        <div className="flex items-center justify-between gap-2 font-mono text-xs text-muted tabular-nums">
                                            <span>{rank}</span>
                                            <span aria-hidden="true">›</span>
                                        </div>
                                        <span className="type-headline-md text-ink truncate">
                                            {curve.name}
                                        </span>
                                        <div className="flex items-baseline justify-between gap-2 border-t border-rule pt-2 font-mono tabular-nums">
                                            <span
                                                className={`text-sm font-medium ${
                                                    isPos ? 'text-pine' : 'text-terracotta'
                                                }`}
                                            >
                                                {formatSignedPct(curve.latestExcessPct)}
                                            </span>
                                            <span className="text-xs text-muted">vs SPY</span>
                                        </div>
                                    </div>
                                </InteractiveRow>
                            );
                        })}
                    </section>
                )}

                <div className="flex flex-wrap items-stretch gap-6 min-w-0 w-full">
                    <div className="w-full flex-[7] basis-96 min-w-0 flex flex-col">
                        <ArenaChartPanel
                            payload={arenaPayload}
                            frame={frame}
                            spySeries={spySeries}
                            trustAudits={initialTrustAudits}
                            isPlaying={isPlaying}
                            isSwapDwelling={isSwapDwelling}
                            playheadProgress={playheadProgress}
                            selectedPortfolioId={selectedPortfolioId}
                            onTogglePlay={handleTogglePlay}
                            onScrub={handleScrub}
                            onSelectPortfolio={handleSelectPortfolio}
                        />
                    </div>
                    <div className="w-full flex-[5] basis-80 min-w-0 flex flex-col">
                        <ArenaReceiptsTape
                            payload={arenaPayload}
                            frame={frame}
                            tapeMode={tapeMode}
                            selectedPortfolioId={selectedPortfolioId}
                            latestSeal={initialLatestSeal}
                            onTapeModeChange={setTapeMode}
                            onClearModelFilter={handleClearModelFilter}
                        />
                    </div>
                </div>

                <PortfolioTrustAuditsTable
                    trustAudits={initialTrustAudits}
                    portfoliosMeta={arenaPayload.portfolios}
                    leaderboardRows={initialData?.rows ?? []}
                />

                <section
                    aria-labelledby="summary-heading"
                    className="border-t border-rule pt-6 flex flex-wrap items-center justify-between gap-x-6 gap-y-3 min-w-0"
                >
                    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 min-w-0">
                        <h2
                            id="summary-heading"
                            className="type-headline-md text-ink whitespace-nowrap"
                        >
                            Audited Ledger
                        </h2>
                        <LeaderboardReceiptsStrip
                            audits={initialTrustAudits}
                            latestSeal={initialLatestSeal}
                        />
                    </div>
                    <Link
                        to="/how-it-works"
                        className="rounded border border-rule bg-surface px-4 py-2 type-label-sm text-ink hover:bg-parchment whitespace-nowrap transition-colors duration-100"
                    >
                        Inspect Methodology ›
                    </Link>
                </section>
            </PageLayout>
        </div>
    );
}

export default LeaderboardPage;
