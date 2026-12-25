import type {
    ArenaPortfolioMeta,
    LeaderboardEntityType,
    LLMLeaderboardRow,
    PortfolioTrustAudit,
    StrategyTrustVerdict,
} from '@llm-market-bench/database';
import {
    Badge,
    Button,
    Select,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from '@llm-market-bench/ui-design-system';
import { Link, useNavigate } from '@tanstack/react-router';
import * as React from 'react';
import { isLlmOwnerId } from '~/config/models';
import { isArchivedPortfolio } from '~/features/portfolios/lib/config';
import { isArenaEligible, rankTrustAudits, VERDICT_TIER } from '../lib/arena-timeline';
import { getModelDisplayInfo } from '../lib/model-helper';
import {
    CohortDistributionPlot,
    type CohortDotItem,
    summarizeCohortDistribution,
} from './CohortDistributionPlot';

type AuditGateFilter = 'ALL' | 'CLEARED' | 'NO EDGE' | 'COLLECTING DATA' | 'PROMOTED';
type CategoryFilter = 'all' | LeaderboardEntityType;
type AuditSortKey = 'name' | 'live_days' | 'excess' | 'p_seq' | 'q_bh' | 'match' | 'verdict';
type SortDirection = 'asc' | 'desc';

interface AuditSortColumn {
    key: AuditSortKey;
    label: string;
    align: 'left' | 'right';
    defaultDirection: SortDirection;
}

const AUDIT_SORT_COLUMNS: AuditSortColumn[] = [
    { key: 'name', label: 'Portfolio / Model', align: 'left', defaultDirection: 'asc' },
    { key: 'live_days', label: 'Live sessions', align: 'right', defaultDirection: 'desc' },
    { key: 'excess', label: 'Excess vs SPY', align: 'right', defaultDirection: 'desc' },
    { key: 'p_seq', label: "Chance it's luck (p_seq)", align: 'right', defaultDirection: 'desc' },
    { key: 'q_bh', label: 'Adjusted chance (q_bh)', align: 'right', defaultDirection: 'desc' },
    {
        key: 'match',
        label: 'Independent ledger (since Dec 14)',
        align: 'right',
        defaultDirection: 'desc',
    },
    { key: 'verdict', label: 'Verdict Gate', align: 'right', defaultDirection: 'asc' },
];

function auditSortValue(item: EnrichedAuditRow, key: AuditSortKey): number | string {
    const audit = item.audit;
    switch (key) {
        case 'name':
            return item.name.toLowerCase();
        case 'live_days':
            return audit.live_days;
        case 'excess':
            return audit.excess_return_pct;
        case 'p_seq':
            return audit.p_seq;
        case 'q_bh':
            return audit.q_bh;
        case 'match':
            return audit.alpaca_match_pct;
        case 'verdict':
            return VERDICT_TIER[audit.verdict] ?? 4;
    }
}

function sortGlyph(direction: SortDirection | null): string {
    if (direction === 'asc') return '↑';
    if (direction === 'desc') return '↓';
    return '↕';
}

interface PortfolioTrustAuditsTableProps {
    trustAudits: Record<string, PortfolioTrustAudit>;
    portfoliosMeta: Record<string, ArenaPortfolioMeta>;
    leaderboardRows: LLMLeaderboardRow[];
}

interface EnrichedAuditRow {
    audit: PortfolioTrustAudit;
    name: string;
    entityType: LeaderboardEntityType;
    categoryLabel: 'LLM' | 'System' | 'User Bot';
}

function classifyOwner(ownerId: string): Pick<EnrichedAuditRow, 'entityType' | 'categoryLabel'> {
    const isLlm = isLlmOwnerId(ownerId);
    return isLlm
        ? { entityType: 'llm', categoryLabel: 'LLM' }
        : { entityType: 'system', categoryLabel: 'System' };
}

function buildEnrichedAuditRows(
    trustAudits: Record<string, PortfolioTrustAudit>,
    portfoliosMeta: Record<string, ArenaPortfolioMeta>,
    leaderboardRows: LLMLeaderboardRow[],
): EnrichedAuditRow[] {
    const rowByPortfolioId = new Map<string, LLMLeaderboardRow>();
    for (const r of leaderboardRows) {
        if (r.portfolio_id) rowByPortfolioId.set(r.portfolio_id, r);
    }

    const rows: EnrichedAuditRow[] = [];
    for (const audit of rankTrustAudits(Object.values(trustAudits))) {
        const meta = portfoliosMeta[audit.portfolio_id];
        const lbRow = rowByPortfolioId.get(audit.portfolio_id);
        const ownerId = meta?.owner_id ?? lbRow?.model_name ?? null;
        if (ownerId && isArchivedPortfolio(ownerId)) continue;

        if (meta) {
            rows.push({
                audit,
                name: meta.name,
                ...classifyOwner(meta.owner_id),
            });
        } else if (lbRow) {
            rows.push({
                audit,
                name: getModelDisplayInfo(lbRow.model_name).name,
                ...classifyOwner(lbRow.model_name),
            });
        } else {
            // No owner metadata: label as System and never render a bare 8-char id slice.
            rows.push({
                audit,
                name: audit.portfolio_id,
                entityType: 'system',
                categoryLabel: 'System',
            });
        }
    }
    return rows;
}

function isExceptionVerdict(verdict: StrategyTrustVerdict): verdict is 'PROMOTED' | 'DECAYING' {
    return verdict === 'PROMOTED' || verdict === 'DECAYING';
}

function verdictBadgeColor(verdict: 'PROMOTED' | 'DECAYING'): 'success' | 'danger' {
    return verdict === 'PROMOTED' ? 'success' : 'danger';
}

function formatSignedPct(value: number): string {
    if (!Number.isFinite(value)) return '—';
    return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
}

function AuditTableRow({
    item,
    isSelected,
    onOpen,
}: {
    item: EnrichedAuditRow;
    isSelected: boolean;
    onOpen: (portfolioId: string) => void;
}) {
    const { audit, name, categoryLabel } = item;
    const isPos = audit.excess_return_pct >= 0;

    const handleKeyDown = (event: React.KeyboardEvent<HTMLTableRowElement>) => {
        if (event.target !== event.currentTarget) return;
        if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            onOpen(audit.portfolio_id);
        }
    };

    return (
        <TableRow
            tabIndex={0}
            data-selected={isSelected ? 'true' : undefined}
            className={`cursor-pointer active:bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent${
                isSelected ? ' bg-parchment' : ''
            }`}
            onClick={() => onOpen(audit.portfolio_id)}
            onKeyDown={handleKeyDown}
        >
            <TableCell>
                <div className="flex flex-col gap-1 min-w-0">
                    <Link
                        to="/portfolios/$portfolioId"
                        params={{ portfolioId: audit.portfolio_id }}
                        onClick={(e) => e.stopPropagation()}
                        className="text-sm font-bold text-ink hover:text-accent hover:underline truncate"
                    >
                        {name}
                    </Link>
                    <span className="text-xs font-normal font-mono text-muted whitespace-nowrap">
                        {categoryLabel} · {audit.total_trades} trades
                    </span>
                </div>
            </TableCell>
            <TableCell align="right">
                <span className="font-mono text-xs font-normal tabular-nums text-ink whitespace-nowrap">
                    {audit.live_days} {audit.live_days === 1 ? 'session' : 'sessions'}
                </span>
            </TableCell>
            <TableCell align="right">
                <span
                    className={`font-mono text-xs font-normal tabular-nums ${
                        isPos ? 'text-success' : 'text-danger'
                    }`}
                >
                    {formatSignedPct(audit.excess_return_pct)}
                </span>
            </TableCell>
            <TableCell align="right">
                <span className="font-mono text-xs font-normal tabular-nums text-ink">
                    {audit.p_seq.toFixed(3)}
                </span>
            </TableCell>
            <TableCell align="right">
                <span className="font-mono text-xs font-normal tabular-nums text-muted">
                    {audit.q_bh.toFixed(3)}
                </span>
            </TableCell>
            <TableCell align="right">
                <div className="flex flex-col items-end gap-0.5 font-mono text-xs font-normal tabular-nums">
                    <span className="text-ink whitespace-nowrap">
                        {audit.alpaca_match_pct.toFixed(0)}% matched
                    </span>
                    <span className="text-muted whitespace-nowrap">
                        all-time {audit.alpaca_all_time_match_pct.toFixed(0)}%
                    </span>
                </div>
            </TableCell>
            <TableCell align="right">
                <div className="flex items-center justify-end gap-2">
                    {isExceptionVerdict(audit.verdict) ? (
                        <Badge
                            variant="solid"
                            colorScheme={verdictBadgeColor(audit.verdict)}
                            size="xs"
                            className="whitespace-nowrap"
                        >
                            {audit.verdict}
                        </Badge>
                    ) : (
                        <span className="text-xs font-normal uppercase tracking-wider text-muted whitespace-nowrap">
                            {audit.verdict}
                        </span>
                    )}
                    <span aria-hidden="true" className="text-muted font-mono">
                        ›
                    </span>
                </div>
            </TableCell>
        </TableRow>
    );
}

export function PortfolioTrustAuditsTable({
    trustAudits,
    portfoliosMeta,
    leaderboardRows,
}: PortfolioTrustAuditsTableProps) {
    const navigate = useNavigate();
    const [gateFilter, setGateFilter] = React.useState<AuditGateFilter>('ALL');
    const [categoryFilter, setCategoryFilter] = React.useState<CategoryFilter>('all');
    const [selectedPortfolioId, setSelectedPortfolioId] = React.useState<string | null>(null);
    const [sort, setSort] = React.useState<{
        key: AuditSortKey;
        direction: SortDirection;
    } | null>(null);

    const handleSort = (column: AuditSortColumn) => {
        setSort((current) =>
            current?.key === column.key
                ? {
                      key: column.key,
                      direction: current.direction === 'asc' ? 'desc' : 'asc',
                  }
                : { key: column.key, direction: column.defaultDirection },
        );
    };

    const enrichedRows = React.useMemo<EnrichedAuditRow[]>(
        () => buildEnrichedAuditRows(trustAudits, portfoliosMeta, leaderboardRows),
        [trustAudits, portfoliosMeta, leaderboardRows],
    );

    const counts = React.useMemo(() => {
        return {
            all: enrichedRows.length,
            cleared: enrichedRows.filter((r) => isArenaEligible(r.audit)).length,
            noEdge: enrichedRows.filter((r) => r.audit.verdict === 'NO EDGE').length,
            collecting: enrichedRows.filter((r) => r.audit.verdict === 'COLLECTING DATA').length,
            promoted: enrichedRows.filter((r) => r.audit.verdict === 'PROMOTED').length,
        };
    }, [enrichedRows]);

    const filteredRows = React.useMemo(() => {
        const subset = enrichedRows.filter((item) => {
            if (categoryFilter !== 'all' && item.entityType !== categoryFilter) return false;
            if (gateFilter === 'CLEARED') {
                return isArenaEligible(item.audit);
            }
            if (gateFilter !== 'ALL') {
                return item.audit.verdict === gateFilter;
            }
            return true;
        });

        if (!sort) return subset;

        const canonicalRank = new Map(subset.map((item, index) => [item, index]));
        return [...subset].sort((a, b) => {
            const aVal = auditSortValue(a, sort.key);
            const bVal = auditSortValue(b, sort.key);
            const diff =
                typeof aVal === 'string' && typeof bVal === 'string'
                    ? aVal.localeCompare(bVal)
                    : Number(aVal) - Number(bVal);
            const directed = sort.direction === 'asc' ? diff : -diff;
            return directed || (canonicalRank.get(a) ?? 0) - (canonicalRank.get(b) ?? 0);
        });
    }, [enrichedRows, categoryFilter, gateFilter, sort]);

    const cohortItems = React.useMemo<CohortDotItem[]>(
        () =>
            filteredRows.map((item) => ({
                portfolioId: item.audit.portfolio_id,
                name: item.name,
                categoryLabel: item.categoryLabel,
                excessReturnPct: item.audit.excess_return_pct,
                liveDays: item.audit.live_days,
                verdict: item.audit.verdict,
                isEligible: isArenaEligible(item.audit),
            })),
        [filteredRows],
    );

    const activeSelectedId = React.useMemo(() => {
        if (
            selectedPortfolioId &&
            cohortItems.some((item) => item.portfolioId === selectedPortfolioId)
        ) {
            return selectedPortfolioId;
        }
        return summarizeCohortDistribution(cohortItems).leaderId;
    }, [cohortItems, selectedPortfolioId]);

    const gateOptions: Array<{ value: AuditGateFilter; label: string }> = [
        { value: 'ALL', label: `All verdicts (${counts.all})` },
        ...(counts.promoted > 0
            ? [{ value: 'PROMOTED' as const, label: `Promoted (${counts.promoted})` }]
            : []),
        { value: 'CLEARED', label: `Arena bar (${counts.cleared})` },
        { value: 'NO EDGE', label: `No Edge (${counts.noEdge})` },
        { value: 'COLLECTING DATA', label: `Collecting (${counts.collecting})` },
    ];

    return (
        <section
            id="trust-audits"
            aria-labelledby="trust-audits-heading"
            className="flex flex-col gap-4 min-w-0"
        >
            <div className="flex flex-wrap items-baseline justify-between gap-4 min-w-0">
                <div className="flex flex-col gap-1 min-w-0">
                    <h2 id="trust-audits-heading" className="type-headline-md text-ink">
                        Portfolio Trust Audits
                    </h2>
                    <p className="text-xs font-normal text-muted">
                        Scored on overlapping live sessions vs SPY. Chance it's luck (p_seq) is the
                        probability the excess is noise, valid even when checked daily; adjusted
                        chance (q_bh) corrects for testing every book at once. Lower is better;
                        p_seq and q_bh under 0.05 clear the promotion statistical bar. Independent
                        ledger is the share of fills confirmed by third-party venue records.
                    </p>
                </div>

                <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <div className="min-w-0 shrink-0">
                        <Select
                            aria-label="Filter by verdict gate"
                            value={gateFilter}
                            options={gateOptions}
                            onChange={(e) => setGateFilter(e.target.value as AuditGateFilter)}
                        />
                    </div>

                    <div className="paper-slot grid grid-cols-3 gap-1 p-1">
                        {(
                            [
                                { id: 'all', label: 'All' },
                                { id: 'llm', label: 'LLMs' },
                                { id: 'system', label: 'System' },
                            ] as const
                        ).map((tab) => (
                            <Button
                                key={tab.id}
                                type="button"
                                size="sm"
                                variant={categoryFilter === tab.id ? 'solid' : 'outline'}
                                colorScheme={categoryFilter === tab.id ? 'accent' : 'neutral'}
                                aria-pressed={categoryFilter === tab.id}
                                className="w-full whitespace-nowrap"
                                onClick={() => setCategoryFilter(tab.id)}
                            >
                                {tab.label}
                            </Button>
                        ))}
                    </div>
                </div>
            </div>

            <CohortDistributionPlot
                items={cohortItems}
                selectedPortfolioId={activeSelectedId}
                onSelectPortfolio={setSelectedPortfolioId}
            />

            <div className="paper-card rounded overflow-x-auto min-w-0">
                <Table>
                    <TableHeader>
                        <TableRow isHoverable={false}>
                            {AUDIT_SORT_COLUMNS.map((column) => {
                                const activeDirection =
                                    sort?.key === column.key ? sort.direction : null;
                                return (
                                    <TableHead
                                        key={column.key}
                                        align={column.align}
                                        aria-sort={
                                            activeDirection === null
                                                ? 'none'
                                                : activeDirection === 'asc'
                                                  ? 'ascending'
                                                  : 'descending'
                                        }
                                    >
                                        <Button
                                            type="button"
                                            variant="outline"
                                            size="sm"
                                            colorScheme="neutral"
                                            onClick={() => handleSort(column)}
                                            className="select-none w-full h-22"
                                        >
                                            <span className="leading-tight">{column.label}</span>
                                            <span aria-hidden="true">
                                                {sortGlyph(activeDirection)}
                                            </span>
                                        </Button>
                                    </TableHead>
                                );
                            })}
                        </TableRow>
                    </TableHeader>
                    <TableBody>
                        {filteredRows.length === 0 ? (
                            <TableRow isHoverable={false}>
                                <TableCell colSpan={7} align="center" tone="muted">
                                    No audited portfolios match this filter.
                                </TableCell>
                            </TableRow>
                        ) : (
                            filteredRows.map((item) => (
                                <AuditTableRow
                                    key={item.audit.portfolio_id}
                                    item={item}
                                    isSelected={item.audit.portfolio_id === activeSelectedId}
                                    onOpen={(portfolioId) => {
                                        void navigate({
                                            to: '/portfolios/$portfolioId',
                                            params: { portfolioId },
                                        });
                                    }}
                                />
                            ))
                        )}
                    </TableBody>
                </Table>
            </div>
        </section>
    );
}
