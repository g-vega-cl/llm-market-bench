import type { ArenaPayload, ArenaTradeReceipt, DailyLedgerSeal } from '@llm-market-bench/database';
import { Badge, Button } from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import * as React from 'react';
import { formatEasternExactTime, formatEasternShortDateWithYear } from '~/utils/date';
import { type ArenaFrame, assignArenaColors } from '../lib/arena-timeline';

interface ArenaReceiptsTapeProps {
    payload: ArenaPayload;
    frame: ArenaFrame;
    tapeMode: 'playhead' | 'latest';
    selectedPortfolioId: string | null;
    latestSeal?: DailyLedgerSeal | null;
    onTapeModeChange: (mode: 'playhead' | 'latest') => void;
    onClearModelFilter: () => void;
}

function alpacaStatusColor(status: string | null): 'success' | 'warning' | 'danger' | 'neutral' {
    const upper = (status ?? '').toUpperCase();
    if (upper === 'FILLED') return 'success';
    if (upper === 'SUBMITTED' || upper === 'PENDING' || upper === 'PENDING_OPEN') return 'warning';
    if (upper === 'REJECTED' || upper === 'CANCELED' || upper === 'EXPIRED') return 'danger';
    return 'neutral';
}

function shortOrderId(orderId: string | null): string | null {
    if (!orderId) return null;
    return orderId.length > 10 ? `#${orderId.slice(0, 8)}` : `#${orderId}`;
}

function BaseProofLink({
    txHash,
    anchorAddress,
}: {
    txHash: string | null;
    anchorAddress: string | null | undefined;
}) {
    if (txHash) {
        return (
            <a
                href={`https://basescan.org/tx/${txHash}`}
                target="_blank"
                rel="noopener noreferrer"
                className="text-info hover:underline whitespace-nowrap"
            >
                Base {txHash.slice(0, 8)}… ↗
            </a>
        );
    }
    if (anchorAddress) {
        return (
            <a
                href={`https://basescan.org/address/${anchorAddress}`}
                target="_blank"
                rel="noopener noreferrer"
                className="text-info hover:underline whitespace-nowrap"
            >
                Base seal ↗
            </a>
        );
    }
    return null;
}

function TradeReceiptCard({
    trade,
    modelName,
    swatchClass,
    anchorAddress,
    animateEnter,
}: {
    trade: ArenaTradeReceipt;
    modelName: string;
    swatchClass: string;
    anchorAddress: string | null | undefined;
    animateEnter: boolean;
}) {
    const isBuy = trade.signal.toUpperCase() === 'BUY';
    const isRejected = (trade.alpaca_status ?? '').toUpperCase() === 'REJECTED';
    const orderLabel = shortOrderId(trade.alpaca_order_id);
    const signalColor = isRejected ? 'warning' : isBuy ? 'success' : 'danger';

    return (
        <li
            className={`paper-slot p-2.5 flex flex-col gap-1.5 min-w-0${animateEnter ? ' tape-enter' : ''}`}
        >
            <div className="flex flex-wrap items-baseline justify-between gap-2 min-w-0">
                <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <Badge variant="soft" colorScheme={signalColor} size="xs">
                        {isRejected ? 'REJECTED' : trade.signal.toUpperCase()}
                    </Badge>
                    <span className="font-mono text-sm font-bold text-ink">{trade.ticker}</span>
                    <span
                        className={`inline-block w-2 h-2 shrink-0 ${swatchClass}`}
                        aria-hidden="true"
                    />
                    <Link
                        to="/portfolios/$portfolioId"
                        params={{ portfolioId: trade.portfolio_id }}
                        className="text-xs font-normal text-accent hover:underline truncate"
                    >
                        {modelName}
                    </Link>
                </div>
                <span className="font-mono text-xs font-normal text-ink tabular-nums whitespace-nowrap">
                    {trade.quantity} sh @ ${trade.price.toFixed(2)}
                </span>
            </div>

            <p className="text-xs font-normal text-muted line-clamp-2 min-w-0">
                {trade.reasoning_excerpt}
            </p>

            <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 pt-1.5 border-t border-rule font-mono text-xs font-normal text-muted tabular-nums min-w-0">
                <span className="whitespace-nowrap">
                    {formatEasternShortDateWithYear(trade.executed_at)}{' '}
                    {formatEasternExactTime(trade.executed_at)}
                </span>
                <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <BaseProofLink txHash={trade.base_tx_hash} anchorAddress={anchorAddress} />
                    {trade.alpaca_status ? (
                        <Badge
                            variant="soft"
                            colorScheme={alpacaStatusColor(trade.alpaca_status)}
                            size="xs"
                        >
                            {trade.alpaca_status}
                            {orderLabel ? ` ${orderLabel}` : ''}
                        </Badge>
                    ) : null}
                </div>
            </div>
        </li>
    );
}

function useEnteringReceiptIds(receiptIds: string[]): ReadonlySet<string> {
    const previousIdsRef = React.useRef<ReadonlySet<string> | null>(null);
    const previousIds = previousIdsRef.current;
    const entering = new Set(
        previousIds === null ? [] : receiptIds.filter((id) => !previousIds.has(id)),
    );
    React.useEffect(() => {
        previousIdsRef.current = new Set(receiptIds);
    }, [receiptIds]);
    return entering;
}

const SIDE_FILTER_OPTIONS = [
    { id: 'ALL', label: 'All' },
    { id: 'BUY', label: 'Buy' },
    { id: 'SELL', label: 'Sell' },
] as const;

type SideFilter = (typeof SIDE_FILTER_OPTIONS)[number]['id'];

function SideFilterToggle({
    value,
    onChange,
}: {
    value: SideFilter;
    onChange: (next: SideFilter) => void;
}) {
    return (
        <fieldset
            aria-label="Filter fills by side"
            className="paper-slot flex items-center gap-1 p-1 shrink-0 m-0 min-w-0"
        >
            {SIDE_FILTER_OPTIONS.map((option) => (
                <Button
                    key={option.id}
                    type="button"
                    size="sm"
                    variant={value === option.id ? 'solid' : 'outline'}
                    colorScheme={value === option.id ? 'accent' : 'neutral'}
                    aria-pressed={value === option.id}
                    onClick={() => onChange(option.id)}
                >
                    {option.label}
                </Button>
            ))}
        </fieldset>
    );
}

function tapeSubtitleText(tapeMode: 'playhead' | 'latest', frame: ArenaFrame): string {
    if (tapeMode === 'latest') return 'Pinned to newest Top 5 fills';
    if (!frame.currentDate) return 'Awaiting fills';
    return frame.hasExactSessionFills
        ? `Session ${frame.sessionIndex + 1} · ${frame.currentDate}`
        : `Latest Top 5 fills up to ${frame.currentDate}`;
}

export const ArenaReceiptsTape = React.memo(function ArenaReceiptsTape({
    payload,
    frame,
    tapeMode,
    selectedPortfolioId,
    latestSeal = null,
    onTapeModeChange,
    onClearModelFilter,
}: ArenaReceiptsTapeProps) {
    const [sideFilter, setSideFilter] = React.useState<SideFilter>('ALL');
    const colors = assignArenaColors(payload);
    const filteredTrades = React.useMemo(
        () =>
            sideFilter === 'ALL'
                ? frame.visibleTrades
                : frame.visibleTrades.filter((t) => t.signal.toUpperCase() === sideFilter),
        [frame.visibleTrades, sideFilter],
    );
    // Only ids absent from the previous committed list fade in; computing this
    // during render lands the class in the same commit the card mounts.
    const enteringReceiptIds = useEnteringReceiptIds(filteredTrades.map((trade) => trade.id));
    const selectedName = selectedPortfolioId
        ? (payload.portfolios[selectedPortfolioId]?.name ?? selectedPortfolioId)
        : null;

    const subtitle = tapeSubtitleText(tapeMode, frame);
    const buyCount = filteredTrades.filter((t) => t.signal.toUpperCase() === 'BUY').length;
    const sellCount = filteredTrades.length - buyCount;

    return (
        <section
            aria-labelledby="arena-receipts-heading"
            className="paper-card rounded p-4 flex flex-col gap-4 h-full min-w-0"
        >
            <div className="flex flex-wrap items-center justify-between gap-2 min-w-0">
                <div className="flex flex-col gap-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2 min-w-0">
                        <h2 id="arena-receipts-heading" className="text-sm font-bold text-ink">
                            Trade Receipts
                        </h2>
                        {selectedName ? (
                            <Button
                                type="button"
                                size="sm"
                                variant="outline"
                                colorScheme="accent"
                                aria-label={`Clear ${selectedName} filter and show All Top 5`}
                                onClick={onClearModelFilter}
                            >
                                {selectedName} · All Top 5
                            </Button>
                        ) : null}
                    </div>
                    <p
                        data-testid="arena-tape-subtitle"
                        className="text-xs font-normal font-mono text-muted tabular-nums"
                    >
                        {subtitle}
                    </p>
                </div>

                <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <SideFilterToggle value={sideFilter} onChange={setSideFilter} />

                    <div className="paper-slot flex items-center gap-1 p-1 shrink-0">
                        <Button
                            type="button"
                            size="sm"
                            variant={tapeMode === 'playhead' ? 'solid' : 'outline'}
                            colorScheme={tapeMode === 'playhead' ? 'accent' : 'neutral'}
                            aria-pressed={tapeMode === 'playhead'}
                            onClick={() => onTapeModeChange('playhead')}
                        >
                            Playhead
                        </Button>
                        <Button
                            type="button"
                            size="sm"
                            variant={tapeMode === 'latest' ? 'solid' : 'outline'}
                            colorScheme={tapeMode === 'latest' ? 'accent' : 'neutral'}
                            aria-pressed={tapeMode === 'latest'}
                            onClick={() => onTapeModeChange('latest')}
                        >
                            Latest
                        </Button>
                    </div>
                </div>
            </div>

            {filteredTrades.length === 0 ? (
                <div className="paper-slot p-4 text-xs font-normal text-muted h-128 overflow-y-auto">
                    {sideFilter === 'ALL'
                        ? `No executed fills recorded for this Top 5 selection up to ${frame.currentDate || 'this session'}.`
                        : `No ${sideFilter} fills recorded for this Top 5 selection up to ${frame.currentDate || 'this session'}.`}
                </div>
            ) : (
                <ul
                    data-testid="arena-receipts-list"
                    className="flex flex-col gap-2 h-128 overflow-y-auto min-w-0"
                >
                    {filteredTrades.map((trade) => (
                        <TradeReceiptCard
                            key={trade.id}
                            trade={trade}
                            modelName={
                                payload.portfolios[trade.portfolio_id]?.name ?? trade.portfolio_id
                            }
                            swatchClass={colors[trade.portfolio_id]?.swatchClass ?? 'bg-accent'}
                            anchorAddress={latestSeal?.anchor_address}
                            animateEnter={enteringReceiptIds.has(trade.id)}
                        />
                    ))}
                </ul>
            )}

            <div className="mt-auto pt-2 border-t border-rule flex flex-wrap items-center justify-between gap-2 min-w-0">
                <span className="font-mono text-xs font-normal text-muted tabular-nums whitespace-nowrap">
                    {buyCount} buys · {sellCount} sells shown
                </span>
                <Link
                    to="/audits"
                    className="font-mono text-xs font-normal text-accent hover:underline whitespace-nowrap"
                >
                    Full audit log →
                </Link>
            </div>
        </section>
    );
});
