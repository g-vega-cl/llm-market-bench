import { Badge, Button, Card, SectionHeading } from '@llm-market-bench/ui-design-system';
import type { ReactNode } from 'react';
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
    isLoading?: boolean;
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
        return <span className="font-mono text-sm text-muted">—</span>;
    }
    const isGain = trade.realizedPnl >= 0;
    return (
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <span
                className={`font-mono text-sm font-bold whitespace-nowrap ${isGain ? 'text-success' : 'text-danger'}`}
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

function LedgerMetric({ label, children }: { label: string; children: ReactNode }) {
    return (
        <div className="flex min-w-0 flex-col gap-0.5">
            <span className="text-xs text-muted">{label}</span>
            {children}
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
                    className="flex flex-wrap items-start gap-x-5 gap-y-2.5 border-b border-rule py-3 last:border-b-0"
                >
                    <div className="flex min-w-0 basis-36 shrink-0 flex-col gap-0.5">
                        <span className="text-sm font-bold text-ink whitespace-nowrap">
                            {formatEasternShortDateWithYear(trade.executedAt)}
                        </span>
                        <span className="text-xs font-mono text-muted whitespace-nowrap">
                            {formatEasternExactTime(trade.executedAt)}
                        </span>
                    </div>

                    <div className="ml-auto flex shrink-0 items-start gap-3">
                        {isBtc ? (
                            <div className="flex min-w-0 flex-col items-end gap-0.5">
                                <span className="text-xs text-muted">Agent</span>
                                <span className="text-sm text-muted whitespace-nowrap">
                                    {trade.agent}
                                </span>
                            </div>
                        ) : null}
                        <SideBadge side={trade.side} />
                    </div>

                    <div className="grid min-w-0 flex-1 basis-64 grid-cols-[repeat(auto-fit,minmax(min(100%,5rem),1fr))] gap-x-3 gap-y-2.5">
                        <LedgerMetric label="Quantity">
                            <span className="font-mono text-sm text-ink whitespace-nowrap">
                                {formatQuantity(trade.quantity)}
                            </span>
                        </LedgerMetric>
                        <LedgerMetric label="Price">
                            <span className="font-mono text-sm text-ink whitespace-nowrap">
                                {formatPrice(trade.price)}
                            </span>
                        </LedgerMetric>
                        <LedgerMetric label="Realized P&amp;L">
                            <RealizedPnl trade={trade} />
                        </LedgerMetric>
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

function formatLedgerMeta(
    assetLabel: string,
    agentLabel: string,
    hasData: boolean,
    totalTrades: number,
): string {
    if (!hasData) return `${assetLabel} · ${agentLabel}`;
    return `${assetLabel} · ${agentLabel} · ${totalTrades} ${totalTrades === 1 ? 'trade' : 'trades'}`;
}

function getLedgerAssetMeta(asset: 'SPY' | 'BTC/USD') {
    if (asset === 'BTC/USD') {
        return {
            isBtc: true,
            assetKey: 'btc' as const,
            assetLabel: 'BTC/USD',
            agentLabel: 'auto-go + Jev',
        };
    }
    return {
        isBtc: false,
        assetKey: 'spy' as const,
        assetLabel: 'SPY',
        agentLabel: 'auto-go',
    };
}

function LedgerHeader({ metaLabel, sidePad }: { metaLabel: string; sidePad: string }) {
    return (
        <div className={`flex flex-wrap items-baseline justify-between gap-3 ${sidePad}`}>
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

export function LiveTraderLedger({
    asset,
    ledger,
    onPageChange,
    embedded = false,
    isLoading = false,
}: LiveTraderLedgerProps) {
    const { isBtc, assetKey, assetLabel, agentLabel } = getLedgerAssetMeta(asset);
    const ledgerData = ledger && ledger.asset === assetKey && !ledger.unavailable ? ledger : null;
    const hasData = Boolean(ledgerData);
    const totalTrades = ledgerData?.totalTrades ?? 0;
    const page = ledgerData?.page ?? 1;
    const pageSize = ledgerData?.pageSize ?? 10;
    const totalPages = ledgerData?.totalPages ?? 1;
    const trades = ledgerData?.trades ?? [];
    const firstRow = totalTrades === 0 ? 0 : (page - 1) * pageSize + 1;
    const lastRow = Math.min(page * pageSize, totalTrades);
    const metaLabel = formatLedgerMeta(assetLabel, agentLabel, hasData, totalTrades);
    const sidePad = embedded ? 'px-4' : '';

    const content = (
        <>
            <LedgerHeader metaLabel={metaLabel} sidePad={sidePad} />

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
                            isLoading={isLoading}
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
                aria-busy={isLoading || undefined}
                className="flex min-w-0 flex-col gap-4 rounded border border-rule bg-stone py-4"
            >
                {content}
            </div>
        );
    }

    return (
        <Card
            data-testid="trade-ledger"
            aria-busy={isLoading || undefined}
            padding="sm"
            className="flex flex-col gap-4"
        >
            {content}
        </Card>
    );
}
