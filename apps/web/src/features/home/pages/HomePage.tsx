import type { MarketBarometer } from '@llm-market-bench/database';
import { PageLayout } from '@llm-market-bench/ui-design-system';
import * as React from 'react';
import { isRegularMarketHours, type LiveTraderAsset } from '../api/fetch-intraday-tape';
import type {
    LiveTraderLedgerFilter,
    LiveTraderLedgerPageResult,
} from '../api/fetch-live-trader-ledger';
import { LiveAgentConsole, type LiveAgentState } from '../components/LiveAgentConsole';
import { LiveTraderLedger } from '../components/LiveTraderLedger';
import type { CandlestickBar, ChartTradeMarker } from '../components/SPYCandlestickChart';

export interface LiveAssetDeckData {
    bars: CandlestickBar[];
    trades?: ChartTradeMarker[];
    agentState: LiveAgentState;
    isMarketOpen: boolean;
}

export interface HomePageData {
    activeTicker?: LiveTraderAsset;
    btc?: LiveAssetDeckData;
    bars?: CandlestickBar[];
    trades?: ChartTradeMarker[];
    agentState?: LiveAgentState;
    isMarketOpen?: boolean;
    feeling?: {
        sentiment: string;
        summary: string;
        sentimentLabel?: string;
        sentimentEmoji?: string;
        confidence?: number;
        primaryConcern?: string;
        secondaryConcern?: string;
        modelUsed?: string;
        lastAnalyzed?: string;
        buyCount?: number;
        sellCount?: number;
    };
    barometer?: MarketBarometer | null;
    ledgers?: {
        spy?: LiveTraderLedgerPageResult | null;
        btc?: LiveTraderLedgerPageResult | null;
    };
}

function buildDefaultSpyAgentState(data: HomePageData): LiveAgentState {
    if (data.agentState) return data.agentState;
    return {
        action: (data.feeling?.buyCount ?? 0) > (data.feeling?.sellCount ?? 0) ? 'BUY' : 'HOLD',
        conviction: data.feeling?.confidence ?? 75,
        thought:
            data.feeling?.summary ||
            'Scanning 120-minute intraday tape and evaluating risk parameters.',
        marketDirection:
            (data.feeling?.sentiment as 'BULLISH' | 'BEARISH' | 'NEUTRAL') || 'NEUTRAL',
        sentimentLabel: data.feeling?.sentimentLabel || 'Live Surveillance',
        modelUsed: data.feeling?.modelUsed || 'Strata Orca',
        lastUpdated: data.feeling?.lastAnalyzed || '09:30 ET',
        memoriesConsulted: data.feeling?.primaryConcern ? [data.feeling.primaryConcern] : [],
    };
}

function buildDefaultBtcAgentState(data: HomePageData): LiveAgentState {
    if (data.btc?.agentState) return data.btc.agentState;
    return {
        action: 'HOLD',
        conviction: 50,
        thought: 'Awaiting first 24/7 BTC/USD intraday evaluation turn.',
        marketDirection: 'NEUTRAL',
        sentimentLabel: 'Live Surveillance',
        modelUsed: 'auto-go',
    };
}

function useDelayedFlag(isActive: boolean, delayMs = 100) {
    const [visible, setVisible] = React.useState(false);
    React.useEffect(() => {
        if (!isActive) {
            setVisible(false);
            return;
        }
        const timer = setTimeout(() => setVisible(true), delayMs);
        return () => clearTimeout(timer);
    }, [isActive, delayMs]);
    return isActive && visible;
}

export function HomePage({
    data,
    onTickerChange,
    onLedgerPageChange,
    onLedgerFilterChange,
    isNavigating = false,
}: {
    data: HomePageData;
    onTickerChange?: (ticker: LiveTraderAsset) => void;
    onLedgerPageChange?: (page: number) => void;
    onLedgerFilterChange?: (filter: LiveTraderLedgerFilter) => void;
    isNavigating?: boolean;
}) {
    const showNavigating = useDelayedFlag(isNavigating);
    const [localTicker, setLocalTicker] = React.useState<LiveTraderAsset>(
        data.activeTicker ?? 'SPY',
    );
    const activeTicker = data.activeTicker ?? localTicker;
    const handleTickerChange = React.useCallback(
        (next: LiveTraderAsset) => {
            if (onTickerChange) {
                onTickerChange(next);
            } else {
                setLocalTicker(next);
            }
        },
        [onTickerChange],
    );

    const isBtc = activeTicker === 'BTC/USD';
    const rawBars = isBtc ? data.btc?.bars : data.bars;
    const bars = React.useMemo(() => (rawBars && rawBars.length > 0 ? rawBars : []), [rawBars]);
    const trades = isBtc ? data.btc?.trades : data.trades;
    const agentState = isBtc ? buildDefaultBtcAgentState(data) : buildDefaultSpyAgentState(data);
    const isMarketOpen = isBtc ? true : (data.isMarketOpen ?? isRegularMarketHours());
    const ledger = isBtc ? data.ledgers?.btc : data.ledgers?.spy;

    return (
        <div className="min-h-screen w-full bg-ground text-ink overflow-x-hidden">
            <PageLayout maxWidth="xl" className="flex flex-col gap-6">
                <div data-testid="dashboard" className="flex flex-col gap-6 items-stretch w-full">
                    <div data-testid="home-block-feeling" className="w-full min-w-0 flex flex-col">
                        <LiveAgentConsole
                            ticker={activeTicker}
                            onTickerChange={handleTickerChange}
                            bars={bars}
                            trades={trades}
                            agentState={agentState}
                            isMarketOpen={isMarketOpen}
                            isNavigating={showNavigating}
                        />
                    </div>
                    {ledger ? (
                        <div data-testid="home-block-ledger" className="w-full min-w-0">
                            <LiveTraderLedger
                                asset={activeTicker}
                                ledger={ledger}
                                onPageChange={onLedgerPageChange}
                                onFilterChange={onLedgerFilterChange}
                                isLoading={showNavigating}
                            />
                        </div>
                    ) : null}
                </div>
            </PageLayout>
        </div>
    );
}
