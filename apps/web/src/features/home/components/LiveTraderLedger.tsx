import { Badge, Button, Card, SectionHeading } from '@llm-market-bench/ui-design-system';
import { formatEasternExactTime, formatEasternShortDateWithYear } from '~/utils/date';
import type {
    LiveTraderLedgerPageResult,
    LiveTraderLedgerTrade,
} from '../api/fetch-live-trader-ledger';

export interface LiveTraderLedgerProps {
    asset: 'SPY' | 'BTC/USD';
    ledger?: LiveTraderLedgerPageResult | null;
    onPageChange?: (page: number) => void;
    embedded?: boolean;
}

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
    const colorScheme = side === 'BUY' ? 'success' : side === 'SELL' ? 'danger' : 'neutral';
    return (
        <Badge variant="soft" colorScheme={colorScheme} size="xs">
            {side}
        </Badge>
    );
}

function RealizedPnl({ trade }: { trade: LiveTraderLedgerTrade }) {
    if (trade.realizedPnl === null) {
        return <span className="font-mono text-xs text-muted">—</span>;
    }
    const isGain = trade.realizedPnl >= 0;
    return (
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <span
                className={`font-mono text-xs font-bold whitespace-nowrap ${isGain ? 'text-success' : 'text-danger'}`}
            >
                {formatSignedMoney(trade.realizedPnl)}
            </span>
            {trade.realizedPnlPct !== null ? (
                <Badge variant="soft" colorScheme={isGain ? 'success' : 'danger'} size="xs">
                    {formatSignedPct(trade.realizedPnlPct)}
                </Badge>
            ) : null}
        </div>
    );
}

function LedgerEntries({
    isBtc,
    trades,
    flush = false,
}: {
    isBtc: boolean;
    trades: LiveTraderLedgerTrade[];
    flush?: boolean;
}) {
    return (
        <ul
            data-testid="trade-ledger-entries"
            aria-label={isBtc ? 'BTC/USD trade ledger' : 'SPY trade ledger'}
            className={`flex w-full min-w-0 flex-col border-y border-rule ${flush ? 'border-x-0 px-4' : ''}`}
        >
            {trades.map((trade) => (
                <li
                    key={trade.id}
                    className="flex flex-wrap items-start gap-x-5 gap-y-2 border-b border-rule py-3 last:border-b-0"
                >
                    <div className="flex min-w-0 basis-36 shrink-0 flex-col gap-0.5">
                        <span className="text-sm font-bold text-ink whitespace-nowrap">
                            {formatEasternShortDateWithYear(trade.executedAt)}
                        </span>
                        <span className="text-xs font-mono text-muted whitespace-nowrap">
                            {formatEasternExactTime(trade.executedAt)}
                        </span>
                    </div>

                    <div className="flex shrink-0 items-start">
                        <SideBadge side={trade.side} />
                    </div>

                    {isBtc ? (
                        <div className="flex min-w-0 shrink-0 flex-col gap-0.5">
                            <span className="text-xs text-muted">Agent</span>
                            <span className="text-sm text-muted whitespace-nowrap">
                                {trade.agent}
                            </span>
                        </div>
                    ) : null}

                    <div className="flex min-w-0 flex-1 basis-64 flex-wrap items-start gap-x-5 gap-y-2">
                        <div className="flex flex-col gap-0.5">
                            <span className="text-xs text-muted">Quantity</span>
                            <span className="font-mono text-xs text-ink whitespace-nowrap">
                                {formatQuantity(trade.quantity)}
                            </span>
                        </div>
                        <div className="flex flex-col gap-0.5">
                            <span className="text-xs text-muted">Price</span>
                            <span className="font-mono text-xs text-ink whitespace-nowrap">
                                {formatPrice(trade.price)}
                            </span>
                        </div>
                        <div className="flex min-w-0 flex-col gap-0.5">
                            <span className="text-xs text-muted">Realized P&amp;L</span>
                            <RealizedPnl trade={trade} />
                        </div>
                    </div>

                    <div className="flex min-w-0 flex-1 basis-72 flex-col gap-0.5">
                        <span className="text-xs text-muted">Rationale</span>
                        <span className="type-body-sm line-clamp-2 max-w-[68ch] text-ink">
                            {trade.rationale || '—'}
                        </span>
                    </div>
                </li>
            ))}
        </ul>
    );
}

function LedgerPagination({
    page,
    totalPages,
    firstRow,
    lastRow,
    totalTrades,
    onPageChange,
}: {
    page: number;
    totalPages: number;
    firstRow: number;
    lastRow: number;
    totalTrades: number;
    onPageChange?: (page: number) => void;
}) {
    return (
        <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-xs font-mono text-muted">
                Showing {firstRow}–{lastRow} of {totalTrades} trades
            </span>
            {totalPages > 1 ? (
                <nav aria-label="Trade ledger pagination" className="flex items-center gap-2">
                    <Button
                        variant="outline"
                        colorScheme="accent"
                        size="sm"
                        disabled={page <= 1 || !onPageChange}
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
                        disabled={page >= totalPages || !onPageChange}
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

function formatLedgerMeta(
    assetLabel: string,
    agentLabel: string,
    hasData: boolean,
    totalTrades: number,
): string {
    if (!hasData) return `${assetLabel} · ${agentLabel}`;
    return `${assetLabel} · ${agentLabel} · ${totalTrades} ${totalTrades === 1 ? 'trade' : 'trades'}`;
}

export function LiveTraderLedger({
    asset,
    ledger,
    onPageChange,
    embedded = false,
}: LiveTraderLedgerProps) {
    const isBtc = asset === 'BTC/USD';
    const assetKey = isBtc ? 'btc' : 'spy';
    const assetLabel = isBtc ? 'BTC/USD' : 'SPY';
    const agentLabel = isBtc ? 'auto-go + Jev' : 'auto-go';
    const totalTrades = ledger?.totalTrades ?? 0;
    const page = ledger?.page ?? 1;
    const pageSize = ledger?.pageSize ?? 10;
    const totalPages = ledger?.totalPages ?? 1;
    const trades = ledger?.trades ?? [];
    const firstRow = totalTrades === 0 ? 0 : (page - 1) * pageSize + 1;
    const lastRow = Math.min(page * pageSize, totalTrades);
    const hasData = Boolean(ledger) && ledger?.asset === assetKey && !ledger.unavailable;
    const metaLabel = formatLedgerMeta(assetLabel, agentLabel, hasData, totalTrades);
    const sidePad = embedded ? 'px-4' : '';

    const content = (
        <>
            <div className={`flex flex-wrap items-baseline justify-between gap-3 ${sidePad}`}>
                <div className="flex flex-col gap-1">
                    <SectionHeading>Trade Ledger</SectionHeading>
                    <p className="text-xs text-muted">
                        Executed trades, newest first. Realized P&amp;L shown on exits.
                    </p>
                </div>
                <span className="text-xs font-mono text-muted">{metaLabel}</span>
            </div>

            {!hasData ? (
                <p className={`py-2 text-sm text-muted ${sidePad}`}>
                    Trade ledger is unavailable right now.
                </p>
            ) : trades.length === 0 ? (
                <p className={`py-2 text-sm text-muted ${sidePad}`}>
                    No executed trades for {assetLabel} yet.
                </p>
            ) : (
                <>
                    <LedgerEntries isBtc={isBtc} trades={trades} flush={embedded} />
                    <div className={sidePad}>
                        <LedgerPagination
                            page={page}
                            totalPages={totalPages}
                            firstRow={firstRow}
                            lastRow={lastRow}
                            totalTrades={totalTrades}
                            onPageChange={onPageChange}
                        />
                    </div>
                </>
            )}
        </>
    );

    if (embedded) {
        return (
            <div
                data-testid="trade-ledger"
                className="flex min-w-0 flex-col gap-4 rounded border border-rule bg-stone py-4"
            >
                {content}
            </div>
        );
    }

    return (
        <Card data-testid="trade-ledger" padding="md" className="flex flex-col gap-4">
            {content}
        </Card>
    );
}
