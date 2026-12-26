import {
    Button,
    Card,
    ConfidenceBar,
    SectionHeading,
    SegmentedControl,
} from '@llm-market-bench/ui-design-system';
import * as React from 'react';
import { formatEasternTime } from '~/utils/date';
import { type AgentQueueItem, fetchAgentQueueStatus } from '../api/fetch-agent-queue';
import type {
    JevStanceSnapshot,
    LiveTraderAsset,
    LiveTraderPortfolioSummary,
} from '../api/fetch-intraday-tape';
import { useLiveTapeStream } from '../hooks/useLiveTapeStream';
import { ConsolePortfolioStrip } from './ConsolePortfolioStrip';
import { ConsoleQueueCard } from './ConsoleQueueCard';
import {
    type CandlestickBar,
    type ChartOpenPosition,
    type ChartTradeMarker,
    SPYCandlestickChart,
} from './SPYCandlestickChart';

export interface LiveAgentState {
    action: 'BUY' | 'SELL' | 'HOLD';
    conviction: number;
    thought: string;
    marketDirection: 'BULLISH' | 'BEARISH' | 'NEUTRAL';
    sentimentLabel?: string;
    modelUsed?: string;
    lastUpdated?: string;
    timestamp?: string;
    technicals?: {
        vwap: number;
        rsi_14: number;
        trend: string;
    };
    memoriesConsulted?: string[];
    portfolio?: LiveTraderPortfolioSummary;
    jevStance?: JevStanceSnapshot | null;
}

export interface LiveAgentConsoleProps {
    ticker?: LiveTraderAsset;
    onTickerChange?: (ticker: LiveTraderAsset) => void;
    bars: CandlestickBar[];
    trades?: ChartTradeMarker[];
    agentState: LiveAgentState;
    isMarketOpen?: boolean;
    currentUser?: { id: string; email?: string } | null;
    onRefreshTape?: () => void;
    afterThoughtTrace?: React.ReactNode;
}

function formatCountdown(totalSec: number) {
    const mins = Math.floor(totalSec / 60);
    const secs = totalSec % 60;
    return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

const DIRECTION_COLOR_MAP: Record<
    LiveAgentState['marketDirection'],
    { text: string; dot: string }
> = {
    BULLISH: { text: 'text-success', dot: 'bg-success' },
    BEARISH: { text: 'text-danger', dot: 'bg-danger' },
    NEUTRAL: { text: 'text-ink', dot: 'bg-muted' },
};

const ACTION_COLOR_MAP: Record<LiveAgentState['action'], string> = {
    BUY: 'text-success',
    SELL: 'text-danger',
    HOLD: 'text-muted',
};

function getSessionStatusLabel(
    isMarketOpen: boolean,
    isStreaming: boolean,
    isCrypto: boolean,
): string {
    if (!isMarketOpen) return 'MARKET CLOSED';
    const base = isCrypto ? 'LIVE 24/7' : 'LIVE SESSION';
    return isStreaming ? `${base} (STREAMING)` : base;
}

function JevStancePanel({
    jevStance,
    ticker,
}: {
    jevStance: LiveAgentState['jevStance'];
    ticker: LiveTraderAsset;
}) {
    if (!jevStance) return null;
    const actionColor = ACTION_COLOR_MAP[jevStance.action] ?? ACTION_COLOR_MAP.HOLD;
    return (
        <div
            data-testid="jev-stance-panel"
            className="paper-slot p-3 flex flex-col gap-2 font-mono text-xs"
        >
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-rule pb-1.5">
                <span className="text-sm font-bold uppercase tracking-wider text-ink">
                    Jev Classifier ({jevStance.model_used ?? '~typesafe/jev-latest'})
                </span>
                <span className={`font-bold ${actionColor}`}>
                    {jevStance.action} ({jevStance.conviction}%)
                </span>
            </div>
            <div className="text-xs font-normal leading-relaxed text-ink break-words">
                {jevStance.thought}
            </div>
            {jevStance.portfolio && (
                <ConsolePortfolioStrip
                    portfolio={jevStance.portfolio}
                    ticker={ticker}
                    label="Jev BTC Portfolio"
                />
            )}
        </div>
    );
}

function ConsoleHeaderRibbon({
    ticker,
    onTickerChange,
    isMarketOpen,
    countdownSeconds,
    marketDirection,
    action,
    isStreaming = false,
    isPolling = false,
    onRefresh,
}: {
    ticker: LiveTraderAsset;
    onTickerChange?: (ticker: LiveTraderAsset) => void;
    isMarketOpen: boolean;
    countdownSeconds: number;
    marketDirection: LiveAgentState['marketDirection'];
    action: LiveAgentState['action'];
    isStreaming?: boolean;
    isPolling?: boolean;
    onRefresh?: () => void;
}) {
    const directionStyle = DIRECTION_COLOR_MAP[marketDirection] ?? DIRECTION_COLOR_MAP.NEUTRAL;
    const actionColor = ACTION_COLOR_MAP[action] ?? ACTION_COLOR_MAP.HOLD;
    const isCrypto = ticker === 'BTC/USD';
    const assetLabel = isCrypto ? 'BTC' : 'SPY';
    const statusDot = !isMarketOpen
        ? 'bg-muted'
        : isStreaming
          ? 'bg-success animate-pulse'
          : 'bg-success';

    return (
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b-2 border-rule">
            <div className="flex flex-col gap-1">
                <SectionHeading className="text-lg">
                    24/7 Autonomous {assetLabel} Trader
                </SectionHeading>
                <div className="flex items-center gap-2 text-xs font-mono text-muted">
                    <span className="flex items-center gap-1.5">
                        <span className={`h-2 w-2 rounded ${statusDot}`} />
                        {getSessionStatusLabel(isMarketOpen, isStreaming, isCrypto)}
                    </span>
                    <span>•</span>
                    <span>
                        {isMarketOpen
                            ? `Next evaluation in ${formatCountdown(countdownSeconds)}`
                            : 'Next Session 09:30 ET'}
                    </span>
                </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
                {onTickerChange && (
                    <SegmentedControl
                        ariaLabel="Live trader asset"
                        options={[
                            { value: 'SPY', label: 'SPY' },
                            { value: 'BTC/USD', label: 'BTC' },
                        ]}
                        value={ticker}
                        onValueChange={(next) =>
                            onTickerChange(next === 'BTC/USD' ? 'BTC/USD' : 'SPY')
                        }
                    />
                )}
                <div
                    data-testid="console-telemetry-trough"
                    className="paper-slot px-2.5 py-1 text-xs font-mono flex items-center gap-2"
                >
                    <span className="flex items-center gap-1.5">
                        <span className={`h-1.5 w-1.5 shrink-0 rounded ${directionStyle.dot}`} />
                        <span className="text-muted">BIAS:</span>
                        <span className={`font-bold ${directionStyle.text}`}>
                            {marketDirection}
                        </span>
                    </span>
                    <span className="text-muted">/</span>
                    <span className="flex items-center gap-1">
                        <span className="text-muted">ACT:</span>
                        <span className={`font-bold ${actionColor}`}>{action}</span>
                    </span>
                </div>

                {onRefresh && (
                    <Button
                        type="button"
                        variant="outline"
                        colorScheme="neutral"
                        size="sm"
                        onClick={onRefresh}
                        disabled={isPolling}
                        className="text-xs font-normal font-mono uppercase px-2.5 py-1 flex items-center gap-1"
                    >
                        <span>{isPolling ? 'Refreshing...' : 'Refresh Tape'}</span>
                    </Button>
                )}
            </div>
        </div>
    );
}

const EMPTY_TRADES: ChartTradeMarker[] = [];

export function LiveAgentConsole({
    ticker = 'SPY',
    onTickerChange,
    bars,
    trades = EMPTY_TRADES,
    agentState,
    isMarketOpen = true,
    currentUser,
    onRefreshTape,
    afterThoughtTrace,
}: LiveAgentConsoleProps) {
    const effectiveMarketOpen = ticker === 'BTC/USD' ? true : isMarketOpen;
    const {
        bars: currentBars,
        trades: currentTrades,
        agentState: streamedAgentState,
        isStreaming,
        isRefreshing,
        refreshTape,
    } = useLiveTapeStream({
        ticker,
        initialBars: bars,
        initialTrades: trades,
        initialAgentState: agentState,
        isMarketOpen: effectiveMarketOpen,
        onRefreshTape,
    });

    const currentAgentState = streamedAgentState ?? agentState;
    const openPositions = React.useMemo<ChartOpenPosition[]>(() => {
        const positions: ChartOpenPosition[] = [];
        const autoPortfolio = currentAgentState.portfolio;
        if (
            autoPortfolio &&
            autoPortfolio.position_shares > 0 &&
            autoPortfolio.position_cost_basis > 0
        ) {
            positions.push({ agent: 'auto-go', price: autoPortfolio.position_cost_basis });
        }
        if (ticker === 'BTC/USD') {
            const jevPortfolio = currentAgentState.jevStance?.portfolio;
            if (
                jevPortfolio &&
                jevPortfolio.position_shares > 0 &&
                jevPortfolio.position_cost_basis > 0
            ) {
                positions.push({ agent: 'Jev', price: jevPortfolio.position_cost_basis });
            }
        }
        return positions;
    }, [currentAgentState.portfolio, currentAgentState.jevStance?.portfolio, ticker]);
    const rawTurnTimestamp =
        currentAgentState.lastUpdated ??
        (currentAgentState.timestamp ? formatEasternTime(currentAgentState.timestamp) : null);
    const turnTimestamp =
        rawTurnTimestamp && rawTurnTimestamp !== 'Unknown' ? rawTurnTimestamp : null;
    const [pendingCount, setPendingCount] = React.useState(0);
    const [latestAnswered, setLatestAnswered] = React.useState<AgentQueueItem | null>(null);
    const [countdownSeconds, setCountdownSeconds] = React.useState(285);

    const handleQueueStatusUpdate = React.useCallback(
        (status: { pendingCount: number; latestAnswered: AgentQueueItem | null }) => {
            setPendingCount(status.pendingCount);
            setLatestAnswered(status.latestAnswered);
        },
        [],
    );

    const handleManualRefresh = React.useCallback(async () => {
        await Promise.all([
            refreshTape(),
            fetchAgentQueueStatus()
                .then(handleQueueStatusUpdate)
                .catch(() => {}),
        ]);
    }, [refreshTape, handleQueueStatusUpdate]);

    React.useEffect(() => {
        fetchAgentQueueStatus()
            .then(handleQueueStatusUpdate)
            .catch(() => {});
    }, [handleQueueStatusUpdate]);

    React.useEffect(() => {
        if (!isMarketOpen) return;
        const timer = setInterval(() => {
            setCountdownSeconds((prev) => {
                if (prev <= 1) {
                    handleManualRefresh();
                    return 300;
                }
                return prev - 1;
            });
        }, 1000);
        return () => clearInterval(timer);
    }, [isMarketOpen, handleManualRefresh]);

    return (
        <Card
            data-testid="live-agent-console"
            padding="md"
            className="h-full min-w-0 flex flex-col gap-4"
        >
            <ConsoleHeaderRibbon
                ticker={ticker}
                onTickerChange={onTickerChange}
                isMarketOpen={effectiveMarketOpen}
                countdownSeconds={countdownSeconds}
                marketDirection={currentAgentState.marketDirection}
                action={currentAgentState.action}
                isStreaming={isStreaming}
                isPolling={isRefreshing}
                onRefresh={handleManualRefresh}
            />

            <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-xs font-mono">
                {currentAgentState.sentimentLabel && (
                    <div className="text-sm font-bold text-ink tracking-tight">
                        {currentAgentState.sentimentLabel}
                    </div>
                )}
                {currentAgentState.modelUsed && (
                    <span className="whitespace-nowrap text-muted">
                        Model: {currentAgentState.modelUsed}
                    </span>
                )}
            </div>

            <ConfidenceBar
                label="Agent Conviction"
                value={currentAgentState.conviction}
                colorScheme={
                    currentAgentState.conviction >= 70
                        ? 'success'
                        : currentAgentState.conviction >= 45
                          ? 'warning'
                          : 'danger'
                }
                textStyle="hero"
                className="w-full"
            />

            <ConsolePortfolioStrip portfolio={currentAgentState.portfolio} ticker={ticker} />

            <JevStancePanel jevStance={currentAgentState.jevStance} ticker={ticker} />

            <SPYCandlestickChart
                ticker={ticker}
                bars={currentBars}
                trades={currentTrades ?? trades}
                openPositions={openPositions}
                height={320}
            />

            <div className="paper-slot p-3.5 flex flex-col gap-2">
                <div className="text-sm font-bold uppercase tracking-wider text-muted">
                    Intraday Thought Trace
                </div>
                <div
                    data-testid="thought-trace-meta"
                    className="flex flex-wrap items-baseline gap-x-2 gap-y-1 font-mono text-xs"
                >
                    {turnTimestamp && (
                        <span className="whitespace-nowrap text-muted">{turnTimestamp}</span>
                    )}
                    <span className="whitespace-nowrap font-bold text-accent">
                        {currentAgentState.action} DECISION
                    </span>
                </div>
                <div className="text-xs font-normal leading-relaxed text-ink break-words">
                    &quot;{currentAgentState.thought}&quot;
                </div>
            </div>

            {afterThoughtTrace}

            <ConsoleQueueCard
                user={currentUser}
                pendingCount={pendingCount}
                latestAnswered={latestAnswered}
                onQuestionQueued={() => {
                    setPendingCount((prev) => prev + 1);
                }}
            />

            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-rule text-xs font-normal font-mono text-muted">
                <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                    <span>Autonomous intraday paper execution.</span>
                    {currentAgentState.memoriesConsulted &&
                        currentAgentState.memoriesConsulted.length > 0 && (
                            <span className="text-muted">
                                (Grounded in {currentAgentState.memoriesConsulted.length} memory{' '}
                                {currentAgentState.memoriesConsulted.length === 1
                                    ? 'reference'
                                    : 'references'}
                                )
                            </span>
                        )}
                </div>
                <div className="flex items-center gap-3 shrink-0">
                    <a href="/memories" className="text-accent hover:underline">
                        Memory Vault →
                    </a>
                    <a href="/lab" className="text-muted hover:text-ink hover:underline">
                        Lab →
                    </a>
                </div>
            </div>
        </Card>
    );
}
