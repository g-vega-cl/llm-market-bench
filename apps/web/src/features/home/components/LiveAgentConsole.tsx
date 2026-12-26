import {
    Button,
    Card,
    ConfidenceBar,
    SectionHeading,
    SegmentedControl,
} from '@llm-market-bench/ui-design-system';
import * as React from 'react';
import { formatEasternTime } from '~/utils/date';
import type {
    JevStanceSnapshot,
    LiveTraderAsset,
    LiveTraderPortfolioSummary,
} from '../api/fetch-intraday-tape';
import { useLiveTapeStream } from '../hooks/useLiveTapeStream';
import { ConsolePortfolioStrip } from './ConsolePortfolioStrip';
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
    onRefreshTape?: () => void;
}

type ActiveAgentTab = 'auto-go' | 'Jev';

function formatCountdown(totalSec: number) {
    const mins = Math.floor(totalSec / 60);
    const secs = totalSec % 60;
    return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

function formatMoney(value: number): string {
    const sign = value < 0 ? '-' : '';
    return `${sign}$${Math.abs(value).toLocaleString('en-US', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    })}`;
}

function formatSignedMoney(value: number): string {
    return `${value >= 0 ? '+' : '-'}${formatMoney(Math.abs(value))}`;
}

function formatProbability(value: number): string {
    const pct = value <= 1 ? value * 100 : value;
    return `${Math.round(pct)}%`;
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

const PROBABILITY_KEYS = ['BUY', 'HOLD', 'SELL'] as const;

function getSessionStatusLabel(
    isMarketOpen: boolean,
    isStreaming: boolean,
    isCrypto: boolean,
): string {
    if (!isMarketOpen) return 'MARKET CLOSED';
    const base = isCrypto ? 'LIVE 24/7' : 'LIVE SESSION';
    return isStreaming ? `${base} (STREAMING)` : base;
}

function ConsolePriceHeader({ bars }: { bars: CandlestickBar[] }) {
    const last = bars.length > 0 ? bars[bars.length - 1] : null;
    if (!last) {
        return (
            <div
                data-testid="live-price-header"
                className="paper-slot px-3 py-2.5 font-mono text-xs text-muted"
            >
                Awaiting newest intraday bar.
            </div>
        );
    }

    const prev = bars.length >= 2 ? bars[bars.length - 2] : null;
    const hasPrior = Boolean(prev && Number.isFinite(prev.close) && prev.close > 0);
    const change = hasPrior && prev ? last.close - prev.close : null;
    const changePct = hasPrior && prev && change !== null ? (change / prev.close) * 100 : null;
    const timestamp = formatEasternTime(last.time);

    return (
        <div
            data-testid="live-price-header"
            className="paper-slot px-3 py-2.5 flex flex-wrap items-end justify-between gap-x-6 gap-y-2"
        >
            <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <span className="font-mono text-xs text-muted">Last</span>
                <span
                    data-testid="live-price-last"
                    className="font-mono text-xl font-bold tabular-nums text-ink"
                >
                    {formatMoney(last.close)}
                </span>
                {change !== null && changePct !== null && (
                    <span
                        data-testid="live-price-change"
                        className={`font-mono text-sm font-bold tabular-nums ${
                            change >= 0 ? 'text-success' : 'text-danger'
                        }`}
                    >
                        {formatSignedMoney(change)} ({changePct > 0 ? '+' : ''}
                        {changePct.toFixed(2)}%)
                    </span>
                )}
                <span
                    data-testid="live-price-time"
                    className="font-mono text-xs text-muted whitespace-nowrap"
                >
                    {timestamp}
                </span>
            </div>
            <div
                data-testid="live-price-ohlc"
                className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-xs text-ink"
            >
                <span>
                    <span className="text-muted">O</span> {formatMoney(last.open)}
                </span>
                <span>
                    <span className="text-muted">H</span> {formatMoney(last.high)}
                </span>
                <span>
                    <span className="text-muted">L</span> {formatMoney(last.low)}
                </span>
                <span>
                    <span className="text-muted">C</span> {formatMoney(last.close)}
                </span>
            </div>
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

interface StanceView {
    usingJev: boolean;
    action: LiveAgentState['action'];
    conviction: number;
    modelUsed?: string;
    sentimentLabel?: string;
    portfolio?: LiveTraderPortfolioSummary;
    probabilities?: Record<string, number>;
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
            probabilities: jevStance.probabilities,
        };
    }
    return {
        usingJev: false,
        action: agentState.action,
        conviction: agentState.conviction,
        modelUsed: agentState.modelUsed,
        sentimentLabel: agentState.sentimentLabel,
        portfolio: agentState.portfolio,
        probabilities: undefined,
    };
}

function formatProbabilityEntries(probabilities?: Record<string, number>): string[] {
    if (!probabilities) return [];
    const entries: string[] = [];
    for (const key of PROBABILITY_KEYS) {
        const value = probabilities[key];
        if (typeof value === 'number') {
            entries.push(`${key} ${formatProbability(value)}`);
        }
    }
    return entries;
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
    const { usingJev, action, conviction, modelUsed, sentimentLabel, portfolio, probabilities } =
        resolveStanceView(agentState, activeAgent);
    const probabilityEntries = formatProbabilityEntries(probabilities);
    const actionColor = ACTION_COLOR_MAP[action] ?? ACTION_COLOR_MAP.HOLD;
    const convictionColor = conviction >= 70 ? 'success' : conviction >= 45 ? 'warning' : 'danger';

    return (
        <Card
            data-testid="active-agent-stance"
            padding="md"
            className="flex flex-col gap-4 min-w-0 w-full"
        >
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b-2 border-rule">
                <SectionHeading className="text-lg">Active Agent Stance</SectionHeading>
                {hasJevStance ? (
                    <SegmentedControl
                        ariaLabel="Active agent stance"
                        options={[
                            { value: 'auto-go', label: 'auto-go' },
                            { value: 'Jev', label: 'Jev Classifier' },
                        ]}
                        value={activeAgent}
                        onValueChange={(next) => onSelectAgent(next === 'Jev' ? 'Jev' : 'auto-go')}
                    />
                ) : null}
            </div>

            <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-xs font-mono">
                {usingJev ? (
                    <div className="text-sm font-bold text-ink tracking-tight">Jev Classifier</div>
                ) : sentimentLabel ? (
                    <div className="text-sm font-bold text-ink tracking-tight">
                        {sentimentLabel}
                    </div>
                ) : (
                    <span />
                )}
                {modelUsed && (
                    <span className="whitespace-nowrap text-muted">Model: {modelUsed}</span>
                )}
            </div>

            <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="font-mono text-xs text-muted">Action</span>
                <span className={`font-mono text-lg font-bold ${actionColor}`}>{action}</span>
            </div>

            <ConfidenceBar
                label="Agent Conviction"
                value={conviction}
                colorScheme={convictionColor}
                textStyle="hero"
                className="w-full"
            />

            {probabilityEntries.length > 0 && (
                <div
                    data-testid="stance-probabilities"
                    className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-xs text-muted"
                >
                    {probabilityEntries.map((entry) => (
                        <span key={entry}>{entry}</span>
                    ))}
                </div>
            )}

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
            className="flex flex-col gap-3 min-w-0 w-full"
        >
            <div className="text-sm font-bold uppercase tracking-wider text-muted">
                Intraday Thought Trace
            </div>
            <div
                data-testid="thought-trace-meta"
                className="flex flex-wrap items-baseline gap-x-2 gap-y-1 font-mono text-xs"
            >
                {metaText && <span className="whitespace-nowrap text-muted">{metaText}</span>}
                <span className="whitespace-nowrap font-bold text-accent">{action} DECISION</span>
            </div>
            <div className="text-xs font-normal leading-relaxed text-ink break-words">
                &quot;{thought}&quot;
            </div>
        </Card>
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
    onRefreshTape,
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

    const [countdownSeconds, setCountdownSeconds] = React.useState(285);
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

    const handleManualRefresh = React.useCallback(async () => {
        await refreshTape();
    }, [refreshTape]);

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
        <div data-testid="live-agent-console" className="flex flex-col gap-4 min-w-0 w-full">
            <ConsoleHeaderRibbon
                ticker={ticker}
                onTickerChange={onTickerChange ? handleTickerChange : undefined}
                isMarketOpen={effectiveMarketOpen}
                countdownSeconds={countdownSeconds}
                marketDirection={currentAgentState.marketDirection}
                action={currentAgentState.action}
                isStreaming={isStreaming}
                isPolling={isRefreshing}
                onRefresh={handleManualRefresh}
            />

            <ConsolePriceHeader bars={currentBars} />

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
                    <ActiveAgentStanceCard
                        ticker={ticker}
                        agentState={currentAgentState}
                        activeAgent={activeAgent}
                        onSelectAgent={setSelectedAgent}
                        hasJevStance={hasJevStance}
                    />
                    <ThoughtTraceCard
                        agentState={currentAgentState}
                        activeAgent={activeAgent}
                        turnTimestamp={turnTimestamp}
                    />
                </div>
            </div>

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
        </div>
    );
}
