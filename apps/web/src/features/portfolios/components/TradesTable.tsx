import type { TradeWithReasoning } from '@llm-market-bench/database';
import {
    Badge,
    Button,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from '@llm-market-bench/ui-design-system';
import * as React from 'react';
import { useEffect, useRef, useState } from 'react';
import {
    formatEasternDateTimeWithYear,
    formatEasternExactTime,
    formatEasternShortDateWithYear,
} from '~/utils/date';
import { ExecutionTraceView } from './ExecutionTraceView';

export type Trade = TradeWithReasoning;

/** A trade is verified when the venue holds an order for it, in any terminal-or-live state. */
const VERIFIED_STATUSES = new Set([
    'SUBMITTED',
    'PENDING',
    'PENDING_OPEN',
    'FILLED',
    'REJECTED',
    'CANCELED',
    'EXPIRED',
]);
/** NO_MIRROR is structural: this lane was never meant to send an order. */
const NOT_SENT_STATUSES = new Set(['NO_MIRROR']);

function formatAnchorLag(seconds: number): string {
    if (seconds < 60) return `+${seconds}s`;
    const mins = Math.round(seconds / 60);
    return `+${mins}m`;
}

const TRADES_PAGE_SIZE = 10;

/** Fixed row height keeps every page the same height so pagination cannot shift the page (CLS). */
const TRADE_ROW_HEIGHT = 140;

interface TradesTableProps {
    trades: Trade[];
}

export function TradesTable({ trades }: TradesTableProps) {
    const [expandedId, setExpandedId] = useState<string | null>(null);
    const [page, setPage] = useState(0);

    const totalTrades = trades?.length ?? 0;
    const totalPages = Math.max(1, Math.ceil(totalTrades / TRADES_PAGE_SIZE));
    const currentPage = Math.min(page, totalPages - 1);
    const pageStart = currentPage * TRADES_PAGE_SIZE;
    const pageTrades = trades?.slice(pageStart, pageStart + TRADES_PAGE_SIZE) ?? [];
    const firstShown = totalTrades === 0 ? 0 : pageStart + 1;
    const lastShown = Math.min(pageStart + TRADES_PAGE_SIZE, totalTrades);

    const expandedDetailRef = useRef<HTMLTableRowElement | null>(null);
    const [expandedDetailHeight, setExpandedDetailHeight] = useState(0);

    // Remember the height of an open detail row so paging away from it cannot change the table height.
    useEffect(() => {
        if (!expandedId) return;
        const row = expandedDetailRef.current;
        if (row) setExpandedDetailHeight(Math.round(row.getBoundingClientRect().height));
    }, [expandedId]);

    // If the ledger shrinks (refresh, filtered view) never leave the user on an empty page.
    React.useEffect(() => {
        if (page > totalPages - 1) setPage(totalPages - 1);
    }, [page, totalPages]);

    const goToPage = (nextPage: number) => {
        const clamped = Math.min(Math.max(nextPage, 0), totalPages - 1);
        if (clamped === currentPage) return;
        setPage(clamped);
    };

    return (
        <div className="overflow-hidden rounded border border-rule bg-surface">
            <div className="overflow-x-auto">
                <table className="w-full min-w-[700px] text-left border-separate border-spacing-0">
                    <TableHeader>
                        <TableRow isHoverable={false}>
                            <TableHead>Executed At</TableHead>
                            <TableHead>Ticker</TableHead>
                            <TableHead>Signal</TableHead>
                            <TableHead>Alpaca</TableHead>
                            <TableHead align="right">Qty</TableHead>
                            <TableHead align="right">Price</TableHead>
                            <TableHead align="right">Total</TableHead>
                            <TableHead align="right">PnL</TableHead>
                        </TableRow>
                    </TableHeader>
                    <TableBody>
                        {pageTrades.map((trade) => (
                            <React.Fragment key={trade.id}>
                                <TableRow
                                    className="cursor-pointer group"
                                    style={{ height: TRADE_ROW_HEIGHT }}
                                    onClick={() =>
                                        setExpandedId(expandedId === trade.id ? null : trade.id)
                                    }
                                >
                                    <TableCell tone="muted" className="whitespace-nowrap">
                                        {trade.executed_at ? (
                                            <div className="flex flex-col">
                                                <span className="font-bold text-ink">
                                                    {formatEasternShortDateWithYear(
                                                        trade.executed_at,
                                                    )}
                                                </span>
                                                <span className="text-xs text-muted font-mono">
                                                    {formatEasternExactTime(trade.executed_at)}
                                                </span>
                                            </div>
                                        ) : (
                                            '-'
                                        )}
                                    </TableCell>
                                    <TableCell>
                                        <div className="flex items-center gap-2">
                                            <span
                                                className={`transition-transform duration-200 ${expandedId === trade.id ? 'rotate-90' : ''}`}
                                            >
                                                <svg
                                                    className="w-4 h-4 text-muted"
                                                    fill="none"
                                                    viewBox="0 0 24 24"
                                                    stroke="currentColor"
                                                    aria-hidden="true"
                                                >
                                                    <path
                                                        strokeLinecap="round"
                                                        strokeLinejoin="round"
                                                        strokeWidth={2}
                                                        d="M9 5l7 7-7 7"
                                                    />
                                                </svg>
                                            </span>
                                            {trade.ticker}
                                            <Button
                                                type="button"
                                                variant="outline"
                                                colorScheme="neutral"
                                                size="sm"
                                                aria-label={`Inspect ${trade.ticker} trade`}
                                                aria-expanded={expandedId === trade.id}
                                                onClick={(event) => {
                                                    event.stopPropagation();
                                                    setExpandedId(
                                                        expandedId === trade.id ? null : trade.id,
                                                    );
                                                }}
                                            >
                                                Inspect
                                            </Button>
                                        </div>
                                    </TableCell>
                                    <TableCell>
                                        <Badge
                                            variant="soft"
                                            colorScheme={
                                                trade.signal.toUpperCase() === 'BUY'
                                                    ? 'success'
                                                    : 'danger'
                                            }
                                            size="sm"
                                        >
                                            {trade.signal}
                                        </Badge>
                                    </TableCell>
                                    <TableCell>
                                        <div className="flex flex-col items-start gap-2">
                                            {(() => {
                                                const alpacaStatus = (
                                                    trade.alpaca_status ?? ''
                                                ).toUpperCase();
                                                return VERIFIED_STATUSES.has(alpacaStatus) ? (
                                                    <>
                                                        <a
                                                            href="https://paper.alpaca.markets/orders"
                                                            target="_blank"
                                                            rel="noopener noreferrer"
                                                            className="inline-block transition-opacity hover:opacity-80"
                                                            aria-label={
                                                                trade.alpaca_order_id
                                                                    ? `Verified 1-share venue receipt ${trade.alpaca_order_id}`
                                                                    : 'Alpaca orders'
                                                            }
                                                            onClick={(e) => e.stopPropagation()}
                                                        >
                                                            <Badge
                                                                variant="soft"
                                                                colorScheme={
                                                                    alpacaStatus === 'FILLED'
                                                                        ? 'success'
                                                                        : alpacaStatus ===
                                                                                'SUBMITTED' ||
                                                                            alpacaStatus ===
                                                                                'PENDING' ||
                                                                            alpacaStatus ===
                                                                                'PENDING_OPEN'
                                                                          ? 'warning'
                                                                          : 'danger'
                                                                }
                                                                size="sm"
                                                            >
                                                                {trade.alpaca_status}
                                                            </Badge>
                                                        </a>
                                                        <span className="text-xs font-normal text-muted">
                                                            1-share receipt
                                                        </span>
                                                    </>
                                                ) : NOT_SENT_STATUSES.has(alpacaStatus) ? (
                                                    <span className="inline-block">
                                                        <Badge
                                                            variant="soft"
                                                            colorScheme="neutral"
                                                            size="sm"
                                                        >
                                                            NOT SENT
                                                        </Badge>
                                                    </span>
                                                ) : (
                                                    <span className="inline-block">
                                                        <Badge
                                                            variant="soft"
                                                            colorScheme="neutral"
                                                            size="sm"
                                                        >
                                                            UNATTESTED
                                                        </Badge>
                                                    </span>
                                                );
                                            })()}
                                            {trade.onchain_proof ? (
                                                <a
                                                    href={`https://basescan.org/tx/${trade.onchain_proof.tx_hash}`}
                                                    target="_blank"
                                                    rel="noopener noreferrer"
                                                    className="inline-block transition-opacity hover:opacity-80"
                                                    aria-label={`View Base anchor transaction ${trade.onchain_proof.tx_hash}`}
                                                    onClick={(e) => e.stopPropagation()}
                                                >
                                                    <Badge
                                                        variant="soft"
                                                        colorScheme={
                                                            trade.onchain_proof.is_delayed
                                                                ? 'warning'
                                                                : 'success'
                                                        }
                                                        size="xs"
                                                    >
                                                        {trade.onchain_proof.is_delayed
                                                            ? `BASE DELAYED ${formatAnchorLag(trade.onchain_proof.anchor_lag_seconds)}`
                                                            : `BASE ${formatAnchorLag(trade.onchain_proof.anchor_lag_seconds)}`}
                                                    </Badge>
                                                </a>
                                            ) : null}
                                            {trade.audit_flag ? (
                                                <Badge
                                                    variant="soft"
                                                    colorScheme="warning"
                                                    size="xs"
                                                >
                                                    {trade.audit_flag === 'NON_TRADING_DAY'
                                                        ? 'HOLIDAY'
                                                        : 'BAD_PRICE'}
                                                </Badge>
                                            ) : null}
                                        </div>
                                    </TableCell>
                                    <TableCell align="right">{trade.quantity}</TableCell>
                                    <TableCell align="right">
                                        $
                                        {Number(trade.price).toLocaleString('en-US', {
                                            minimumFractionDigits: 2,
                                            maximumFractionDigits: 2,
                                        })}
                                    </TableCell>
                                    <TableCell align="right">
                                        $
                                        {Number(trade.total_cost).toLocaleString('en-US', {
                                            minimumFractionDigits: 2,
                                            maximumFractionDigits: 2,
                                        })}
                                    </TableCell>
                                    <TableCell align="right">
                                        {trade.realized_pnl !== null &&
                                        trade.realized_pnl !== undefined ? (
                                            <div className="flex flex-col items-end">
                                                <span
                                                    className={`font-bold ${trade.realized_pnl >= 0 ? 'text-success' : 'text-danger'}`}
                                                >
                                                    {trade.realized_pnl >= 0 ? '+' : '-'}$
                                                    {Math.abs(trade.realized_pnl).toLocaleString(
                                                        'en-US',
                                                        {
                                                            minimumFractionDigits: 2,
                                                            maximumFractionDigits: 2,
                                                        },
                                                    )}
                                                </span>
                                                <Badge
                                                    size="xs"
                                                    variant="soft"
                                                    colorScheme={
                                                        trade.realized_pnl >= 0
                                                            ? 'success'
                                                            : 'danger'
                                                    }
                                                >
                                                    {trade.realized_pnl >= 0 ? '+' : ''}
                                                    {trade.realized_pnl_pct?.toFixed(2)}%
                                                </Badge>
                                            </div>
                                        ) : (
                                            <span className="text-muted">—</span>
                                        )}
                                    </TableCell>
                                </TableRow>
                                {expandedId === trade.id && (
                                    <TableRow
                                        isHoverable={false}
                                        className="bg-stone"
                                        ref={(node) => {
                                            expandedDetailRef.current = node;
                                        }}
                                    >
                                        <TableCell colSpan={8} className="py-4">
                                            <div className="flex flex-col gap-4">
                                                <div className="flex flex-wrap items-center gap-4 text-xs border-b border-rule pb-3">
                                                    {trade.executed_at && (
                                                        <div className="flex items-center gap-1.5">
                                                            <span className="text-muted font-normal">
                                                                Executed:
                                                            </span>
                                                            <Badge
                                                                variant="soft"
                                                                colorScheme="neutral"
                                                                size="sm"
                                                                className="font-mono"
                                                            >
                                                                {formatEasternDateTimeWithYear(
                                                                    trade.executed_at,
                                                                )}{' '}
                                                                (
                                                                {formatEasternExactTime(
                                                                    trade.executed_at,
                                                                )}
                                                                )
                                                            </Badge>
                                                        </div>
                                                    )}
                                                    {trade.alpaca_filled_at && (
                                                        <div className="flex items-center gap-1.5">
                                                            <span className="text-muted font-normal">
                                                                Alpaca Filled:
                                                            </span>
                                                            <Badge
                                                                variant="soft"
                                                                colorScheme="success"
                                                                size="sm"
                                                                className="font-mono"
                                                            >
                                                                {formatEasternDateTimeWithYear(
                                                                    trade.alpaca_filled_at,
                                                                )}{' '}
                                                                (
                                                                {formatEasternExactTime(
                                                                    trade.alpaca_filled_at,
                                                                )}
                                                                )
                                                            </Badge>
                                                        </div>
                                                    )}
                                                    {trade.alpaca_order_id && (
                                                        <div className="flex items-center gap-1.5">
                                                            <span className="text-muted font-normal">
                                                                Order ID:
                                                            </span>
                                                            <Badge
                                                                variant="soft"
                                                                colorScheme="neutral"
                                                                size="sm"
                                                                className="font-mono"
                                                            >
                                                                {trade.alpaca_order_id}
                                                            </Badge>
                                                        </div>
                                                    )}
                                                </div>
                                                {trade.onchain_proof && (
                                                    <div className="paper-slot flex flex-col gap-2 p-4 rounded min-w-0">
                                                        <div className="flex flex-wrap items-baseline justify-between gap-2 min-w-0">
                                                            <span className="text-sm font-bold text-ink">
                                                                On-Chain Anchor (Base)
                                                            </span>
                                                            <span
                                                                className={`text-xs font-normal font-mono whitespace-nowrap ${
                                                                    trade.onchain_proof.is_delayed
                                                                        ? 'text-accent'
                                                                        : 'text-success'
                                                                }`}
                                                            >
                                                                {trade.onchain_proof.is_delayed
                                                                    ? `DELAYED ${formatAnchorLag(trade.onchain_proof.anchor_lag_seconds)}`
                                                                    : `LIVE ${formatAnchorLag(trade.onchain_proof.anchor_lag_seconds)}`}
                                                            </span>
                                                        </div>
                                                        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-xs font-normal font-mono text-muted min-w-0">
                                                            <span className="whitespace-nowrap">
                                                                Nonce #{trade.onchain_proof.nonce}
                                                            </span>
                                                            <span className="whitespace-nowrap">
                                                                Block{' '}
                                                                {formatEasternDateTimeWithYear(
                                                                    trade.onchain_proof
                                                                        .block_timestamp,
                                                                )}{' '}
                                                                (
                                                                {formatEasternExactTime(
                                                                    trade.onchain_proof
                                                                        .block_timestamp,
                                                                )}
                                                                )
                                                            </span>
                                                            <a
                                                                href={`https://basescan.org/tx/${trade.onchain_proof.tx_hash}`}
                                                                target="_blank"
                                                                rel="noopener noreferrer"
                                                                className="text-accent hover:underline break-all"
                                                            >
                                                                tx {trade.onchain_proof.tx_hash}
                                                            </a>
                                                        </div>
                                                        {trade.onchain_proof.reasoning_sha256 ? (
                                                            <span className="text-xs font-normal font-mono text-muted break-all">
                                                                reasoning_sha256{' '}
                                                                {
                                                                    trade.onchain_proof
                                                                        .reasoning_sha256
                                                                }
                                                            </span>
                                                        ) : null}
                                                    </div>
                                                )}
                                                {(trade.audit_flag ||
                                                    (trade.alpaca_status ?? '').toUpperCase() ===
                                                        'BACKFILLED') && (
                                                    <div className="paper-slot flex flex-col gap-2 p-4 rounded">
                                                        {trade.audit_flag && (
                                                            <>
                                                                <span className="text-xs font-normal uppercase tracking-wider text-warning">
                                                                    AUDIT EVIDENCE
                                                                </span>
                                                                <p className="text-xs font-normal text-ink whitespace-pre-wrap break-words">
                                                                    {trade.audit_note ||
                                                                        trade.audit_flag}
                                                                </p>
                                                            </>
                                                        )}
                                                        {(
                                                            trade.alpaca_status ?? ''
                                                        ).toUpperCase() === 'BACKFILLED' && (
                                                            <p className="text-xs font-normal text-muted whitespace-pre-wrap break-words">
                                                                Reconstructed post-market via
                                                                historical session bars
                                                            </p>
                                                        )}
                                                    </div>
                                                )}
                                                <h4 className="flex items-center gap-2 text-sm font-bold text-ink tracking-tight">
                                                    <span className="w-1.5 h-1.5 rounded bg-accent" />
                                                    Thinking Process
                                                </h4>
                                                <div className="bg-surface border border-rule rounded p-4 sm:p-6">
                                                    <p className="text-muted leading-relaxed whitespace-pre-wrap text-xs font-normal">
                                                        {trade.reasoning}
                                                    </p>
                                                </div>
                                                <ExecutionTraceView
                                                    trace={trade.metadata?.execution_trace}
                                                />
                                            </div>
                                        </TableCell>
                                    </TableRow>
                                )}
                            </React.Fragment>
                        ))}
                        {totalTrades > 0 &&
                            currentPage === totalPages - 1 &&
                            pageTrades.length < TRADES_PAGE_SIZE &&
                            Array.from(
                                { length: TRADES_PAGE_SIZE - pageTrades.length },
                                (_, index) => (
                                    <tr
                                        key={`filler-${index}`}
                                        style={{ height: TRADE_ROW_HEIGHT }}
                                        className="border-b-0"
                                    >
                                        <td colSpan={8} className="bg-transparent p-0 border-b-0" />
                                    </tr>
                                ),
                            )}
                        {expandedId &&
                            !pageTrades.some((trade) => trade.id === expandedId) &&
                            expandedDetailHeight > 0 && (
                                <tr
                                    key="expanded-detail-filler"
                                    style={{ height: expandedDetailHeight }}
                                    className="border-b-0"
                                >
                                    <td colSpan={8} className="bg-transparent p-0 border-b-0" />
                                </tr>
                            )}
                        {!(pageTrades.length > 0) && (
                            <TableRow isHoverable={false}>
                                <TableCell
                                    colSpan={8}
                                    align="center"
                                    tone="muted"
                                    className="py-12"
                                >
                                    No recent trades found for this agent.
                                </TableCell>
                            </TableRow>
                        )}
                    </TableBody>
                </table>
            </div>
            {totalTrades > 0 && (
                <div className="border-t border-rule bg-surface px-4 py-3">
                    <div className="flex flex-col items-start gap-2 sm:flex-row sm:items-center sm:justify-between">
                        <p className="text-xs text-muted" role="status">
                            Showing{' '}
                            <span className="font-mono text-ink">
                                {firstShown}–{lastShown}
                            </span>{' '}
                            of <span className="font-mono text-ink">{totalTrades}</span> trades
                        </p>
                        <div className="flex items-center gap-2">
                            <span className="font-mono text-xs text-muted">
                                Page {currentPage + 1} of {totalPages}
                            </span>
                            <Button
                                type="button"
                                variant="outline"
                                colorScheme="neutral"
                                size="sm"
                                disabled={currentPage === 0}
                                aria-label="Previous page of trades"
                                onClick={() => goToPage(currentPage - 1)}
                            >
                                Previous
                            </Button>
                            <Button
                                type="button"
                                variant="outline"
                                colorScheme="neutral"
                                size="sm"
                                disabled={currentPage >= totalPages - 1}
                                aria-label="Next page of trades"
                                onClick={() => goToPage(currentPage + 1)}
                            >
                                Next
                            </Button>
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
}
