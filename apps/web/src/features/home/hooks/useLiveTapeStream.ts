import * as React from 'react';
import { logHomeApiError } from '../api/fetch-barometer';
import {
    fetchLiveIntradayTape,
    LIVE_TRADER_HISTORY_LIMITS,
    type LiveTraderAsset,
    mergeBarSnapshot,
    mergeIncomingBar,
} from '../api/fetch-intraday-tape';
import { parseIsoTimestampMs, pickLatestIsoTimestamp } from '../api/live-agent-timestamp';
import type { LiveAgentState } from '../components/LiveAgentConsole';
import type { CandlestickBar, ChartTradeMarker } from '../components/SPYCandlestickChart';

export interface UseLiveTapeStreamOptions {
    ticker?: LiveTraderAsset;
    initialBars?: CandlestickBar[];
    initialTrades?: ChartTradeMarker[];
    initialAgentState?: LiveAgentState;
    isMarketOpen?: boolean;
    streamUrl?: string;
    onRefreshTape?: () => void;
}

function parseJson<T>(raw: string): T | null {
    try {
        return JSON.parse(raw) as T;
    } catch {
        return null;
    }
}

interface SnapshotEventData {
    bars?: CandlestickBar[];
    technicals?: LiveAgentState['technicals'];
    agent_state?: Partial<LiveAgentState>;
    updated_at?: string;
}

interface AgentTurnEventData {
    agent_state?: Partial<LiveAgentState>;
    updated_at?: string;
}

interface StreamListeners {
    onOpen: () => void;
    onSnapshot: (data: SnapshotEventData) => void;
    onBar: (data: { bar?: CandlestickBar; technicals?: LiveAgentState['technicals'] }) => void;
    onAgentTurn: (agentState: Partial<LiveAgentState>, updatedAt?: string) => void;
    onError: () => void;
}

function setupStreamListeners(es: EventSource, listeners: StreamListeners) {
    es.onopen = listeners.onOpen;
    es.onerror = listeners.onError;

    es.addEventListener('snapshot', (e: MessageEvent) => {
        const data = parseJson<SnapshotEventData>(e.data);
        if (data) listeners.onSnapshot(data);
    });

    es.addEventListener('bar', (e: MessageEvent) => {
        const data = parseJson<{
            bar?: CandlestickBar;
            technicals?: LiveAgentState['technicals'];
        }>(e.data);
        if (data) listeners.onBar(data);
    });

    es.addEventListener('agent_turn', (e: MessageEvent) => {
        const data = parseJson<AgentTurnEventData>(e.data);
        if (data?.agent_state) listeners.onAgentTurn(data.agent_state, data.updated_at);
    });
}

function getDefaultStreamUrl(ticker: LiveTraderAsset = 'SPY'): string {
    const base =
        typeof window !== 'undefined' && import.meta.env.VITE_ARCHIVE_DB_URL
            ? `${import.meta.env.VITE_ARCHIVE_DB_URL.replace(/\/$/, '')}/api/tape/stream`
            : '/api/tape/stream';
    return ticker === 'SPY' ? base : `${base}?ticker=${encodeURIComponent(ticker)}`;
}

const EMPTY_BARS: CandlestickBar[] = [];
const EMPTY_TRADES: ChartTradeMarker[] = [];

function hasIsoEvaluationTimestamp(state: Partial<LiveAgentState> | undefined): boolean {
    return (
        parseIsoTimestampMs(state?.timestamp) !== null ||
        parseIsoTimestampMs(state?.lastUpdated) !== null
    );
}

function mergeStreamedAgentState(
    previous: LiveAgentState | undefined,
    incoming: Partial<LiveAgentState>,
    eventTimestamp?: string,
): LiveAgentState {
    const incomingTimestamp = pickLatestIsoTimestamp(
        undefined,
        incoming.timestamp,
        incoming.lastUpdated,
        eventTimestamp,
    );
    const previousMs = parseIsoTimestampMs(previous?.timestamp);
    const incomingMs = parseIsoTimestampMs(incomingTimestamp);
    if (previous && previousMs !== null && incomingMs !== null && incomingMs < previousMs) {
        return previous;
    }
    const merged = previous ? { ...previous, ...incoming } : (incoming as LiveAgentState);
    const latestTimestamp = pickLatestIsoTimestamp(previous?.timestamp, incomingTimestamp);
    if (latestTimestamp) {
        merged.timestamp = latestTimestamp;
    }
    return merged;
}

function mergeRefreshedAgentState(
    previous: LiveAgentState | undefined,
    incoming: LiveAgentState,
): LiveAgentState {
    const previousMs = parseIsoTimestampMs(previous?.timestamp);
    const incomingMs = parseIsoTimestampMs(incoming.timestamp);
    if (previous && previousMs !== null && (incomingMs === null || incomingMs < previousMs)) {
        return previous;
    }
    return mergeStreamedAgentState(previous, incoming);
}

function applySnapshotBars(
    bars: CandlestickBar[] | undefined,
    ticker: LiveTraderAsset,
    setBars: React.Dispatch<React.SetStateAction<CandlestickBar[]>>,
) {
    if (!Array.isArray(bars) || bars.length === 0) return;
    setBars((prev) => mergeBarSnapshot(prev, bars, LIVE_TRADER_HISTORY_LIMITS[ticker]));
}

function applyTechnicals(
    technicals: LiveAgentState['technicals'],
    setAgentState: React.Dispatch<React.SetStateAction<LiveAgentState | undefined>>,
) {
    if (!technicals) return;
    setAgentState((prev) => (prev ? { ...prev, technicals } : undefined));
}

export function useLiveTapeStream({
    ticker = 'SPY',
    initialBars = EMPTY_BARS,
    initialTrades = EMPTY_TRADES,
    initialAgentState,
    isMarketOpen = true,
    streamUrl,
    onRefreshTape,
}: UseLiveTapeStreamOptions) {
    const resolvedStreamUrl = streamUrl ?? getDefaultStreamUrl(ticker);
    const [bars, setBars] = React.useState<CandlestickBar[]>(initialBars);
    const [trades, setTrades] = React.useState<ChartTradeMarker[]>(initialTrades);
    const [agentState, setAgentState] = React.useState<LiveAgentState | undefined>(
        initialAgentState,
    );
    const [isStreaming, setIsStreaming] = React.useState(false);
    const [isRefreshing, setIsRefreshing] = React.useState(false);
    const eventSourceRef = React.useRef<EventSource | null>(null);
    const hasInitialFetchedRef = React.useRef<string | null>(null);
    const prevTickerRef = React.useRef<LiveTraderAsset>(ticker);

    const requestTape = React.useCallback(
        () =>
            ticker === 'SPY'
                ? fetchLiveIntradayTape()
                : fetchLiveIntradayTape({ data: { ticker } }),
        [ticker],
    );

    // Reset state when switching tickers (SPY <-> BTC/USD)
    React.useEffect(() => {
        if (prevTickerRef.current !== ticker) {
            prevTickerRef.current = ticker;
            setBars(initialBars);
            setTrades(initialTrades);
            setAgentState(initialAgentState);
        }
    }, [ticker, initialBars, initialTrades, initialAgentState]);

    // Sync initial bars / fetch if empty for current ticker
    React.useEffect(() => {
        if (initialBars.length > 0) {
            setBars(initialBars);
        } else if (hasInitialFetchedRef.current !== ticker) {
            hasInitialFetchedRef.current = ticker;
            requestTape()
                .then((snapshot) => {
                    if (snapshot.bars && snapshot.bars.length > 0) {
                        setBars(snapshot.bars);
                    }
                    if (snapshot.trades) {
                        setTrades(snapshot.trades);
                    }
                    if (snapshot.agentState) {
                        const { agentState } = snapshot;
                        setAgentState((prev) => mergeRefreshedAgentState(prev, agentState));
                    }
                })
                .catch((err) => {
                    logHomeApiError('[useLiveTapeStream] Initial tape fetch failed:', err);
                });
        }
    }, [initialBars, ticker, requestTape]);

    React.useEffect(() => {
        if (initialTrades.length > 0) {
            setTrades(initialTrades);
        }
    }, [initialTrades]);

    React.useEffect(() => {
        if (initialAgentState) {
            setAgentState((prev) => mergeRefreshedAgentState(prev, initialAgentState));
        }
    }, [initialAgentState]);

    // Manual refresh action
    const refreshTape = React.useCallback(async () => {
        try {
            setIsRefreshing(true);
            if (onRefreshTape) onRefreshTape();
            const snapshot = await requestTape();
            if (snapshot.bars && snapshot.bars.length > 0) {
                setBars(snapshot.bars);
            }
            if (snapshot.trades) {
                setTrades(snapshot.trades);
            }
            if (snapshot.agentState) {
                const { agentState } = snapshot;
                setAgentState((prev) => mergeRefreshedAgentState(prev, agentState));
            }
        } catch (err) {
            logHomeApiError('[useLiveTapeStream] Background tape refresh failed:', err);
        } finally {
            setIsRefreshing(false);
        }
    }, [onRefreshTape, requestTape]);

    const refreshTapeRef = React.useRef(refreshTape);
    React.useEffect(() => {
        refreshTapeRef.current = refreshTape;
    }, [refreshTape]);

    // SSE connection with Page Visibility sleep guard
    React.useEffect(() => {
        if (typeof window === 'undefined' || typeof EventSource === 'undefined') return;
        if (!isMarketOpen) return;

        let es: EventSource | null = null;

        const connect = () => {
            if (document.hidden) return;
            if (es) es.close();

            try {
                es = new EventSource(resolvedStreamUrl);
                eventSourceRef.current = es;

                setupStreamListeners(es, {
                    onOpen: () => setIsStreaming(true),
                    onError: () => setIsStreaming(false),
                    onSnapshot: (data) => {
                        applySnapshotBars(data.bars, ticker, setBars);
                        applyTechnicals(data.technicals, setAgentState);
                        const incoming = data.agent_state;
                        if (!incoming) return;
                        setAgentState((prev) => mergeStreamedAgentState(prev, incoming));
                        if (!hasIsoEvaluationTimestamp(incoming)) {
                            // snapshot.updated_at tracks the last tape tick, not the last
                            // evaluation, so fetch the archived row for its ISO timestamp.
                            void refreshTapeRef.current();
                        }
                    },
                    onBar: (data) => {
                        if (data.bar) {
                            const bar = data.bar;
                            setBars((prev) =>
                                mergeIncomingBar(prev, bar, LIVE_TRADER_HISTORY_LIMITS[ticker]),
                            );
                        }
                        applyTechnicals(data.technicals, setAgentState);
                    },
                    onAgentTurn: (agentState, updatedAt) => {
                        const hasEvaluationTimestamp =
                            parseIsoTimestampMs(updatedAt) !== null ||
                            hasIsoEvaluationTimestamp(agentState);
                        setAgentState((prev) =>
                            mergeStreamedAgentState(prev, agentState, updatedAt),
                        );
                        if (!hasEvaluationTimestamp) {
                            void refreshTapeRef.current();
                        }
                    },
                });
            } catch {
                setIsStreaming(false);
            }
        };

        const disconnect = () => {
            if (es) {
                es.close();
                es = null;
                eventSourceRef.current = null;
                setIsStreaming(false);
            }
        };

        const handleVisibilityChange = () => {
            if (document.hidden) {
                disconnect();
            } else {
                connect();
            }
        };

        connect();
        document.addEventListener('visibilitychange', handleVisibilityChange);

        return () => {
            disconnect();
            document.removeEventListener('visibilitychange', handleVisibilityChange);
        };
    }, [isMarketOpen, resolvedStreamUrl, ticker]);

    return {
        bars,
        trades,
        agentState,
        isStreaming,
        isRefreshing,
        refreshTape,
    };
}
