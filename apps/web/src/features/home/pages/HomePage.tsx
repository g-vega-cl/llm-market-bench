import type { MarketBarometer } from '@llm-market-bench/database';
import { Card, PageLayout, SectionHeading } from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import * as React from 'react';
import { isRegularMarketHours, type LiveTraderAsset } from '../api/fetch-intraday-tape';
import type { LiveTraderLedgerPageResult } from '../api/fetch-live-trader-ledger';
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
    portfolios: {
        name: string;
        todayPct: number;
        weekPct: number;
        totalEquity: number;
        isActive: boolean;
        isAutoResearch: boolean;
        isSystem?: boolean;
    }[];
    benchmark: { todayPct: number; weekPct: number };
    activeTicker?: LiveTraderAsset;
    btc?: LiveAssetDeckData;
    bars?: CandlestickBar[];
    trades?: ChartTradeMarker[];
    agentState?: LiveAgentState;
    isMarketOpen?: boolean;
    currentUser?: { id: string; email?: string } | null;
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
    ledger?: LiveTraderLedgerPageResult | null;
}

function PortfolioRow({ portfolio }: { portfolio: HomePageData['portfolios'][number] }) {
    const formatMoney = (val: number) => {
        const sign = val < 0 ? '-' : '';
        return `${sign}$${Math.abs(val).toLocaleString('en-US', {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
        })}`;
    };

    return (
        <tr className="hover:bg-parchment transition-colors">
            <td className="px-4 py-3">
                <div className="flex flex-col gap-0.5">
                    <span className="text-sm font-bold text-ink tracking-tight">
                        {portfolio.name}
                    </span>
                    <div className="flex items-center gap-2 text-xs font-mono text-muted">
                        <span className="flex items-center gap-1">
                            <span
                                className={`h-2 w-2 rounded ${
                                    portfolio.isActive ? 'bg-success' : 'bg-muted'
                                }`}
                            />
                            {portfolio.isActive ? 'Active' : 'Inactive'}
                        </span>
                        <span>•</span>
                        <span className="flex items-center gap-1">
                            <span
                                className={`h-2 w-2 rounded ${
                                    portfolio.isAutoResearch ? 'bg-accent' : 'bg-info'
                                }`}
                            />
                            {portfolio.isAutoResearch ? 'Auto-Res' : 'Manual'}
                        </span>
                    </div>
                </div>
            </td>
            <td className="px-4 py-3 text-right font-mono text-sm font-bold text-ink align-middle">
                {formatMoney(portfolio.totalEquity)}
            </td>
            <td className="px-4 py-3 text-right font-mono text-sm align-middle">
                <div className="flex flex-col items-end gap-0.5">
                    <span
                        className={`font-bold ${
                            portfolio.todayPct >= 0 ? 'text-success' : 'text-danger'
                        }`}
                    >
                        {portfolio.todayPct > 0 ? '+' : ''}
                        {portfolio.todayPct}%
                    </span>
                    <span
                        className={`text-xs ${
                            portfolio.weekPct >= 0 ? 'text-success' : 'text-danger'
                        }`}
                    >
                        {portfolio.weekPct > 0 ? '+' : ''}
                        {portfolio.weekPct}% wk
                    </span>
                </div>
            </td>
        </tr>
    );
}

function SPInlineRow({ benchmark }: { benchmark: HomePageData['benchmark'] }) {
    const spToday = benchmark.todayPct;
    const spWeek = benchmark.weekPct;

    return (
        <div className="paper-slot flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-xs font-normal">
            <span className="font-bold text-accent tracking-wider uppercase">
                S&P 500 Benchmark
            </span>
            <div className="flex items-center gap-4 font-mono">
                <div className="flex items-center gap-1.5">
                    <span className="text-muted">Today</span>
                    <span
                        className={
                            spToday >= 0 ? 'text-success font-bold' : 'text-danger font-bold'
                        }
                    >
                        {spToday > 0 ? '+' : ''}
                        {spToday}%
                    </span>
                </div>
                <span className="text-muted">|</span>
                <div className="flex items-center gap-1.5">
                    <span className="text-muted">Week</span>
                    <span
                        className={spWeek >= 0 ? 'text-success font-bold' : 'text-danger font-bold'}
                    >
                        {spWeek > 0 ? '+' : ''}
                        {spWeek}%
                    </span>
                </div>
            </div>
        </div>
    );
}

function PortfoliosBlock({
    portfolios,
    benchmark,
}: {
    portfolios: HomePageData['portfolios'];
    benchmark: HomePageData['benchmark'];
}) {
    // Deploy skew can hand this component an older/newer payload shape; a missing
    // array must render an empty block, not take the whole route to the error boundary.
    const llmPortfolios = (portfolios ?? []).filter((p) => !p.isSystem);
    const safeBenchmark = benchmark ?? { todayPct: 0, weekPct: 0 };

    return (
        <Card
            data-testid="home-block-portfolios"
            padding="md"
            className="flex-1 basis-96 min-w-0 flex flex-col gap-4"
        >
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b-2 border-rule">
                <SectionHeading className="text-lg">Active Agent Portfolios</SectionHeading>
                <Link
                    to="/leaderboard"
                    className="rounded border border-rule bg-stone px-3 py-1 text-sm font-medium text-ink hover:bg-parchment transition-colors duration-100"
                >
                    Full Leaderboard →
                </Link>
            </div>

            <SPInlineRow benchmark={safeBenchmark} />

            <div className="paper-slot overflow-x-auto flex-1">
                <table className="w-full border-collapse text-left">
                    <thead>
                        <tr className="border-b-2 border-rule bg-surface text-muted">
                            <th className="px-4 py-2.5 text-sm font-bold">Model</th>
                            <th className="px-4 py-2.5 text-right text-sm font-bold">Equity</th>
                            <th className="px-4 py-2.5 text-right text-sm font-bold">Today / Wk</th>
                        </tr>
                    </thead>
                    <tbody className="divide-y divide-rule">
                        {llmPortfolios.map((portfolio) => (
                            <PortfolioRow key={portfolio.name} portfolio={portfolio} />
                        ))}
                    </tbody>
                </table>
            </div>
        </Card>
    );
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

export function HomePage({
    data,
    onTickerChange,
    onLedgerPageChange,
}: {
    data: HomePageData;
    onTickerChange?: (ticker: LiveTraderAsset) => void;
    onLedgerPageChange?: (page: number) => void;
}) {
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

    return (
        <div className="min-h-screen w-full bg-ground text-ink overflow-x-hidden">
            <PageLayout maxWidth="xl" className="flex flex-col gap-6">
                <header className="pb-4 border-b-2 border-rule flex flex-wrap items-baseline justify-between gap-4">
                    <div className="flex flex-col gap-1">
                        <h1 className="text-sm font-bold tracking-tight text-ink">
                            Market Overview
                        </h1>
                        <p className="text-xs font-normal text-muted">
                            Autonomous SPY and 24/7 BTC traders alongside active agent portfolios.
                        </p>
                    </div>
                </header>

                <div data-testid="dashboard" className="flex flex-wrap gap-6 items-stretch w-full">
                    <div
                        data-testid="home-block-feeling"
                        className="flex-1 basis-96 min-w-0 flex flex-col"
                    >
                        <LiveAgentConsole
                            ticker={activeTicker}
                            onTickerChange={handleTickerChange}
                            bars={bars}
                            trades={trades}
                            agentState={agentState}
                            isMarketOpen={isMarketOpen}
                            currentUser={data.currentUser}
                            afterThoughtTrace={
                                data.ledger ? (
                                    <LiveTraderLedger
                                        asset={activeTicker}
                                        ledger={data.ledger}
                                        onPageChange={onLedgerPageChange}
                                        embedded
                                    />
                                ) : null
                            }
                        />
                    </div>
                    <PortfoliosBlock portfolios={data.portfolios} benchmark={data.benchmark} />
                </div>
            </PageLayout>
        </div>
    );
}
