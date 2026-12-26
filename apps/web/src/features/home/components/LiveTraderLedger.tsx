import {
    Badge,
    Button,
    Card,
    SectionHeading,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from '@llm-market-bench/ui-design-system';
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
        return <span className="text-muted">—</span>;
    }
    const isGain = trade.realizedPnl >= 0;
    return (
        <div className="flex flex-col items-end gap-1">
            <span className={`font-bold ${isGain ? 'text-success' : 'text-danger'}`}>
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

function LedgerTable({
    isBtc,
    trades,
    flush = false,
}: {
    isBtc: boolean;
    trades: LiveTraderLedgerTrade[];
    flush?: boolean;
}) {
    return (
        <Table
            aria-label={isBtc ? 'BTC/USD trade ledger' : 'SPY trade ledger'}
            className={isBtc ? 'min-w-[70rem]' : 'min-w-[65rem]'}
            containerClassName={flush ? 'rounded-none border-x-0' : undefined}
        >
            <TableHeader>
                <TableRow isHoverable={false}>
                    <TableHead scope="col">Executed</TableHead>
                    {isBtc ? <TableHead scope="col">Agent</TableHead> : null}
                    <TableHead scope="col">Side</TableHead>
                    <TableHead scope="col" numeric>
                        Quantity
                    </TableHead>
                    <TableHead scope="col" numeric>
                        Price
                    </TableHead>
                    <TableHead scope="col" numeric className="whitespace-nowrap">
                        Realized P&amp;L
                    </TableHead>
                    <TableHead scope="col">Rationale</TableHead>
                </TableRow>
            </TableHeader>
            <TableBody>
                {trades.map((trade) => (
                    <TableRow key={trade.id} className="h-16">
                        <TableCell className="align-top">
                            <div className="flex flex-col gap-0.5">
                                <span className="font-bold text-ink whitespace-nowrap">
                                    {formatEasternShortDateWithYear(trade.executedAt)}
                                </span>
                                <span className="text-xs text-muted font-mono whitespace-nowrap">
                                    {formatEasternExactTime(trade.executedAt)}
                                </span>
                            </div>
                        </TableCell>
                        {isBtc ? (
                            <TableCell tone="muted" className="align-top whitespace-nowrap">
                                {trade.agent}
                            </TableCell>
                        ) : null}
                        <TableCell className="align-top">
                            <SideBadge side={trade.side} />
                        </TableCell>
                        <TableCell numeric className="align-top whitespace-nowrap">
                            {formatQuantity(trade.quantity)}
                        </TableCell>
                        <TableCell numeric className="align-top whitespace-nowrap">
                            {formatPrice(trade.price)}
                        </TableCell>
                        <TableCell numeric className="align-top whitespace-nowrap">
                            <RealizedPnl trade={trade} />
                        </TableCell>
                        <TableCell className="align-top">
                            <span className="line-clamp-2 max-w-[68ch] leading-relaxed">
                                {trade.rationale || '—'}
                            </span>
                        </TableCell>
                    </TableRow>
                ))}
            </TableBody>
        </Table>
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
                    <LedgerTable isBtc={isBtc} trades={trades} flush={embedded} />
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
