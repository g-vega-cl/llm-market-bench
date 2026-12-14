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
import { buildArenaFrame, buildFallbackArenaPayload } from '../lib/arena-timeline';

interface LeaderboardPageProps {
    initialData?: LeaderboardPagePayload;
    initialAtmosphere?: AtmospherePhase;
    initialComparisonData?: ComparisonPayload;
    initialTrustAudits?: Record<string, PortfolioTrustAudit>;
    initialLatestSeal?: DailyLedgerSeal | null;
    initialArenaPayload?: ArenaPayload;
    comparisonFetchFn?: () => Promise<ComparisonPayload>;
}

const INTRO_SWEEP_MS = 3500;
const MANUAL_BASE_MS = 9000;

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

    const totalSessions = arenaPayload.sessions.length;
    const finalIndex = Math.max(0, totalSessions - 1);

    const [playheadProgress, setPlayheadProgress] = React.useState<number>(finalIndex);
    const [playbackMode, setPlaybackMode] = React.useState<'idle' | 'intro' | 'manual'>('idle');
    const [speed, setSpeed] = React.useState<1 | 2 | 5>(1);
    const [tapeMode, setTapeMode] = React.useState<'playhead' | 'latest'>('playhead');
    const [selectedPortfolioId, setSelectedPortfolioId] = React.useState<string | null>(null);

    const hasStartedIntroRef = React.useRef(false);
    const progressRef = React.useRef<number>(finalIndex);
    const speedRef = React.useRef<1 | 2 | 5>(speed);
    speedRef.current = speed;

    const sessionIndex = Math.min(finalIndex, Math.max(0, Math.floor(playheadProgress + 1e-6)));

    // Start the one-shot 3.5s intro sweep before browser paint (skipped for SSR / reduced motion).
    useIsomorphicLayoutEffect(() => {
        if (hasStartedIntroRef.current || totalSessions <= 1) return;
        hasStartedIntroRef.current = true;
        if (typeof window === 'undefined') return;
        const reduced =
            typeof window.matchMedia === 'function' &&
            window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        if (reduced) return;

        progressRef.current = 0;
        setPlayheadProgress(0);
        setPlaybackMode('intro');
    }, [totalSessions]);

    // Drive intro and manual Play/Replay via one delta-time RAF clock without resetting on frame updates.
    React.useEffect(() => {
        if (playbackMode === 'idle' || totalSessions <= 1) return;
        if (progressRef.current >= finalIndex) {
            setPlaybackMode('idle');
            return;
        }

        let rafId = 0;
        let lastTs = performance.now();
        const tick = (now: number) => {
            const dt = Math.max(0, now - lastTs);
            lastTs = now;
            const durationMs =
                playbackMode === 'intro' ? INTRO_SWEEP_MS : MANUAL_BASE_MS / speedRef.current;
            const deltaProgress = durationMs > 0 ? (dt / durationMs) * finalIndex : finalIndex;
            const nextProgress = Math.min(finalIndex, progressRef.current + deltaProgress);
            progressRef.current = nextProgress;
            setPlayheadProgress(nextProgress);
            if (nextProgress < finalIndex) {
                rafId = window.requestAnimationFrame(tick);
            } else {
                setPlaybackMode('idle');
            }
        };
        rafId = window.requestAnimationFrame(tick);
        return () => window.cancelAnimationFrame(rafId);
    }, [playbackMode, finalIndex, totalSessions]);

    const frame = React.useMemo(
        () => buildArenaFrame(arenaPayload, sessionIndex, tapeMode, selectedPortfolioId),
        [arenaPayload, sessionIndex, tapeMode, selectedPortfolioId],
    );

    const handleScrub = React.useCallback(
        (nextIdx: number) => {
            if (!Number.isFinite(nextIdx)) return;
            const clamped = Math.max(0, Math.min(finalIndex, nextIdx));
            setPlaybackMode('idle');
            progressRef.current = clamped;
            setPlayheadProgress(clamped);
        },
        [finalIndex],
    );

    const handleTogglePlay = React.useCallback(() => {
        if (playbackMode !== 'idle') {
            setPlaybackMode('idle');
            return;
        }
        if (progressRef.current >= finalIndex) {
            progressRef.current = 0;
            setPlayheadProgress(0);
        }
        setPlaybackMode('manual');
    }, [playbackMode, finalIndex]);

    const handleCycleSpeed = React.useCallback(() => {
        setSpeed((prev) => (prev === 1 ? 2 : prev === 2 ? 5 : 1));
    }, []);

    const handleSelectPortfolio = React.useCallback((portfolioId: string | null) => {
        setSelectedPortfolioId(portfolioId);
    }, []);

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
                            trustAudits={initialTrustAudits}
                            isPlaying={playbackMode !== 'idle'}
                            playheadProgress={playheadProgress}
                            speed={speed}
                            selectedPortfolioId={selectedPortfolioId}
                            onTogglePlay={handleTogglePlay}
                            onCycleSpeed={handleCycleSpeed}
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
