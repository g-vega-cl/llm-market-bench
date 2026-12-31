import {
    Badge,
    Button,
    Card,
    InteractiveRow,
    SectionHeading,
    SegmentedControl,
    type SegmentedControlOption,
} from '@llm-market-bench/ui-design-system';
import { type RefObject, useEffect, useRef, useState } from 'react';
import {
    formatEasternDateTimeWithYear,
    formatEasternShortDate,
    formatEasternShortTime,
} from '~/utils/date';
import {
    LIVE_TRADER_LEDGER_PAGE_SIZE,
    type LiveTraderLedgerAgent,
    type LiveTraderLedgerFilter,
    type LiveTraderLedgerPageResult,
    type LiveTraderLedgerTrade,
} from '../api/fetch-live-trader-ledger';

export interface LiveTraderLedgerProps {
    asset: 'SPY' | 'BTC/USD';
    ledger?: LiveTraderLedgerPageResult | null;
    onPageChange?: (page: number) => void;
    onFilterChange?: (filter: LiveTraderLedgerFilter) => void;
    embedded?: boolean;
    isLoading?: boolean;
}

const LEDGER_GRID_COLUMNS =
    'grid min-w-0 grid-cols-[minmax(3.5rem,1fr)_minmax(2.75rem,0.5fr)_minmax(4.75rem,0.75fr)_minmax(5rem,0.75fr)] items-center gap-x-1';

function formatQuantity(quantity: number): string {
    return quantity.toLocaleString('en-US', { maximumFractionDigits: 8 });
}

function formatPrice(price: number): string {
    return `$${Math.abs(price).toLocaleString('en-US', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    })}`;
}

function formatSignedMoney(value: number): string {
    return `${value >= 0 ? '+' : '-'}$${Math.abs(value).toLocaleString('en-US', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    })}`;
}

function formatSignedPct(value: number): string {
    return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
}

function SideBadge({ side }: { side: string }) {
    const upper = side.toUpperCase();
    const colorScheme =
        upper === 'BUY' || upper === 'COVER'
            ? 'success'
            : upper === 'SELL' || upper === 'SHORT'
              ? 'danger'
              : 'neutral';
    return (
        <Badge variant="soft" colorScheme={colorScheme} size="xs">
            {side}
        </Badge>
    );
}

function RealizedPnl({ trade }: { trade: LiveTraderLedgerTrade }) {
    if (trade.realizedPnl === null) {
        return <span className="text-right font-mono text-xs text-muted">—</span>;
    }
    const isGain = trade.realizedPnl >= 0;
    const tone = isGain ? 'text-pine' : 'text-terracotta';
    return (
        <div className="flex min-w-0 flex-col items-end gap-0.5">
            <span className={`font-mono text-xs font-bold tabular-nums whitespace-nowrap ${tone}`}>
                {formatSignedMoney(trade.realizedPnl)}
            </span>
            {trade.realizedPnlPct !== null ? (
                <span className={`font-mono text-xs tabular-nums whitespace-nowrap ${tone}`}>
                    {formatSignedPct(trade.realizedPnlPct)}
                </span>
            ) : null}
        </div>
    );
}

function LedgerColumnHeader() {
    return (
        <div
            data-testid="trade-ledger-columns"
            className="flex items-center gap-2 border-b border-rule bg-stone px-3 py-1.5"
        >
            <div className="min-w-0 flex-1">
                <div className={LEDGER_GRID_COLUMNS}>
                    <span className="text-xs font-medium text-muted">Agent / Time</span>
                    <span className="text-xs font-medium text-muted">Side</span>
                    <span className="text-right text-xs font-medium text-muted">Price</span>
                    <span className="text-right text-xs font-medium text-muted">P&amp;L</span>
                </div>
            </div>
            <span aria-hidden="true" className="invisible shrink-0 font-mono text-xs">
                ›
            </span>
        </div>
    );
}

function LedgerEntries({
    isBtc,
    trades,
    selectedTradeId,
    onSelectTrade,
}: {
    isBtc: boolean;
    trades: LiveTraderLedgerTrade[];
    selectedTradeId: string | null;
    onSelectTrade: (id: string) => void;
}) {
    return (
        <ul
            data-testid="trade-ledger-entries"
            aria-label={isBtc ? 'BTC/USD trade ledger' : 'SPY trade ledger'}
            className="flex w-full min-w-0 flex-col"
        >
            {trades.map((trade) => (
                <li key={trade.id} className="border-b border-rule last:border-b-0">
                    <InteractiveRow
                        density="compact"
                        className="rounded-none"
                        isSelected={trade.id === selectedTradeId}
                        onClick={() => onSelectTrade(trade.id)}
                    >
                        <div className={LEDGER_GRID_COLUMNS}>
                            <div className="flex min-w-0 flex-col gap-0">
                                <span className="text-xs font-bold text-ink whitespace-nowrap">
                                    {displayAgent(trade.agent)}
                                </span>
                                <span className="font-mono text-xs text-muted whitespace-nowrap">
                                    {formatEasternShortDate(trade.executedAt)}
                                </span>
                                <span className="font-mono text-xs text-muted whitespace-nowrap">
                                    {formatEasternShortTime(trade.executedAt)}
                                </span>
                            </div>
                            <div className="flex justify-start">
                                <SideBadge side={trade.side} />
                            </div>
                            <span className="text-right font-mono text-xs text-ink tabular-nums whitespace-nowrap">
                                {formatPrice(trade.price)}
                            </span>
                            <RealizedPnl trade={trade} />
                        </div>
                    </InteractiveRow>
                </li>
            ))}
        </ul>
    );
}

function TradeRationale({
    trade,
    embedded,
    panelRef,
}: {
    trade: LiveTraderLedgerTrade;
    embedded: boolean;
    panelRef?: RefObject<HTMLElement | null>;
}) {
    return (
        <div className="px-4 py-3">
            <section
                ref={panelRef}
                data-testid="trade-rationale"
                aria-live="polite"
                className={`flex scroll-my-4 flex-col gap-1.5 rounded border border-rule p-3 ${embedded ? 'bg-surface' : 'bg-stone'}`}
            >
                <h3 className="text-sm font-bold text-ink">
                    {displayAgent(trade.agent)} · {trade.side} @ {formatPrice(trade.price)}
                </h3>
                <div className="flex flex-col gap-0.5 font-mono text-xs text-muted">
                    <span>Quantity {formatQuantity(trade.quantity)}</span>
                    <span className="whitespace-nowrap">
                        {formatEasternDateTimeWithYear(trade.executedAt)}
                    </span>
                </div>
                <p className="type-body-sm text-muted">
                    {trade.rationale || 'No rationale recorded for this trade.'}
                </p>
            </section>
        </div>
    );
}

function LedgerPagination({
    page,
    totalPages,
    firstRow,
    lastRow,
    totalTrades,
    onPageChange,
    isLoading = false,
}: {
    page: number;
    totalPages: number;
    firstRow: number;
    lastRow: number;
    totalTrades: number;
    onPageChange?: (page: number) => void;
    isLoading?: boolean;
}) {
    return (
        <div className="flex flex-wrap items-center justify-between gap-3">
            <span role="status" aria-live="polite" className="text-xs font-mono text-muted">
                {isLoading
                    ? 'Loading trades...'
                    : `Showing ${firstRow}–${lastRow} of ${totalTrades} trades`}
            </span>
            {totalPages > 1 ? (
                <nav aria-label="Trade ledger pagination" className="flex items-center gap-2">
                    <Button
                        variant="outline"
                        colorScheme="accent"
                        size="sm"
                        disabled={isLoading || page <= 1 || !onPageChange}
                        onClick={() => onPageChange?.(Math.max(1, page - 1))}
                        className="pointer-coarse:min-h-11"
                    >
                        Previous
                    </Button>
                    <span className="px-1 text-xs font-mono text-muted whitespace-nowrap">
                        Page {page} of {totalPages}
                    </span>
                    <Button
                        variant="outline"
                        colorScheme="accent"
                        size="sm"
                        disabled={isLoading || page >= totalPages || !onPageChange}
                        onClick={() => onPageChange?.(Math.min(totalPages, page + 1))}
                        className="pointer-coarse:min-h-11"
                    >
                        Next
                    </Button>
                </nav>
            ) : null}
        </div>
    );
}

function displayAgent(agent: LiveTraderLedgerAgent): string {
    return agent === 'auto-go' ? 'auto' : agent;
}

function formatLedgerMeta(
    assetLabel: string,
    agentLabel: string,
    hasData: boolean,
    totalTrades: number,
    filter: LiveTraderLedgerFilter,
): string {
    if (!hasData) return `${assetLabel} · ${agentLabel}`;
    const shownAgents =
        filter === 'auto-go' || filter === 'Jev' ? displayAgent(filter) : agentLabel;
    return `${assetLabel} · ${shownAgents} · ${totalTrades} ${totalTrades === 1 ? 'trade' : 'trades'}`;
}

function getLedgerAssetMeta(asset: 'SPY' | 'BTC/USD') {
    if (asset === 'BTC/USD') {
        return {
            isBtc: true,
            assetKey: 'btc' as const,
            assetLabel: 'BTC/USD',
            agentLabel: 'auto + Jev',
        };
    }
    return {
        isBtc: false,
        assetKey: 'spy' as const,
        assetLabel: 'SPY',
        agentLabel: 'auto',
    };
}

function LedgerHeader({ metaLabel }: { metaLabel: string }) {
    return (
        <div className="flex flex-wrap items-baseline justify-between gap-3 px-4 pt-4 pb-3">
            <div className="flex flex-col gap-1">
                <SectionHeading>Trade Ledger</SectionHeading>
                <p className="text-xs text-muted">
                    Executed trades, newest first. Realized P&amp;L shown on exits.
                </p>
            </div>
            <span className="text-xs font-mono text-muted">{metaLabel}</span>
        </div>
    );
}

interface LedgerState {
    isBtc: boolean;
    assetLabel: string;
    agentLabel: string;
    hasData: boolean;
    totalTrades: number;
    allTrades: number;
    activeFilter: LiveTraderLedgerFilter;
    page: number;
    pageSize: number;
    totalPages: number;
    trades: LiveTraderLedgerTrade[];
    firstRow: number;
    lastRow: number;
    metaLabel: string;
    filterOptions: SegmentedControlOption<LiveTraderLedgerFilter>[];
}

function buildFilterOptions(
    isBtc: boolean,
    allTrades: number,
): SegmentedControlOption<LiveTraderLedgerFilter>[] {
    return [
        { value: 'all', label: `All (${allTrades})` },
        { value: 'auto-go', label: 'auto' },
        ...(isBtc ? [{ value: 'Jev' as const, label: 'Jev' }] : []),
        { value: 'exits', label: 'Exits only' },
    ];
}

function getLedgerState(
    asset: 'SPY' | 'BTC/USD',
    ledger?: LiveTraderLedgerPageResult | null,
): LedgerState {
    const { isBtc, assetKey, assetLabel, agentLabel } = getLedgerAssetMeta(asset);
    if (!ledger || ledger.asset !== assetKey || ledger.unavailable) {
        return {
            isBtc,
            assetLabel,
            agentLabel,
            hasData: false,
            totalTrades: 0,
            allTrades: 0,
            activeFilter: 'all',
            page: 1,
            pageSize: LIVE_TRADER_LEDGER_PAGE_SIZE,
            totalPages: 1,
            trades: [],
            firstRow: 0,
            lastRow: 0,
            metaLabel: formatLedgerMeta(assetLabel, agentLabel, false, 0, 'all'),
            filterOptions: buildFilterOptions(isBtc, 0),
        };
    }
    const { totalTrades, allTrades, filter, page, pageSize, totalPages, trades } = ledger;
    const firstRow = totalTrades === 0 ? 0 : (page - 1) * pageSize + 1;
    return {
        isBtc,
        assetLabel,
        agentLabel,
        hasData: true,
        totalTrades,
        allTrades,
        activeFilter: filter,
        page,
        pageSize,
        totalPages,
        trades,
        firstRow,
        lastRow: Math.min(page * pageSize, totalTrades),
        metaLabel: formatLedgerMeta(assetLabel, agentLabel, true, totalTrades, filter),
        filterOptions: buildFilterOptions(isBtc, allTrades),
    };
}

function LedgerData({
    state,
    embedded,
    isLoading,
    onPageChange,
    onFilterChange,
}: {
    state: LedgerState;
    embedded: boolean;
    isLoading: boolean;
    onPageChange?: (page: number) => void;
    onFilterChange?: (filter: LiveTraderLedgerFilter) => void;
}) {
    const { isBtc, assetLabel, trades, activeFilter } = state;
    const [selectedTradeId, setSelectedTradeId] = useState<string | null>(null);
    const rationaleRef = useRef<HTMLElement | null>(null);
    const selectedTrade = trades.find((trade) => trade.id === selectedTradeId) ?? trades[0] ?? null;
    useEffect(() => {
        if (!selectedTradeId) return;
        const panel = rationaleRef.current;
        if (panel && typeof panel.scrollIntoView === 'function') {
            panel.scrollIntoView({ block: 'nearest' });
        }
    }, [selectedTradeId]);
    const handleFilterChange = (next: LiveTraderLedgerFilter) => {
        if (next === activeFilter) return;
        setSelectedTradeId(null);
        onFilterChange?.(next);
    };

    return (
        <>
            <div className="px-4 pb-3">
                <SegmentedControl
                    options={state.filterOptions}
                    value={activeFilter}
                    onValueChange={handleFilterChange}
                    ariaLabel="Filter trades"
                    disabled={isLoading}
                />
            </div>

            {trades.length === 0 ? (
                <p className="border-t border-rule px-4 py-4 text-sm text-muted">
                    {activeFilter === 'all'
                        ? `No executed trades for ${assetLabel} yet.`
                        : 'No trades match this filter.'}
                </p>
            ) : (
                <>
                    <div className="border-t border-rule">
                        <LedgerColumnHeader />
                        <LedgerEntries
                            isBtc={isBtc}
                            trades={trades}
                            selectedTradeId={selectedTrade?.id ?? null}
                            onSelectTrade={setSelectedTradeId}
                        />
                    </div>
                    {selectedTrade ? (
                        <TradeRationale
                            trade={selectedTrade}
                            embedded={embedded}
                            panelRef={rationaleRef}
                        />
                    ) : null}
                    <div className="border-t border-rule px-4 py-3">
                        <LedgerPagination
                            page={state.page}
                            totalPages={state.totalPages}
                            firstRow={state.firstRow}
                            lastRow={state.lastRow}
                            totalTrades={state.totalTrades}
                            onPageChange={onPageChange}
                            isLoading={isLoading}
                        />
                    </div>
                </>
            )}
        </>
    );
}

export function LiveTraderLedger({
    asset,
    ledger,
    onPageChange,
    onFilterChange,
    embedded = false,
    isLoading = false,
}: LiveTraderLedgerProps) {
    const state = getLedgerState(asset, ledger);
    const content = (
        <>
            <LedgerHeader metaLabel={state.metaLabel} />

            {state.hasData ? (
                <LedgerData
                    state={state}
                    embedded={embedded}
                    isLoading={isLoading}
                    onPageChange={onPageChange}
                    onFilterChange={onFilterChange}
                />
            ) : (
                <p className="px-4 pb-4 text-sm text-muted">
                    Trade ledger is unavailable right now.
                </p>
            )}
        </>
    );

    if (embedded) {
        return (
            <div
                data-testid="trade-ledger"
                aria-busy={isLoading || undefined}
                className="flex min-w-0 flex-col rounded border border-rule bg-stone"
            >
                {content}
            </div>
        );
    }

    return (
        <Card
            data-testid="trade-ledger"
            aria-busy={isLoading || undefined}
            padding="none"
            className="flex flex-col overflow-hidden"
        >
            {content}
        </Card>
    );
}
