import {
    Card,
    ConfidenceBar,
    SectionHeading,
    SegmentedControl,
} from '@llm-market-bench/ui-design-system';
import * as React from 'react';
import { formatEasternTime } from '~/utils/date';
import type {
    JevStanceSnapshot,
    LiveTraderAction,
    LiveTraderAsset,
    LiveTraderPortfolioSummary,
} from '../api/fetch-intraday-tape';
import { parseIsoTimestampMs } from '../api/live-agent-timestamp';
import { useLiveTapeStream } from '../hooks/useLiveTapeStream';
import { ConsolePortfolioStrip } from './ConsolePortfolioStrip';
import {
    type CandlestickBar,
    type ChartOpenPosition,
    type ChartTradeMarker,
    SPYCandlestickChart,
} from './SPYCandlestickChart';

export interface LiveAgentState {
    action: LiveTraderAction;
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
    isNavigating?: boolean;
}

type ActiveAgentTab = 'auto-go' | 'Jev';

export const LIVE_TRADER_EVALUATION_INTERVAL_MS = 5 * 60 * 1000;
const COUNTDOWN_REFRESH_RETRY_MS = 15_000;

export function getNextEvaluationAtMs(
    agentState: Pick<LiveAgentState, 'timestamp' | 'lastUpdated'>,
): number | null {
    const evaluatedAtMs =
        parseIsoTimestampMs(agentState.timestamp) ?? parseIsoTimestampMs(agentState.lastUpdated);
    if (evaluatedAtMs === null) return null;
    return evaluatedAtMs + LIVE_TRADER_EVALUATION_INTERVAL_MS;
}

function formatCountdown(totalSec: number | null) {
    if (totalSec === null) return '--:--';
    const mins = Math.floor(totalSec / 60);
    const secs = totalSec % 60;
    return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

const ACTION_COLOR_MAP: Record<LiveAgentState['action'], string> = {
    BUY: 'text-success',
    COVER: 'text-success',
    SELL: 'text-danger',
    SHORT: 'text-danger',
    HOLD: 'text-ink',
};

function getSessionStatusLabel(isMarketOpen: boolean, isCrypto: boolean): string {
    if (!isMarketOpen) return 'MARKET CLOSED';
    return isCrypto ? 'LIVE 24/7' : 'LIVE SESSION';
}

function ConsoleHeaderRibbon({
    ticker,
    onTickerChange,
    isMarketOpen,
    countdownSeconds,
    isStreaming = false,
    isNavigating = false,
}: {
    ticker: LiveTraderAsset;
    onTickerChange?: (ticker: LiveTraderAsset) => void;
    isMarketOpen: boolean;
    countdownSeconds: number | null;
    isStreaming?: boolean;
    isNavigating?: boolean;
}) {
    const isCrypto = ticker === 'BTC/USD';
    const assetLabel = isCrypto ? 'BTC' : 'SPY';
    const statusDot = !isMarketOpen
        ? 'bg-muted'
        : isStreaming
          ? 'bg-success animate-pulse motion-reduce:animate-none'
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
                        {getSessionStatusLabel(isMarketOpen, isCrypto)}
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
                {isNavigating ? (
                    <span
                        role="status"
                        aria-live="polite"
                        className="whitespace-nowrap font-mono text-xs text-muted"
                    >
                        Loading...
                    </span>
                ) : null}
            </div>
        </div>
    );
}

interface StanceView {
    usingJev: boolean;
    action: LiveAgentState['action'];
    conviction: number;
    modelUsed?: string;
    sentimentLabel?: string;
    portfolio?: LiveTraderPortfolioSummary;
}

function resolveStanceView(agentState: LiveAgentState, activeAgent: ActiveAgentTab): StanceView {
    const jevStance = agentState.jevStance;
    if (activeAgent === 'Jev' && jevStance) {
        return {
            usingJev: true,
            action: jevStance.action,
            conviction: jevStance.conviction,
            modelUsed: jevStance.model_used ?? '~typesafe/jev-latest',
            portfolio: jevStance.portfolio,
        };
    }
    return {
        usingJev: false,
        action: agentState.action,
        conviction: agentState.conviction,
        modelUsed: agentState.modelUsed,
        sentimentLabel: agentState.sentimentLabel,
        portfolio: agentState.portfolio,
    };
}

function ActiveAgentStanceCard({
    ticker,
    agentState,
    activeAgent,
    onSelectAgent,
    hasJevStance,
}: {
    ticker: LiveTraderAsset;
    agentState: LiveAgentState;
    activeAgent: ActiveAgentTab;
    onSelectAgent: (next: ActiveAgentTab) => void;
    hasJevStance: boolean;
}) {
    const { usingJev, action, conviction, modelUsed, sentimentLabel, portfolio } =
        resolveStanceView(agentState, activeAgent);
    const actionColor = ACTION_COLOR_MAP[action] ?? ACTION_COLOR_MAP.HOLD;
    const convictionColor = conviction >= 70 ? 'success' : conviction >= 45 ? 'warning' : 'danger';

    return (
        <Card
            data-testid="active-agent-stance"
            padding="sm"
            className="tape-enter flex flex-col gap-3 min-w-0 w-full"
        >
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 pb-2.5 border-b border-rule">
                <div className="flex flex-wrap items-center gap-3">
                    <SectionHeading className="text-base">Active Agent Stance</SectionHeading>
                    {hasJevStance ? (
                        <SegmentedControl
                            ariaLabel="Active agent stance"
                            options={[
                                { value: 'auto-go', label: 'auto-go' },
                                { value: 'Jev', label: 'Jev' },
                            ]}
                            value={activeAgent}
                            onValueChange={(next) =>
                                onSelectAgent(next === 'Jev' ? 'Jev' : 'auto-go')
                            }
                        />
                    ) : null}
                </div>
                <div className="flex min-h-5 flex-wrap items-baseline gap-x-3 gap-y-1 font-mono text-xs">
                    {sentimentLabel ? (
                        <span className="text-sm font-bold text-ink tracking-tight">
                            {sentimentLabel}
                        </span>
                    ) : null}
                    {modelUsed && (
                        <span className="whitespace-nowrap text-muted">Model: {modelUsed}</span>
                    )}
                </div>
            </div>

            <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
                <div className="flex items-baseline gap-2">
                    <span className="font-mono text-xs text-muted">Action</span>
                    <span className={`type-mono-lg ${actionColor}`}>{action}</span>
                </div>

                <ConfidenceBar
                    label="Agent Conviction"
                    value={conviction}
                    colorScheme={convictionColor}
                    textStyle="hero"
                />
            </div>

            <ConsolePortfolioStrip
                portfolio={portfolio}
                ticker={ticker}
                label={usingJev ? 'Jev BTC Portfolio' : 'Live Desk Portfolio'}
            />
        </Card>
    );
}

function ThoughtTraceCard({
    agentState,
    activeAgent,
    turnTimestamp,
}: {
    agentState: LiveAgentState;
    activeAgent: ActiveAgentTab;
    turnTimestamp: string | null;
}) {
    const jevStance = agentState.jevStance;
    const usingJev = activeAgent === 'Jev' && Boolean(jevStance);
    const action = usingJev && jevStance ? jevStance.action : agentState.action;
    const thought = usingJev && jevStance ? jevStance.thought : agentState.thought;
    const metaText =
        usingJev && jevStance ? (jevStance.model_used ?? 'Jev Classifier') : turnTimestamp;

    return (
        <Card
            data-testid="thought-trace"
            padding="md"
            className="tape-enter flex flex-col gap-3 min-w-0 w-full"
        >
            <SectionHeading className="text-base">Intraday Thought Trace</SectionHeading>
            <div
                data-testid="thought-trace-meta"
                className="flex flex-wrap items-baseline gap-x-2 gap-y-1 font-mono text-xs"
            >
                {metaText && <span className="whitespace-nowrap text-muted">{metaText}</span>}
                <span className="whitespace-nowrap font-bold text-accent">{action} DECISION</span>
            </div>
            <div className="type-body-sm text-ink break-words">&quot;{thought}&quot;</div>
        </Card>
    );
}

function toOpenPosition(
    agent: 'auto-go' | 'Jev',
    portfolio?: LiveTraderPortfolioSummary,
): ChartOpenPosition | null {
    if (!portfolio || portfolio.position_shares === 0 || portfolio.position_cost_basis <= 0) {
        return null;
    }
    const side =
        portfolio.position_shares < 0 || portfolio.position_side === 'SHORT' ? 'SHORT' : 'LONG';
    return { agent, price: portfolio.position_cost_basis, side };
}

const EMPTY_TRADES: ChartTradeMarker[] = [];

export function LiveAgentConsole({
    ticker = 'SPY',
    onTickerChange,
    bars,
    trades = EMPTY_TRADES,
    agentState,
    isMarketOpen = true,
    isNavigating = false,
}: LiveAgentConsoleProps) {
    const effectiveMarketOpen = ticker === 'BTC/USD' ? true : isMarketOpen;
    const {
        bars: currentBars,
        trades: currentTrades,
        agentState: streamedAgentState,
        isStreaming,
        refreshTape,
    } = useLiveTapeStream({
        ticker,
        initialBars: bars,
        initialTrades: trades,
        initialAgentState: agentState,
        isMarketOpen: effectiveMarketOpen,
    });

    const currentAgentState = streamedAgentState ?? agentState;
    const openPositions = React.useMemo<ChartOpenPosition[]>(() => {
        const positions: ChartOpenPosition[] = [];
        const autoPos = toOpenPosition('auto-go', currentAgentState.portfolio);
        if (autoPos) positions.push(autoPos);
        if (ticker === 'BTC/USD') {
            const jevPos = toOpenPosition('Jev', currentAgentState.jevStance?.portfolio);
            if (jevPos) positions.push(jevPos);
        }
        return positions;
    }, [currentAgentState.portfolio, currentAgentState.jevStance?.portfolio, ticker]);
    const rawTurnTimestamp =
        currentAgentState.lastUpdated ??
        (currentAgentState.timestamp ? formatEasternTime(currentAgentState.timestamp) : null);
    const turnTimestamp =
        rawTurnTimestamp && rawTurnTimestamp !== 'Unknown' ? rawTurnTimestamp : null;

    const [countdownSeconds, setCountdownSeconds] = React.useState<number | null>(null);
    const lastRefreshAtRef = React.useRef(0);
    const nextEvaluationAtMs = getNextEvaluationAtMs(currentAgentState);
    const [selectedAgent, setSelectedAgent] = React.useState<ActiveAgentTab>('auto-go');
    const hasJevStance = ticker === 'BTC/USD' && Boolean(currentAgentState.jevStance);
    const activeAgent: ActiveAgentTab = hasJevStance && selectedAgent === 'Jev' ? 'Jev' : 'auto-go';

    const handleTickerChange = React.useCallback(
        (next: LiveTraderAsset) => {
            setSelectedAgent('auto-go');
            onTickerChange?.(next);
        },
        [onTickerChange],
    );

    React.useEffect(() => {
        lastRefreshAtRef.current = 0;
        if (!isMarketOpen || nextEvaluationAtMs === null) {
            setCountdownSeconds(null);
            return;
        }
        const updateCountdown = () => {
            const now = Date.now();
            const remaining = Math.max(0, Math.ceil((nextEvaluationAtMs - now) / 1000));
            setCountdownSeconds(remaining);
            if (remaining === 0 && now - lastRefreshAtRef.current >= COUNTDOWN_REFRESH_RETRY_MS) {
                lastRefreshAtRef.current = now;
                void refreshTape();
            }
        };
        updateCountdown();
        const timer = setInterval(updateCountdown, 1000);
        return () => clearInterval(timer);
    }, [isMarketOpen, nextEvaluationAtMs, refreshTape]);

    return (
        <div data-testid="live-agent-console" className="flex flex-col gap-4 min-w-0 w-full">
            <ConsoleHeaderRibbon
                ticker={ticker}
                onTickerChange={onTickerChange ? handleTickerChange : undefined}
                isMarketOpen={effectiveMarketOpen}
                countdownSeconds={countdownSeconds}
                isStreaming={isStreaming}
                isNavigating={isNavigating}
            />

            <ActiveAgentStanceCard
                key={`stance-${ticker}-${agentState.lastUpdated ?? agentState.timestamp ?? ''}`}
                ticker={ticker}
                agentState={currentAgentState}
                activeAgent={activeAgent}
                onSelectAgent={setSelectedAgent}
                hasJevStance={hasJevStance}
            />

            <div
                data-testid="live-trader-layout"
                className="flex flex-wrap items-start gap-6 w-full min-w-0"
            >
                <Card
                    data-testid="live-chart-card"
                    padding="md"
                    className="flex-[2] basis-96 min-w-0 flex flex-col"
                >
                    <SPYCandlestickChart
                        ticker={ticker}
                        bars={currentBars}
                        trades={currentTrades ?? trades}
                        openPositions={openPositions}
                        height={320}
                    />
                </Card>

                <div
                    data-testid="live-trader-rail"
                    className="flex-1 basis-80 min-w-0 flex flex-col gap-4"
                >
                    <ThoughtTraceCard
                        key={`trace-${ticker}-${activeAgent}-${turnTimestamp ?? ''}`}
                        agentState={currentAgentState}
                        activeAgent={activeAgent}
                        turnTimestamp={turnTimestamp}
                    />
                </div>
            </div>

            {currentAgentState.memoriesConsulted &&
                currentAgentState.memoriesConsulted.length > 0 && (
                    <div className="pt-2 border-t border-rule type-mono font-normal text-muted">
                        <span>
                            (Grounded in {currentAgentState.memoriesConsulted.length} memory{' '}
                            {currentAgentState.memoriesConsulted.length === 1
                                ? 'reference'
                                : 'references'}
                            )
                        </span>
                    </div>
                )}
        </div>
    );
}
