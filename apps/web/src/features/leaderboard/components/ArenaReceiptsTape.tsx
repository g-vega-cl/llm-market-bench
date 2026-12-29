import type { ArenaPayload, ArenaTradeReceipt, DailyLedgerSeal } from '@llm-market-bench/database';
import { Badge, Button, SegmentedControl } from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import * as React from 'react';
import { isLiveTraderOwner } from '~/features/portfolios/lib/config';
import { formatEasternExactTime, formatEasternShortDateWithYear } from '~/utils/date';
import { type ArenaFrame, assignArenaColors } from '../lib/arena-timeline';

interface ArenaReceiptsTapeProps {
    payload: ArenaPayload;
    frame: ArenaFrame;
    selectedPortfolioId: string | null;
    latestSeal?: DailyLedgerSeal | null;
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

const TAPE_FOOTER_LINK_CLASS =
    "pointer-coarse:relative pointer-coarse:before:absolute pointer-coarse:before:inset-x-0 pointer-coarse:before:-inset-y-3.5 pointer-coarse:before:content-[''] font-mono text-xs font-normal text-accent hover:underline whitespace-nowrap";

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
                className="pointer-coarse:relative pointer-coarse:before:absolute pointer-coarse:before:inset-x-0 pointer-coarse:before:-inset-y-3.5 pointer-coarse:before:content-[''] text-info hover:underline whitespace-nowrap"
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
                className="pointer-coarse:relative pointer-coarse:before:absolute pointer-coarse:before:inset-x-0 pointer-coarse:before:-inset-y-3.5 pointer-coarse:before:content-[''] text-info hover:underline whitespace-nowrap"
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
    const signalUpper = trade.signal.toUpperCase();
    const isBuy = signalUpper === 'BUY';
    const isCover = signalUpper === 'COVER';
    const isRejected = (trade.alpaca_status ?? '').toUpperCase() === 'REJECTED';
    const orderLabel = shortOrderId(trade.alpaca_order_id);
    const signalColor = isRejected ? 'warning' : isBuy ? 'success' : isCover ? 'info' : 'danger';

    return (
        <li
            className={`paper-slot p-2.5 flex flex-col gap-1.5 min-w-0${animateEnter ? ' tape-enter' : ''}`}
        >
            <div className="flex flex-wrap items-baseline justify-between gap-2 min-w-0">
                <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <Badge variant="soft" colorScheme={signalColor} size="xs">
                        {isRejected ? 'REJECTED' : trade.signal.toUpperCase()}
                    </Badge>
                    <span className="font-mono text-sm font-medium text-ink">{trade.ticker}</span>
                    <span
                        className={`inline-block w-2 h-2 shrink-0 ${swatchClass}`}
                        aria-hidden="true"
                    />
                    <Link
                        to="/portfolios/$portfolioId"
                        params={{ portfolioId: trade.portfolio_id }}
                        className="min-w-0 max-w-full text-xs font-normal text-accent hover:underline pointer-coarse:relative pointer-coarse:before:absolute pointer-coarse:before:inset-x-0 pointer-coarse:before:-inset-y-3.5 pointer-coarse:before:content-['']"
                    >
                        <span className="block truncate">{modelName}</span>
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
    { value: 'ALL', label: 'All' },
    { value: 'BUY', label: 'Buy' },
    { value: 'SELL', label: 'Sell' },
    { value: 'COVER', label: 'Cover' },
] as const;

type SideFilter = (typeof SIDE_FILTER_OPTIONS)[number]['value'];

function tapeSubtitleText(frame: ArenaFrame): string {
    if (!frame.currentDate) return 'Awaiting fills';
    if (frame.hasExactSessionFills) {
        return `Session ${frame.sessionIndex + 1} · ${frame.currentDate}`;
    }
    const cutoffDate = frame.visibleTrades.reduce((newest, trade) => {
        const tradeDate = trade.executed_at.slice(0, 10);
        return tradeDate > newest ? tradeDate : newest;
    }, frame.currentDate);
    return `Latest Top 5 fills up to ${cutoffDate}`;
}

export const ArenaReceiptsTape = React.memo(function ArenaReceiptsTape({
    payload,
    frame,
    selectedPortfolioId,
    latestSeal = null,
    onClearModelFilter,
}: ArenaReceiptsTapeProps) {
    const [sideFilter, setSideFilter] = React.useState<SideFilter>('ALL');
    const colors = assignArenaColors(payload);
    const selectedOwnerId = selectedPortfolioId
        ? (payload.portfolios[selectedPortfolioId]?.owner_id ?? null)
        : null;
    const selectedIsLive = isLiveTraderOwner(selectedOwnerId);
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

    const subtitle = tapeSubtitleText(frame);
    let buyCount = 0;
    let sellCount = 0;
    let coverCount = 0;
    for (const trade of filteredTrades) {
        const sig = trade.signal.toUpperCase();
        if (sig === 'BUY') buyCount += 1;
        else if (sig === 'COVER') coverCount += 1;
        else sellCount += 1;
    }

    return (
        <section
            aria-labelledby="arena-receipts-heading"
            className="paper-card p-4 flex flex-col gap-4 h-full min-w-0"
        >
            <div className="flex flex-wrap items-center justify-between gap-2 min-w-0">
                <div className="flex flex-col gap-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2 min-w-0">
                        <h2 id="arena-receipts-heading" className="type-headline-md text-ink">
                            Trade Receipts
                        </h2>
                        {selectedName ? (
                            <Button
                                type="button"
                                size="sm"
                                variant="outline"
                                colorScheme="accent"
                                aria-label={`Clear ${selectedName} filter and show All Top 5`}
                                className="pointer-coarse:min-h-11"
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

                <SegmentedControl
                    ariaLabel="Filter fills by side"
                    options={SIDE_FILTER_OPTIONS}
                    value={sideFilter}
                    onValueChange={setSideFilter}
                />
            </div>

            {filteredTrades.length === 0 ? (
                <div className="paper-slot p-4 text-xs font-normal text-muted h-128 overflow-y-auto">
                    {sideFilter === 'ALL'
                        ? `No executed fills recorded for this Top 5 selection up to ${frame.currentDate || 'this session'}.`
                        : `No ${sideFilter} fills recorded for this Top 5 selection up to ${frame.currentDate || 'this session'}.`}
                    {selectedIsLive ? '' : ' Live trader fills are hidden.'}
                </div>
            ) : (
                <ul
                    data-testid="arena-receipts-list"
                    className="flex flex-col gap-2 h-128 overflow-y-auto pr-1 min-w-0"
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
                    {buyCount} buys · {sellCount} sells
                    {coverCount > 0 ? ` · ${coverCount} covers` : ''} shown
                </span>
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 min-w-0 ml-auto">
                    <Link to="/live-trader" className={TAPE_FOOTER_LINK_CLASS}>
                        Live portfolios ›
                    </Link>
                    <Link to="/audits" className={TAPE_FOOTER_LINK_CLASS}>
                        Full audit log ›
                    </Link>
                </div>
            </div>
        </section>
    );
});
