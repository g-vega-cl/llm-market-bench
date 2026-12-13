import type { LLMLeaderboardRow } from '@llm-market-bench/database';
import { Badge, Skeleton } from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import { formatWinRate, getLeaderboardDisplayInfo } from '../lib/model-helper';
import { formatBenchmarkDelta, formatReturn } from './LeaderboardCards';

export interface LeaderboardPodiumProps {
    rows?: LLMLeaderboardRow[];
    benchmarkTicker: string;
    benchmarkReturnPct: number | null;
    /** The window the read was made for, shown so a stale card set cannot pass for fresh. */
    periodLabel: string;
    isUpdating?: boolean;
    hasError?: boolean;
}

function toneFor(value: number | null | undefined): string {
    if (value === null || value === undefined || !Number.isFinite(value)) {
        return 'text-voxel-muted';
    }
    return value >= 0 ? 'text-success' : 'text-danger';
}

/**
 * The three best returns of the selected window and cohort, directly under the
 * audit strip.
 *
 * Every figure is a field of the ranking row: `return_pct`, the delta against
 * the benchmark the chart is drawing, `win_rate` and `total_trades`. The card is
 * a link to the portfolio's own ledger, which is where the receipt lives — the
 * trio never invents an order id.
 */
export function LeaderboardPodium({
    rows = [],
    benchmarkTicker,
    benchmarkReturnPct,
    periodLabel,
    isUpdating = false,
    hasError = false,
}: LeaderboardPodiumProps) {
    if (hasError) {
        return (
            <p className="voxel-trough px-3 py-2 text-xs font-normal text-voxel-muted">
                Winners unavailable for {periodLabel} — the standings below are unaffected.
            </p>
        );
    }

    if (rows.length === 0) {
        return (
            <div
                className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))] gap-3"
                aria-hidden="true"
            >
                <Skeleton variant="block" className="h-32" />
                <Skeleton variant="block" className="h-32" />
                <Skeleton variant="block" className="h-32" />
            </div>
        );
    }

    return (
        <ul
            className={`grid grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))] gap-3 min-w-0 ${
                isUpdating ? 'opacity-60' : ''
            }`}
            aria-busy={isUpdating || undefined}
        >
            {rows.map((row, index) => {
                const info = getLeaderboardDisplayInfo(row);
                const portfolioId = row.portfolio_id;
                if (!portfolioId) return null;

                return (
                    <li key={portfolioId} className="min-w-0 h-full">
                        <Link
                            to="/portfolios/$portfolioId"
                            params={{ portfolioId }}
                            className="voxel-card rounded-none p-4 flex flex-col gap-3 min-w-0 h-full hover:border-accent transition-colors"
                        >
                            <div className="flex items-start justify-between gap-3 min-w-0">
                                <div className="flex flex-col items-start gap-1 min-w-0">
                                    <span className="font-mono text-xs font-normal text-voxel-muted whitespace-nowrap">
                                        RANK {index + 1}
                                    </span>
                                    <Badge colorScheme={info.badgeColor} variant="soft" size="xs">
                                        {info.categoryLabel}
                                    </Badge>
                                </div>
                                <span
                                    className={`font-mono text-sm font-bold tabular-nums shrink-0 ${toneFor(
                                        row.return_pct,
                                    )}`}
                                >
                                    {formatReturn(row.return_pct)}
                                </span>
                            </div>

                            <div className="flex flex-col gap-1 min-w-0">
                                <span className="text-sm font-bold text-voxel-ink truncate">
                                    {info.name}
                                </span>
                                {info.subtitle && info.subtitle !== info.name ? (
                                    <span className="font-mono text-xs font-normal text-voxel-muted truncate">
                                        {info.subtitle}
                                    </span>
                                ) : null}
                            </div>

                            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 pt-2 border-t border-voxel-bevel-lo font-mono text-xs font-normal text-voxel-muted min-w-0 mt-auto">
                                <span className="whitespace-nowrap">
                                    vs {benchmarkTicker}{' '}
                                    <strong
                                        className={toneFor(
                                            row.return_pct === null ||
                                                row.return_pct === undefined ||
                                                benchmarkReturnPct === null
                                                ? null
                                                : row.return_pct - benchmarkReturnPct,
                                        )}
                                    >
                                        {formatBenchmarkDelta(row.return_pct, benchmarkReturnPct)}
                                    </strong>
                                </span>
                                <span className="whitespace-nowrap">
                                    {formatWinRate(row.win_rate)} win · {row.total_trades ?? 0}{' '}
                                    trades
                                </span>
                            </div>
                        </Link>
                    </li>
                );
            })}
        </ul>
    );
}
