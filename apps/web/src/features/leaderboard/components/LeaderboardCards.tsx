import type {
    LeaderboardCategoryCounts,
    LLMLeaderboardRow,
    PortfolioTrustAudit,
    StrategyTrustVerdict,
} from '@llm-market-bench/database';
import { Badge, Button } from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import type {
    LeaderboardCategory,
    LeaderboardSortDir,
    LeaderboardSortField,
} from '../api/fetch-leaderboard';
import { MAX_PLOTTED_SERIES } from '../lib/constants';
import { getLeaderboardDisplayInfo } from '../lib/model-helper';

interface LeaderboardCardsProps {
    category: LeaderboardCategory;
    counts: LeaderboardCategoryCounts;
    rows: LLMLeaderboardRow[];
    plottedIds: string[];
    benchmarkTicker: string;
    benchmarkReturnPct: number | null;
    trustAudits?: Record<string, PortfolioTrustAudit>;
    currentPage: number;
    pageSize: number;
    totalCount: number;
    sortField: LeaderboardSortField;
    sortOrder: LeaderboardSortDir;
    isFetching?: boolean;
    onCategoryChange: (category: LeaderboardCategory) => void;
    onSortChange: (field: LeaderboardSortField) => void;
    onPageChange: (page: number) => void;
    onTogglePlot: (portfolioId: string) => void;
}

const COHORTS: { id: LeaderboardCategory; label: string }[] = [
    { id: 'all', label: 'All' },
    { id: 'llm', label: 'LLMs' },
    { id: 'system', label: 'System' },
];

const SORT_FIELDS: { field: LeaderboardSortField; label: string }[] = [
    { field: 'trust', label: 'Trustworthy' },
    { field: 'return_pct', label: 'Return' },
    { field: 'win_rate', label: 'Win' },
    { field: 'realized_pnl', label: 'P&L' },
];

export function formatReturn(value: number | null | undefined): string {
    if (value === null || value === undefined || !Number.isFinite(value)) return '—';
    return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
}

export function formatRealizedPnl(pnl: number | null | undefined): string {
    if (pnl === null || pnl === undefined || !Number.isFinite(pnl)) return '—';
    const sign = pnl >= 0 ? '+' : '−';
    return `${sign}$${Math.abs(pnl).toLocaleString('en-US', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    })}`;
}

/** The row's return measured against the benchmark the chart is drawing. */
export function formatBenchmarkDelta(
    returnPct: number | null | undefined,
    benchmarkReturnPct: number | null,
): string {
    if (
        returnPct === null ||
        returnPct === undefined ||
        !Number.isFinite(returnPct) ||
        benchmarkReturnPct === null ||
        !Number.isFinite(benchmarkReturnPct)
    ) {
        return '—';
    }
    const delta = returnPct - benchmarkReturnPct;
    return `${delta >= 0 ? '+' : ''}${delta.toFixed(1)}%`;
}

function toneFor(value: number | null | undefined): string {
    if (value === null || value === undefined || !Number.isFinite(value)) return 'text-voxel-muted';
    return value >= 0 ? 'text-success' : 'text-danger';
}

function rankColorScheme(rank: number | null | undefined) {
    if (rank === 1) return 'success' as const;
    if (rank === 2) return 'accent' as const;
    if (rank === 3) return 'warning' as const;
    return 'neutral' as const;
}

/**
 * One competitor per card, stacked at every width. The three numbers are the
 * page's whole claim — window return, the same return against the benchmark,
 * and realized P&L — so a phone reader never scrolls sideways to find them.
 */
export function LeaderboardCards({
    category,
    counts,
    rows,
    plottedIds,
    benchmarkTicker,
    benchmarkReturnPct,
    trustAudits = {},
    currentPage,
    pageSize,
    totalCount,
    sortField,
    sortOrder,
    isFetching = false,
    onCategoryChange,
    onSortChange,
    onPageChange,
    onTogglePlot,
}: LeaderboardCardsProps) {
    const totalPages = Math.max(1, Math.ceil(totalCount / pageSize));
    const safePage = Math.min(Math.max(currentPage, 1), totalPages);
    const startIdx = (safePage - 1) * pageSize;
    const endIdx = Math.min(startIdx + rows.length, totalCount);
    const selectionFull = plottedIds.length >= MAX_PLOTTED_SERIES;

    return (
        <section aria-labelledby="standings-heading" className="flex flex-col gap-4 min-w-0">
            <div className="flex flex-wrap items-center justify-between gap-2 min-w-0">
                <div className="flex flex-wrap items-baseline gap-2 min-w-0">
                    <h2 id="standings-heading" className="text-sm font-bold text-voxel-ink">
                        Standings
                    </h2>
                    <span className="text-xs font-normal text-voxel-muted font-mono">
                        {totalCount} competitors
                        {isFetching ? ' · updating…' : ''}
                    </span>
                </div>

                <div className="voxel-trough flex flex-wrap items-center gap-1 p-1">
                    {COHORTS.map((tab) => (
                        <Button
                            key={tab.id}
                            type="button"
                            size="sm"
                            variant={category === tab.id ? 'solid' : 'outline'}
                            colorScheme={category === tab.id ? 'accent' : 'neutral'}
                            aria-pressed={category === tab.id}
                            onClick={() => onCategoryChange(tab.id)}
                        >
                            {tab.label} ({counts[tab.id]})
                        </Button>
                    ))}
                </div>

                <div className="voxel-trough flex flex-wrap items-center gap-1 p-1">
                    {SORT_FIELDS.map(({ field, label }) => {
                        const active = sortField === field;
                        return (
                            <Button
                                key={field}
                                type="button"
                                size="sm"
                                variant={active ? 'solid' : 'outline'}
                                colorScheme={active ? 'accent' : 'neutral'}
                                aria-pressed={active}
                                aria-label={`Sort by ${label}`}
                                onClick={() => onSortChange(field)}
                            >
                                {label}
                                {active ? (sortOrder === 'asc' ? ' ▲' : ' ▼') : ''}
                            </Button>
                        );
                    })}
                </div>
            </div>

            {rows.length === 0 ? (
                <p className="text-xs font-normal text-voxel-muted">
                    No competitors match this filter.
                </p>
            ) : (
                <ol className="grid grid-cols-1 gap-2 min-w-0">
                    {rows.map((model) => {
                        const portfolioId = model.portfolio_id;
                        return (
                            <StandingCard
                                key={model.model_name}
                                model={model}
                                benchmarkTicker={benchmarkTicker}
                                benchmarkReturnPct={benchmarkReturnPct}
                                trustAudit={portfolioId ? trustAudits[portfolioId] : undefined}
                                isPlotted={!!portfolioId && plottedIds.includes(portfolioId)}
                                canPlot={!!portfolioId}
                                selectionFull={selectionFull}
                                onTogglePlot={onTogglePlot}
                            />
                        );
                    })}
                </ol>
            )}

            <div className="flex flex-wrap items-center justify-between gap-4 min-w-0">
                <p className="text-xs font-normal text-voxel-muted font-mono">
                    {totalCount > 0 && rows.length > 0
                        ? `Showing ${startIdx + 1}–${endIdx} of ${totalCount}`
                        : 'Nothing to show'}
                </p>

                {totalPages > 1 ? (
                    <nav
                        aria-label="Leaderboard pages"
                        className="flex flex-wrap items-center gap-2"
                    >
                        <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            colorScheme="neutral"
                            aria-disabled={safePage <= 1}
                            onClick={() => {
                                if (safePage > 1) onPageChange(safePage - 1);
                            }}
                        >
                            ← Prev
                        </Button>
                        <span
                            role="status"
                            className="text-xs font-normal font-mono text-voxel-muted px-2"
                        >
                            Page {safePage} of {totalPages}
                        </span>
                        <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            colorScheme="neutral"
                            aria-disabled={safePage >= totalPages}
                            onClick={() => {
                                if (safePage < totalPages) onPageChange(safePage + 1);
                            }}
                        >
                            Next →
                        </Button>
                    </nav>
                ) : null}

                <p className="text-xs font-normal text-voxel-muted ml-auto">
                    {plottedIds.length}/{MAX_PLOTTED_SERIES} plotted ·{' '}
                    {selectionFull ? 'remove a curve to plot another.' : 'tap Plot to add a curve.'}{' '}
                    <Link to="/how-it-works" className="text-accent hover:underline">
                        How the numbers work →
                    </Link>
                </p>
            </div>
        </section>
    );
}

function verdictColorScheme(
    verdict: StrategyTrustVerdict,
): 'success' | 'danger' | 'info' | 'neutral' {
    if (verdict === 'PROMOTED') return 'success';
    if (verdict === 'DECAYING') return 'danger';
    if (verdict === 'COLLECTING DATA') return 'info';
    return 'neutral';
}

function StandingCard({
    model,
    benchmarkTicker,
    benchmarkReturnPct,
    trustAudit,
    isPlotted,
    canPlot,
    selectionFull,
    onTogglePlot,
}: {
    model: LLMLeaderboardRow;
    benchmarkTicker: string;
    benchmarkReturnPct: number | null;
    trustAudit?: PortfolioTrustAudit;
    isPlotted: boolean;
    canPlot: boolean;
    selectionFull: boolean;
    onTogglePlot: (portfolioId: string) => void;
}) {
    const info = getLeaderboardDisplayInfo(model);
    const isActive = model.is_active !== false;
    const portfolioId = model.portfolio_id;
    const name = info.name;

    return (
        <li
            className={`voxel-card rounded-none p-3 flex flex-col gap-2 w-full min-w-0 h-full ${
                isPlotted ? 'is-plotted' : ''
            }`}
        >
            <div className="flex flex-wrap items-start justify-between gap-2 min-w-0">
                <div className="flex flex-wrap items-center gap-2 min-w-0">
                    {isActive && model.rank ? (
                        <Badge colorScheme={rankColorScheme(model.rank)} variant="soft" size="xs">
                            #{model.rank}
                        </Badge>
                    ) : null}
                    <Badge colorScheme={info.badgeColor} variant="soft" size="xs">
                        {info.categoryLabel}
                    </Badge>
                    {trustAudit ? (
                        <Badge
                            colorScheme={verdictColorScheme(trustAudit.verdict)}
                            variant="solid"
                            size="xs"
                        >
                            {trustAudit.verdict}
                        </Badge>
                    ) : null}
                    <CompetitorName model={model} name={name} />
                </div>
                <span
                    className={`font-mono text-sm font-bold tabular-nums shrink-0 ${
                        isActive ? toneFor(model.return_pct) : 'text-voxel-muted'
                    }`}
                >
                    {isActive ? formatReturn(model.return_pct) : '—'}
                </span>
            </div>

            <p className="text-xs font-normal text-voxel-muted min-w-0 truncate">
                {isActive ? info.subtitle : 'No trades this window'}
            </p>

            {trustAudit ? (
                <div className="voxel-trough px-3 py-2 grid grid-cols-[repeat(auto-fit,minmax(min(100%,16rem),1fr))] gap-x-4 gap-y-1 text-xs font-normal font-mono text-voxel-muted">
                    <span className="min-w-0 whitespace-nowrap">
                        vs SPY{' '}
                        <strong className={toneFor(trustAudit.excess_return_pct)}>
                            {formatReturn(trustAudit.excess_return_pct)}
                        </strong>
                    </span>
                    <span className="min-w-0 flex flex-wrap items-center gap-x-2">
                        <span className="whitespace-nowrap">
                            p-seq {trustAudit.p_seq.toFixed(3)}
                        </span>
                        <span className="whitespace-nowrap">
                            · q-BH {trustAudit.q_bh.toFixed(3)}
                        </span>
                    </span>
                    <span className="min-w-0 flex flex-wrap items-center gap-x-2">
                        <span className="whitespace-nowrap">
                            Alpaca {trustAudit.alpaca_match_pct.toFixed(0)}% since Dec 14 · all-time{' '}
                            {trustAudit.alpaca_all_time_match_pct.toFixed(0)}%
                        </span>
                        <span className="whitespace-nowrap">· {trustAudit.total_trades} fills</span>
                        <span className="whitespace-nowrap">
                            · {trustAudit.live_days}d
                            {trustAudit.days_needed ? `/${trustAudit.days_needed}d` : ''}
                        </span>
                    </span>
                    <span className="min-w-0 flex flex-wrap items-center gap-x-2">
                        <span className="whitespace-nowrap">
                            α/β {trustAudit.capm_alpha_annualized.toFixed(1)}%/
                            {trustAudit.capm_beta.toFixed(2)}
                        </span>
                        <span className="whitespace-nowrap">
                            · DD -{trustAudit.max_drawdown_pct.toFixed(1)}%
                        </span>
                    </span>
                </div>
            ) : (
                <div className="voxel-trough px-3 py-2 text-xs font-normal text-voxel-muted">
                    Pending first post-close audit
                </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-voxel-bevel-lo min-w-0 mt-auto">
                <StandingStats
                    model={model}
                    isActive={isActive}
                    benchmarkTicker={benchmarkTicker}
                    benchmarkReturnPct={benchmarkReturnPct}
                    showBenchmarkDelta={!trustAudit || benchmarkTicker !== 'SPY'}
                />

                <div className="flex flex-wrap items-center gap-2 ml-auto">
                    {portfolioId ? (
                        <Link
                            to="/portfolios/$portfolioId"
                            params={{ portfolioId }}
                            className="text-xs font-normal text-accent hover:underline whitespace-nowrap"
                        >
                            Ledger →
                        </Link>
                    ) : null}
                    {canPlot && portfolioId ? (
                        <PlotControl
                            portfolioId={portfolioId}
                            name={name}
                            isPlotted={isPlotted}
                            selectionFull={selectionFull}
                            onTogglePlot={onTogglePlot}
                        />
                    ) : (
                        <span className="text-xs font-normal text-voxel-muted">Not plottable</span>
                    )}
                </div>
            </div>
        </li>
    );
}

function CompetitorName({ model, name }: { model: LLMLeaderboardRow; name: string }) {
    const nameClass =
        'text-sm font-bold text-voxel-ink hover:text-accent underline decoration-voxel-bevel-hi underline-offset-4 min-w-0 truncate';

    if (model.portfolio_id) {
        return (
            <Link
                to="/portfolios/$portfolioId"
                params={{ portfolioId: model.portfolio_id }}
                className={nameClass}
            >
                {name}
            </Link>
        );
    }
    return <span className="text-sm font-bold text-voxel-ink min-w-0 truncate">{name}</span>;
}

function StandingStats({
    model,
    isActive,
    benchmarkTicker,
    benchmarkReturnPct,
    showBenchmarkDelta = true,
}: {
    model: LLMLeaderboardRow;
    isActive: boolean;
    benchmarkTicker: string;
    benchmarkReturnPct: number | null;
    showBenchmarkDelta?: boolean;
}) {
    const delta = benchmarkReturnPct === null ? null : model.return_pct - benchmarkReturnPct;

    return (
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 min-w-0">
            {showBenchmarkDelta ? (
                <span className="text-xs font-normal text-voxel-muted whitespace-nowrap">
                    vs {benchmarkTicker}{' '}
                    <span
                        className={`font-mono tabular-nums ${
                            isActive ? toneFor(delta) : 'text-voxel-muted'
                        }`}
                    >
                        {isActive
                            ? formatBenchmarkDelta(model.return_pct, benchmarkReturnPct)
                            : '—'}
                    </span>
                </span>
            ) : null}
            <span className="text-xs font-normal text-voxel-muted whitespace-nowrap">
                Realized{' '}
                <span
                    className={`font-mono tabular-nums ${
                        isActive ? toneFor(model.realized_pnl) : 'text-voxel-muted'
                    }`}
                >
                    {isActive ? formatRealizedPnl(model.realized_pnl) : '—'}
                </span>
            </span>
        </div>
    );
}

function PlotControl({
    portfolioId,
    name,
    isPlotted,
    selectionFull,
    onTogglePlot,
}: {
    portfolioId: string;
    name: string;
    isPlotted: boolean;
    selectionFull: boolean;
    onTogglePlot: (portfolioId: string) => void;
}) {
    return (
        <Button
            type="button"
            size="sm"
            variant={isPlotted ? 'solid' : 'outline'}
            colorScheme={isPlotted ? 'accent' : 'neutral'}
            aria-pressed={isPlotted}
            aria-label={`${isPlotted ? 'Remove' : 'Plot'} ${name} on the chart`}
            disabled={!isPlotted && selectionFull}
            onClick={() => onTogglePlot(portfolioId)}
        >
            {isPlotted ? 'Plotted' : 'Plot'}
        </Button>
    );
}
