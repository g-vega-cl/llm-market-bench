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
import { rankTrustAudits } from '../lib/arena-timeline';
import { getModelDisplayInfo } from '../lib/model-helper';

type AuditGateFilter = 'ALL' | 'CLEARED' | 'NO EDGE' | 'COLLECTING DATA' | 'PROMOTED';
type CategoryFilter = 'all' | LeaderboardEntityType;
type AuditSort = 'trust' | 'excess';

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

function verdictBadgeColor(
    verdict: StrategyTrustVerdict,
): 'success' | 'danger' | 'info' | 'neutral' {
    if (verdict === 'PROMOTED') return 'success';
    if (verdict === 'DECAYING') return 'danger';
    if (verdict === 'COLLECTING DATA') return 'info';
    return 'neutral';
}

function formatSignedPct(value: number): string {
    if (!Number.isFinite(value)) return '—';
    return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
}

function AuditTableRow({
    item,
    onOpen,
}: {
    item: EnrichedAuditRow;
    onOpen: (portfolioId: string) => void;
}) {
    const { audit, name, categoryLabel } = item;
    const needed = audit.days_needed && audit.days_needed > 0 ? audit.days_needed : null;
    const powerPct = needed ? Math.min(100, Math.round((audit.live_days / needed) * 100)) : 0;
    const isPos = audit.excess_return_pct >= 0;

    return (
        <TableRow className="cursor-pointer" onClick={() => onOpen(audit.portfolio_id)}>
            <TableCell>
                <div className="flex flex-col gap-1 min-w-0">
                    <Link
                        to="/portfolios/$portfolioId"
                        params={{ portfolioId: audit.portfolio_id }}
                        onClick={(e) => e.stopPropagation()}
                        className="text-sm font-bold text-voxel-ink hover:text-accent hover:underline truncate"
                    >
                        {name}
                    </Link>
                    <span className="text-xs font-normal font-mono text-voxel-muted whitespace-nowrap">
                        {categoryLabel} · {audit.total_trades} trades
                    </span>
                </div>
            </TableCell>
            <TableCell align="right">
                <div className="flex flex-col items-end gap-1 font-mono text-xs font-normal tabular-nums">
                    <span className="text-voxel-ink whitespace-nowrap">
                        {needed ? `${audit.live_days} / ${needed}d` : `${audit.live_days}d`}
                    </span>
                    <div className="w-20 h-1 bg-voxel-trough overflow-hidden">
                        <div
                            className={`h-full bg-accent ${audit.live_days > 0 ? 'min-w-1' : ''}`}
                            style={{ width: `${powerPct}%` }}
                        />
                    </div>
                </div>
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
                <span className="font-mono text-xs font-normal tabular-nums text-voxel-ink">
                    {audit.p_seq.toFixed(3)}
                </span>
            </TableCell>
            <TableCell align="right">
                <span className="font-mono text-xs font-normal tabular-nums text-voxel-muted">
                    {audit.q_bh.toFixed(3)}
                </span>
            </TableCell>
            <TableCell align="right">
                <div className="flex flex-col items-end gap-0.5 font-mono text-xs font-normal tabular-nums">
                    <span className="text-voxel-ink whitespace-nowrap">
                        {audit.alpaca_match_pct.toFixed(0)}% since Dec 14
                    </span>
                    <span className="text-voxel-muted whitespace-nowrap">
                        all-time {audit.alpaca_all_time_match_pct.toFixed(0)}%
                    </span>
                </div>
            </TableCell>
            <TableCell align="right">
                <Badge variant="solid" colorScheme={verdictBadgeColor(audit.verdict)} size="xs">
                    {audit.verdict}
                </Badge>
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
    const [sortBy, setSortBy] = React.useState<AuditSort>('trust');

    const enrichedRows = React.useMemo<EnrichedAuditRow[]>(
        () => buildEnrichedAuditRows(trustAudits, portfoliosMeta, leaderboardRows),
        [trustAudits, portfoliosMeta, leaderboardRows],
    );

    const counts = React.useMemo(() => {
        return {
            all: enrichedRows.length,
            cleared: enrichedRows.filter(
                (r) => r.audit.live_days >= 60 && r.audit.total_trades >= 10,
            ).length,
            noEdge: enrichedRows.filter((r) => r.audit.verdict === 'NO EDGE').length,
            collecting: enrichedRows.filter((r) => r.audit.verdict === 'COLLECTING DATA').length,
            promoted: enrichedRows.filter((r) => r.audit.verdict === 'PROMOTED').length,
        };
    }, [enrichedRows]);

    const filteredRows = React.useMemo(() => {
        const subset = enrichedRows.filter((item) => {
            if (categoryFilter !== 'all' && item.entityType !== categoryFilter) return false;
            if (gateFilter === 'CLEARED') {
                return item.audit.live_days >= 60 && item.audit.total_trades >= 10;
            }
            if (gateFilter !== 'ALL') {
                return item.audit.verdict === gateFilter;
            }
            return true;
        });

        if (sortBy === 'excess') {
            return [...subset].sort(
                (a, b) => b.audit.excess_return_pct - a.audit.excess_return_pct,
            );
        }
        return subset;
    }, [enrichedRows, categoryFilter, gateFilter, sortBy]);

    const gateButtons: Array<{ id: AuditGateFilter; label: string }> = [
        { id: 'ALL', label: `All (${counts.all})` },
        ...(counts.promoted > 0
            ? [{ id: 'PROMOTED' as const, label: `Promoted (${counts.promoted})` }]
            : []),
        { id: 'CLEARED', label: `>=60d & >=10 Trades (${counts.cleared})` },
        { id: 'NO EDGE', label: `No Edge (${counts.noEdge})` },
        { id: 'COLLECTING DATA', label: `Collecting (${counts.collecting})` },
    ];

    return (
        <section
            id="trust-audits"
            aria-labelledby="trust-audits-heading"
            className="flex flex-col gap-4 min-w-0"
        >
            <div className="flex flex-wrap items-baseline justify-between gap-4 min-w-0">
                <div className="flex flex-col gap-1 min-w-0">
                    <h2 id="trust-audits-heading" className="text-sm font-bold text-voxel-ink">
                        Portfolio Trust Audits
                    </h2>
                    <p className="text-xs font-normal text-voxel-muted">
                        Every portfolio is scored on overlapping live sessions vs SPY using
                        Newey-West HAC, mixture SPRT (p_seq), and Benjamini-Hochberg FDR (q_bh).
                    </p>
                </div>

                <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <div className="voxel-trough flex flex-wrap items-center gap-1 p-1">
                        {gateButtons.map((btn) => (
                            <Button
                                key={btn.id}
                                type="button"
                                size="sm"
                                variant={gateFilter === btn.id ? 'solid' : 'outline'}
                                colorScheme={gateFilter === btn.id ? 'accent' : 'neutral'}
                                aria-pressed={gateFilter === btn.id}
                                onClick={() => setGateFilter(btn.id)}
                            >
                                {btn.label}
                            </Button>
                        ))}
                    </div>

                    <div className="voxel-trough flex flex-wrap items-center gap-1 p-1">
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
                                onClick={() => setCategoryFilter(tab.id)}
                            >
                                {tab.label}
                            </Button>
                        ))}
                    </div>

                    <div className="voxel-trough flex flex-wrap items-center gap-1 p-1">
                        <Button
                            type="button"
                            size="sm"
                            variant={sortBy === 'trust' ? 'solid' : 'outline'}
                            colorScheme={sortBy === 'trust' ? 'accent' : 'neutral'}
                            aria-pressed={sortBy === 'trust'}
                            onClick={() => setSortBy('trust')}
                        >
                            Trustworthy
                        </Button>
                        <Button
                            type="button"
                            size="sm"
                            variant={sortBy === 'excess' ? 'solid' : 'outline'}
                            colorScheme={sortBy === 'excess' ? 'accent' : 'neutral'}
                            aria-pressed={sortBy === 'excess'}
                            onClick={() => setSortBy('excess')}
                        >
                            Excess Return
                        </Button>
                    </div>
                </div>
            </div>

            <div className="voxel-card rounded-none overflow-x-auto min-w-0">
                <Table>
                    <TableHeader>
                        <TableRow isHoverable={false}>
                            <TableHead>Portfolio / Model</TableHead>
                            <TableHead align="right">Live / Needed</TableHead>
                            <TableHead align="right">Excess vs SPY</TableHead>
                            <TableHead align="right">p_seq (SPRT)</TableHead>
                            <TableHead align="right">q_bh (FDR)</TableHead>
                            <TableHead align="right">Alpaca Match (since Dec 14)</TableHead>
                            <TableHead align="right">Verdict Gate</TableHead>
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
