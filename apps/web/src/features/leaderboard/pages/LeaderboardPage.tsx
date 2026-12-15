import type {
    ArenaPayload,
    DailyLedgerSeal,
    LeaderboardPagePayload,
    PortfolioTrustAudit,
} from '@llm-market-bench/database';
import { type AtmospherePhase, PageLayout, SceneStage } from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import * as React from 'react';
import { CedarRidgeBackdrop } from '~/features/home/backdrop/CedarRidgeBackdrop';
import { SceneHudControls } from '~/features/home/backdrop/SceneHudControls';
import { useDioramaStage } from '~/features/home/backdrop/useDioramaStage';
import type { ComparisonPayload } from '~/features/portfolios/api/fetch-portfolios';
import { ArenaChartPanel } from '../components/ArenaChartPanel';
import { ArenaReceiptsTape } from '../components/ArenaReceiptsTape';
import { LeaderboardReceiptsStrip } from '../components/LeaderboardReceiptsStrip';
import { PortfolioTrustAuditsTable } from '../components/PortfolioTrustAuditsTable';
import {
    buildAlignedSpyReturnSeries,
    buildArenaFrame,
    buildFallbackArenaPayload,
} from '../lib/arena-timeline';

interface LeaderboardPageProps {
    initialData?: LeaderboardPagePayload;
    initialAtmosphere?: AtmospherePhase;
    initialComparisonData?: ComparisonPayload;
    initialTrustAudits?: Record<string, PortfolioTrustAudit>;
    initialLatestSeal?: DailyLedgerSeal | null;
    initialArenaPayload?: ArenaPayload;
    comparisonFetchFn?: () => Promise<ComparisonPayload>;
}

const SWEEP_DURATION_MS = 16_000;
const SWAP_DWELL_MS = 900;
const END_DWELL_MS = 4_000;

type PlaybackPhase =
    | { kind: 'sweep' }
    | { kind: 'swap_dwell'; remainingMs: number; sessionIdx: number }
    | { kind: 'end_dwell'; remainingMs: number };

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
    const dwelling = false;

    if (activePhase.kind === 'swap_dwell') {
        const nextRemain = activePhase.remainingMs - remainingDt;
        if (nextRemain > 0) {
            return {
                phase: { ...activePhase, remainingMs: nextRemain },
                progress,
                dwelledSessionIdx,
                dwelling: true,
            };
        }
        activePhase = { kind: 'sweep' };
        remainingDt = -nextRemain;
    }

    if (activePhase.kind === 'end_dwell') {
        const nextRemain = activePhase.remainingMs - remainingDt;
        if (nextRemain > 0) {
            return {
                phase: { kind: 'end_dwell', remainingMs: nextRemain },
                progress,
                dwelledSessionIdx,
                dwelling: false,
            };
        }
        return {
            phase: { kind: 'sweep' },
            progress: 0,
            dwelledSessionIdx: -1,
            dwelling: false,
        };
    }

    const rawNext = Math.min(finalIndex, progress + (remainingDt / SWEEP_DURATION_MS) * finalIndex);
    const swapIdx = findFirstCrossedSwap(progress, rawNext, swapSessions, dwelledSessionIdx);
    if (swapIdx !== null) {
        return {
            phase: { kind: 'swap_dwell', remainingMs: SWAP_DWELL_MS, sessionIdx: swapIdx },
            progress: swapIdx,
            dwelledSessionIdx: swapIdx,
            dwelling: true,
        };
    }

    return {
        phase:
            rawNext >= finalIndex
                ? { kind: 'end_dwell', remainingMs: END_DWELL_MS }
                : { kind: 'sweep' },
        progress: rawNext,
        dwelledSessionIdx,
        dwelling,
    };
}

const useIsomorphicLayoutEffect =
    typeof window !== 'undefined' ? React.useLayoutEffect : React.useEffect;

export function LeaderboardPage({
    initialData,
    initialAtmosphere,
    initialComparisonData,
    initialTrustAudits = {},
    initialLatestSeal = null,
    initialArenaPayload,
}: LeaderboardPageProps) {
    const { atmosphere, motion, cycleAtmosphere, toggleMotion } =
        useDioramaStage(initialAtmosphere);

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

    const swapSessionIndices = React.useMemo(() => {
        const indices = new Set<number>();
        for (let idx = 1; idx < totalSessions; idx++) {
            const candidate = buildArenaFrame(arenaPayload, idx, 'playhead', null);
            if (candidate.exitingIds.length > 0 || candidate.enteringIds.length > 0) {
                indices.add(idx);
            }
        }
        return indices;
    }, [arenaPayload, totalSessions]);

    const [playheadProgress, setPlayheadProgress] = React.useState<number>(finalIndex);
    const [isPlaying, setIsPlaying] = React.useState<boolean>(false);
    const [isSwapDwelling, setIsSwapDwelling] = React.useState<boolean>(false);
    const [tapeMode, setTapeMode] = React.useState<'playhead' | 'latest'>('playhead');
    const [selectedPortfolioId, setSelectedPortfolioId] = React.useState<string | null>(null);

    const hasStartedIntroRef = React.useRef(false);
    const progressRef = React.useRef<number>(finalIndex);
    const phaseRef = React.useRef<PlaybackPhase>({ kind: 'sweep' });
    const dwelledSessionRef = React.useRef<number>(-1);
    const swapSessionsRef = React.useRef<Set<number>>(swapSessionIndices);
    swapSessionsRef.current = swapSessionIndices;

    const sessionIndex = Math.min(finalIndex, Math.max(0, Math.floor(playheadProgress + 1e-6)));

    // Start the initial 16s loop before paint (skipped on SSR or prefers-reduced-motion).
    useIsomorphicLayoutEffect(() => {
        if (hasStartedIntroRef.current || totalSessions <= 1) return;
        hasStartedIntroRef.current = true;
        if (typeof window === 'undefined') return;
        const reduced =
            typeof window.matchMedia === 'function' &&
            window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        if (reduced) return;

        progressRef.current = 0;
        dwelledSessionRef.current = -1;
        phaseRef.current = { kind: 'sweep' };
        setPlayheadProgress(0);
        setIsSwapDwelling(false);
        setIsPlaying(true);
    }, [totalSessions]);

    // Drive continuous 16s sweep, 900ms swap dwells, and 4s end-hold auto-replay via one RAF clock.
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

    return (
        <div className="min-h-svh bg-voxel-canvas text-voxel-ink flex flex-col">
            <PageLayout
                maxWidth="xl"
                withPadding={false}
                className="relative z-10 flex flex-col gap-6 px-6 pt-4 pb-8"
            >
                <header className="flex flex-col gap-1 min-w-0">
                    <h1 className="text-lg font-bold text-voxel-ink">
                        Live LLM Market Benchmarking
                    </h1>
                    <p className="text-xs font-normal text-voxel-muted">
                        Frontier LLMs and systematic books trading live Alpaca paper accounts vs
                        SPY, with every fill anchored to Base and Bitcoin OpenTimestamps.
                    </p>
                </header>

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
            </PageLayout>

            <SceneStage
                variant="footer"
                backdropMode="stage"
                atmosphere={atmosphere}
                motionRole="reactive"
                backdrop={
                    <CedarRidgeBackdrop
                        atmosphere={atmosphere}
                        motion={motion}
                        className="h-full w-full"
                    />
                }
            >
                <section
                    aria-labelledby="summary-heading"
                    className="scene-scrim flex flex-wrap items-center justify-between gap-x-4 gap-y-2 min-w-0 px-6 py-4"
                >
                    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 min-w-0">
                        <h2
                            id="summary-heading"
                            className="text-lg font-bold text-voxel-ink whitespace-nowrap"
                        >
                            Audited Ledger
                        </h2>
                        <LeaderboardReceiptsStrip
                            audits={initialTrustAudits}
                            latestSeal={initialLatestSeal}
                        />
                        <Link
                            to="/how-it-works"
                            className="voxel-trough px-2 py-1 text-xs font-normal font-mono text-accent hover:underline whitespace-nowrap"
                        >
                            Methodology →
                        </Link>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                        <SceneHudControls
                            atmosphere={atmosphere}
                            motion={motion}
                            onCycleAtmosphere={cycleAtmosphere}
                            onTogglePaused={toggleMotion}
                        />
                    </div>
                </section>
            </SceneStage>
        </div>
    );
}

export default LeaderboardPage;
