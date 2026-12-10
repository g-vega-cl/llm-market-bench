import type { LLMLeaderboardRow } from '@llm-market-bench/database';
import {
    Badge,
    Button,
    Card,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import type { LeaderboardSortDir, LeaderboardSortField } from '../api/fetch-leaderboard';
import { formatWinRate, getLeaderboardDisplayInfo } from '../lib/model-helper';

export const LEADERBOARD_PAGE_SIZE = 10;
export const MAX_PLOTTED_SERIES = 5;

interface LeaderboardTableProps {
    models: LLMLeaderboardRow[];
    selectedPortfolioIds: string[];
    currentPage: number;
    pageSize?: number;
    totalCount: number;
    sortField: LeaderboardSortField;
    sortOrder: LeaderboardSortDir;
    isFetching?: boolean;
    onSortChange: (field: LeaderboardSortField) => void;
    onPageChange: (page: number) => void;
    onToggleSelect: (portfolioId: string) => void;
}

export function formatRealizedPnl(pnl: number | null | undefined): string {
    if (pnl === null || pnl === undefined || !Number.isFinite(pnl)) return '—';
    const sign = pnl >= 0 ? '+' : '−';
    return `${sign}$${Math.abs(pnl).toLocaleString('en-US', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    })}`;
}

function formatReturn(value: number | null | undefined): string {
    if (value === null || value === undefined || !Number.isFinite(value)) return '—';
    return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
}

/**
 * One ranked row per competitor. Active rows carry a rank and three numbers;
 * rows idle for the whole window are pinned below them, unranked and labelled,
 * so a 0.00% bot can never look better than one that actually lost money.
 */
export function LeaderboardTable({
    models,
    selectedPortfolioIds,
    currentPage,
    pageSize = LEADERBOARD_PAGE_SIZE,
    totalCount,
    sortField,
    sortOrder,
    isFetching = false,
    onSortChange,
    onPageChange,
    onToggleSelect,
}: LeaderboardTableProps) {
    const totalPages = Math.max(1, Math.ceil(totalCount / pageSize));
    const safePage = Math.min(Math.max(currentPage, 1), totalPages);
    const startIdx = (safePage - 1) * pageSize;
    const endIdx = Math.min(startIdx + models.length, totalCount);
    const selectionMaxed = selectedPortfolioIds.length >= MAX_PLOTTED_SERIES;

    const renderSortIndicator = (field: LeaderboardSortField) => {
        if (sortField !== field) return <span className="text-voxel-muted pl-1">↕</span>;
        return sortOrder === 'asc' ? (
            <span className="text-accent pl-1">▲</span>
        ) : (
            <span className="text-accent pl-1">▼</span>
        );
    };

    const sortableHead = (field: LeaderboardSortField, label: string) => (
        <TableHead align="right">
            <Button
                type="button"
                size="sm"
                variant="outline"
                colorScheme="neutral"
                onClick={() => onSortChange(field)}
                aria-label={`Sort by ${label}`}
            >
                {label} {renderSortIndicator(field)}
            </Button>
        </TableHead>
    );

    return (
        <Card variant="default" padding="md" className="scene-scrim flex flex-col gap-4 min-w-0">
            <div className="flex flex-wrap justify-between items-center gap-2 min-w-0">
                <h2 className="text-sm font-bold text-voxel-ink">Standings</h2>
                <span className="text-xs font-normal text-voxel-muted font-mono">
                    {totalCount} competitors
                    {isFetching ? ' · updating…' : ''}
                </span>
            </div>

            <Table containerClassName="border-voxel-bevel-hi bg-voxel-trough">
                <TableHeader className="bg-voxel-surface border-b border-voxel-bevel-hi">
                    <TableRow isHoverable={false}>
                        <TableHead className="w-12 text-center">Plot</TableHead>
                        <TableHead className="w-16">Rank</TableHead>
                        <TableHead>Competitor</TableHead>
                        {sortableHead('return_pct', 'Return')}
                        {sortableHead('win_rate', 'Win Rate')}
                        {sortableHead('realized_pnl', 'Realized P&L')}
                    </TableRow>
                </TableHeader>
                <TableBody className="divide-white/5">
                    {models.length === 0 ? (
                        <TableRow isHoverable={false}>
                            <TableCell colSpan={6} align="center" tone="muted">
                                No competitors match this filter.
                            </TableCell>
                        </TableRow>
                    ) : (
                        models.map((model) => (
                            <LeaderboardTableRow
                                key={model.model_name}
                                model={model}
                                isPlotted={
                                    !!model.portfolio_id &&
                                    selectedPortfolioIds.includes(model.portfolio_id)
                                }
                                canPlot={!!model.portfolio_id}
                                selectionBlocked={selectionMaxed}
                                onToggleSelect={onToggleSelect}
                            />
                        ))
                    )}
                </TableBody>
            </Table>

            <div className="flex flex-wrap items-center justify-between gap-4 min-w-0">
                <p className="text-xs font-normal text-voxel-muted font-mono">
                    {totalCount > 0 && models.length > 0
                        ? `Showing ${startIdx + 1}–${endIdx} of ${totalCount}`
                        : 'No competitors match this filter'}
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
                    {selectedPortfolioIds.length}/{MAX_PLOTTED_SERIES} plotted · check a row to plot
                    its curve.{' '}
                    <Link to="/how-it-works" className="text-accent hover:underline">
                        How the numbers work →
                    </Link>
                </p>
            </div>
        </Card>
    );
}

function CompetitorCell({ model }: { model: LLMLeaderboardRow }) {
    const info = getLeaderboardDisplayInfo(model);
    const titleNode = model.recipe_id ? (
        <Link
            to="/recipes/$recipeId"
            params={{ recipeId: model.recipe_id }}
            className="font-bold text-voxel-ink text-sm hover:text-accent underline decoration-voxel-bevel-hi underline-offset-4 truncate"
        >
            {info.name}
        </Link>
    ) : model.portfolio_id ? (
        <Link
            to="/portfolios/$portfolioId"
            params={{ portfolioId: model.portfolio_id }}
            className="font-bold text-voxel-ink text-sm hover:text-accent underline decoration-voxel-bevel-hi underline-offset-4 truncate"
        >
            {info.name}
        </Link>
    ) : (
        <span className="font-bold text-voxel-ink text-sm truncate">{info.name}</span>
    );

    return (
        <div className="flex flex-col gap-0.5 min-w-0">
            <div className="flex flex-wrap items-center gap-2 min-w-0">
                <Badge colorScheme={info.badgeColor} variant="soft" size="xs">
                    {info.categoryLabel}
                </Badge>
                {titleNode}
            </div>
            <div className="text-xs font-normal text-voxel-muted truncate">
                {model.is_active === false ? 'No trades this window' : info.subtitle}
            </div>
        </div>
    );
}

function RankBadge({ rank }: { rank?: number | null }) {
    if (!rank) return <span className="text-voxel-muted">—</span>;
    const colorScheme =
        rank === 1 ? 'success' : rank === 2 ? 'accent' : rank === 3 ? 'warning' : 'neutral';
    return (
        <Badge colorScheme={colorScheme} variant="soft" size="xs">
            #{rank}
        </Badge>
    );
}

function LeaderboardTableRow({
    model,
    isPlotted,
    canPlot,
    selectionBlocked,
    onToggleSelect,
}: {
    model: LLMLeaderboardRow;
    isPlotted: boolean;
    canPlot: boolean;
    selectionBlocked: boolean;
    onToggleSelect: (portfolioId: string) => void;
}) {
    const info = getLeaderboardDisplayInfo(model);
    const isActive = model.is_active !== false;
    const returnTone = model.return_pct >= 0 ? 'positive' : 'negative';

    return (
        <TableRow
            isInactive={!isActive}
            className={`transition-colors border-b border-voxel-bevel-lo ${isPlotted ? 'bg-voxel-elevated' : ''}`}
        >
            <TableCell align="center">
                <input
                    type="checkbox"
                    aria-label={`Plot ${info.name} on the chart`}
                    checked={isPlotted}
                    disabled={!canPlot || (selectionBlocked && !isPlotted)}
                    onChange={() => {
                        if (model.portfolio_id) onToggleSelect(model.portfolio_id);
                    }}
                    className="h-4 w-4 rounded-none border-voxel-bevel-hi bg-voxel-trough accent-accent cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                />
            </TableCell>
            <TableCell className="font-mono tabular-nums">
                <RankBadge rank={isActive ? model.rank : undefined} />
            </TableCell>
            <TableCell className="min-w-0">
                <CompetitorCell model={model} />
            </TableCell>
            {isActive ? (
                <>
                    <TableCell
                        align="right"
                        tone={returnTone}
                        className="font-mono tabular-nums whitespace-nowrap"
                    >
                        {formatReturn(model.return_pct)}
                    </TableCell>
                    <TableCell
                        align="right"
                        tone="muted"
                        className="font-mono tabular-nums whitespace-nowrap"
                    >
                        {formatWinRate(model.win_rate)}
                    </TableCell>
                    <TableCell
                        align="right"
                        tone="muted"
                        className="font-mono tabular-nums whitespace-nowrap"
                    >
                        {formatRealizedPnl(model.realized_pnl)}
                    </TableCell>
                </>
            ) : (
                <>
                    <TableCell align="right" tone="muted">
                        —
                    </TableCell>
                    <TableCell align="right" tone="muted">
                        —
                    </TableCell>
                    <TableCell align="right" tone="muted">
                        —
                    </TableCell>
                </>
            )}
        </TableRow>
    );
}
