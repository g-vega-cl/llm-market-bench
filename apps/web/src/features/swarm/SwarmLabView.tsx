import {
    Badge,
    Card,
    EmptyState,
    ErrorCard,
    MetricTile,
    PageLayout,
    SectionHeading,
    SegmentedControl,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import { useMemo } from 'react';
import type {
    SwarmBookSummary,
    SwarmDashboardPayload,
    SwarmLifecycleState,
    SwarmRoleFilter,
    SwarmTrustVerdict,
} from './types';

export interface SwarmLabViewProps {
    data: SwarmDashboardPayload;
    roleFilter: SwarmRoleFilter;
    selectedOwner: string | null;
    onRoleFilterChange: (next: SwarmRoleFilter) => void;
    onSelectOwner: (ownerId: string | null) => void;
}

const ROLE_OPTIONS: ReadonlyArray<{ value: SwarmRoleFilter; label: string }> = [
    { value: 'all', label: 'All Books' },
    { value: 'exploratory', label: 'Exploratory Archetypes' },
    { value: 'mirror', label: 'Mirror Controls' },
];

function formatPct(value: number | null | undefined): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '—';
    const sign = value > 0 ? '+' : '';
    return `${sign}${value.toFixed(2)}%`;
}

function formatMoney(value: number): string {
    return `$${value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function formatPValue(value: number | null | undefined): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '—';
    return value.toFixed(4);
}

function toneForNumber(value: number | null | undefined): 'positive' | 'negative' | 'muted' {
    if (value === null || value === undefined || Number.isNaN(value) || value === 0) return 'muted';
    return value > 0 ? 'positive' : 'negative';
}

function renderLifecycleCell(state: SwarmLifecycleState) {
    if (state === 'graduate_candidate') {
        return (
            <Badge colorScheme="success" variant="soft" size="xs">
                Graduate Candidate
            </Badge>
        );
    }
    if (state === 'frozen_survivor') {
        return (
            <Badge colorScheme="info" variant="soft" size="xs">
                Frozen Survivor
            </Badge>
        );
    }
    if (state === 'culled') {
        return (
            <Badge colorScheme="warning" variant="soft" size="xs">
                Culled
            </Badge>
        );
    }
    return <span className="text-muted">Active</span>;
}

function renderVerdictCell(verdict: SwarmTrustVerdict | null | undefined) {
    if (verdict === 'GRADUATE CANDIDATE') {
        return (
            <Badge colorScheme="success" variant="soft" size="xs">
                Graduate Candidate
            </Badge>
        );
    }
    if (verdict === 'DECAYING') {
        return (
            <Badge colorScheme="danger" variant="soft" size="xs">
                Decaying
            </Badge>
        );
    }
    if (verdict === 'NO EDGE') {
        return <span className="text-muted">No Edge</span>;
    }
    return <span className="text-muted">Collecting Data</span>;
}

function SwarmInspectorSlot({ book }: { book: SwarmBookSummary }) {
    const { slot, trust, recentTurns } = book;
    return (
        <div
            data-testid="swarm-inspector-slot"
            className="bg-stone border border-rule rounded p-4 flex flex-col gap-4"
        >
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-rule pb-3">
                <div className="flex flex-col gap-0.5 min-w-0">
                    <h3 className="type-title text-ink">{slot.display_name}</h3>
                    <span className="type-mono-sm text-muted">
                        {slot.owner_id} · Epoch {slot.epoch_number} · Batch {slot.stagger_batch}
                    </span>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                    {renderLifecycleCell(slot.lifecycle_state)}
                    {slot.active_variant_tag ? (
                        <span className="type-mono-sm text-muted">
                            Prompt {slot.active_variant_tag}
                        </span>
                    ) : null}
                </div>
            </div>

            <div className="flex flex-col gap-1">
                <span className="type-label-sm text-muted">Frozen Mandate Charter</span>
                <p className="type-body-sm text-ink">{slot.charter}</p>
            </div>

            {trust ? (
                <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,9rem),1fr))] gap-3">
                    <MetricTile
                        label="CAPM Alpha (Ann.)"
                        value={formatPct(trust.capm_alpha_annualized)}
                        className="bg-surface"
                    />
                    <MetricTile
                        label="Sequential p"
                        value={formatPValue(trust.p_seq)}
                        className="bg-surface"
                    />
                    <MetricTile
                        label="Swarm Holm/BH q"
                        value={formatPValue(trust.q_bh)}
                        className="bg-surface"
                    />
                    <MetricTile
                        label="Max Drawdown"
                        value={`${trust.max_drawdown_pct.toFixed(2)}%`}
                        className="bg-surface"
                    />
                    <MetricTile
                        label="Live Days / Trades"
                        value={`${trust.live_days}d / ${trust.total_trades}`}
                        className="bg-surface"
                    />
                </div>
            ) : (
                <p className="type-body-sm text-muted">
                    No post-close shadow trust audit recorded yet. Audits accumulate in an isolated
                    swarm Holm/BH cohort separate from the 32 homepage books.
                </p>
            )}

            {trust?.verdict_reason ? (
                <p className="type-body-sm text-muted">Verdict note: {trust.verdict_reason}</p>
            ) : null}

            <div className="flex flex-col gap-2">
                <span className="type-label-sm text-muted">Recent Isolated Turns</span>
                {recentTurns.length === 0 ? (
                    <p className="type-body-sm text-muted">
                        No swarm turns executed yet for this slot.
                    </p>
                ) : (
                    <div className="flex flex-col divide-y divide-rule border border-rule rounded bg-surface">
                        {recentTurns.map((turn) => (
                            <div
                                key={turn.id}
                                className="px-3 py-2 flex flex-wrap items-baseline justify-between gap-2"
                            >
                                <div className="flex flex-col gap-0.5 min-w-0">
                                    <span className="type-body-sm text-ink">
                                        {turn.summary ??
                                            `${turn.decisions_count} decisions, ${turn.trades_executed} trades`}
                                    </span>
                                    {turn.error_message ? (
                                        <span className="type-body-sm text-terracotta">
                                            {turn.error_message}
                                        </span>
                                    ) : null}
                                </div>
                                <span className="type-mono-sm text-muted shrink-0">
                                    {turn.session_date} · {turn.status} · {turn.tool_calls_count}{' '}
                                    tools
                                    {turn.tool_failures_count > 0
                                        ? ` (${turn.tool_failures_count} err)`
                                        : ''}
                                </span>
                            </div>
                        ))}
                    </div>
                )}
            </div>
        </div>
    );
}

function SwarmRosterRow({
    book,
    isSelected,
    onSelectOwner,
}: {
    book: SwarmBookSummary;
    isSelected: boolean;
    onSelectOwner: (ownerId: string) => void;
}) {
    return (
        <TableRow
            tabIndex={0}
            data-selected={isSelected ? 'true' : undefined}
            aria-selected={isSelected}
            onClick={() => onSelectOwner(book.slot.owner_id)}
            onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onSelectOwner(book.slot.owner_id);
                }
            }}
            className={isSelected ? 'cursor-pointer bg-parchment' : 'cursor-pointer'}
        >
            <TableCell>
                <div className="flex flex-col gap-0.5 min-w-0">
                    <span className="font-medium text-ink">{book.slot.display_name}</span>
                    <span className="type-mono-sm text-muted">{book.slot.owner_id}</span>
                </div>
            </TableCell>
            <TableCell tone="muted">
                {book.slot.role === 'mirror' ? 'Mirror' : 'Exploratory'}
            </TableCell>
            <TableCell numeric>{formatMoney(book.totalEquity)}</TableCell>
            <TableCell numeric tone={toneForNumber(book.returnPct)}>
                {formatPct(book.returnPct)}
            </TableCell>
            <TableCell numeric tone={toneForNumber(book.trust?.excess_return_pct)}>
                {formatPct(book.trust?.excess_return_pct)}
            </TableCell>
            <TableCell numeric tone="muted">
                {book.trust ? `${book.trust.live_days}d` : '0d'}
            </TableCell>
            <TableCell numeric tone="muted">
                {book.slot.role === 'mirror' ? 'Sync' : `B${book.slot.stagger_batch}`}
            </TableCell>
            <TableCell>{renderLifecycleCell(book.slot.lifecycle_state)}</TableCell>
            <TableCell>{renderVerdictCell(book.trust?.verdict)}</TableCell>
        </TableRow>
    );
}

export function SwarmLabView({
    data,
    roleFilter,
    selectedOwner,
    onRoleFilterChange,
    onSelectOwner,
}: SwarmLabViewProps) {
    const mirrorCount = useMemo(
        () => data.books.filter((b) => b.slot.role === 'mirror').length,
        [data.books],
    );
    const exploratoryCount = useMemo(
        () => data.books.filter((b) => b.slot.role === 'exploratory').length,
        [data.books],
    );
    const graduateCount = useMemo(
        () =>
            data.books.filter(
                (b) =>
                    b.trust?.verdict === 'GRADUATE CANDIDATE' ||
                    b.slot.lifecycle_state === 'graduate_candidate',
            ).length,
        [data.books],
    );

    const visibleBooks = useMemo(() => {
        if (roleFilter === 'all') return data.books;
        return data.books.filter((b) => b.slot.role === roleFilter);
    }, [data.books, roleFilter]);

    const selectedBook = useMemo(() => {
        if (visibleBooks.length === 0) return null;
        if (selectedOwner) {
            const match = visibleBooks.find((b) => b.slot.owner_id === selectedOwner);
            if (match) return match;
        }
        return visibleBooks[0] ?? null;
    }, [visibleBooks, selectedOwner]);

    return (
        <div className="min-h-svh bg-ground text-ink">
            <PageLayout maxWidth="xl" className="flex flex-col gap-6">
                <header className="border-b-2 border-ink pb-4 flex flex-wrap items-end justify-between gap-4">
                    <div className="flex flex-col gap-1 min-w-0">
                        <h1 className="type-display text-ink">Auto-Go Research Swarm</h1>
                        <p className="type-body-sm text-muted">
                            Isolated shadow portfolios running on auto-go to discover SPY-beating
                            prompts. Excluded from the 32-portfolio homepage cohort, Alpaca
                            mirroring, and trade broadcasts.
                        </p>
                    </div>
                    <Link
                        to="/lab"
                        className="type-label-sm text-muted hover:text-ink transition-colors whitespace-nowrap"
                    >
                        Back to Lab
                    </Link>
                </header>

                <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,11rem),1fr))] gap-4">
                    <MetricTile label="Swarm Books" value={data.books.length} />
                    <MetricTile label="Exploratory Archetypes" value={exploratoryCount} />
                    <MetricTile label="Mirror Controls" value={mirrorCount} />
                    <MetricTile label="Graduate Candidates" value={graduateCount} />
                    <MetricTile
                        label="Active Stagger Batch"
                        value={`Batch ${data.activeStaggerBatch} / 4`}
                    />
                </div>

                <Card padding="md" className="flex flex-col gap-4">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                        <div className="flex flex-col gap-0.5">
                            <SectionHeading>Shadow Research Roster</SectionHeading>
                            <p className="type-body-sm text-muted">
                                Select any row to inspect its frozen charter, isolated Holm/BH
                                statistics, and recent auto-go turns.
                            </p>
                        </div>
                        <SegmentedControl
                            options={ROLE_OPTIONS}
                            value={roleFilter}
                            onValueChange={onRoleFilterChange}
                            ariaLabel="Filter swarm books by role"
                        />
                    </div>

                    {data.errorMessage ? (
                        <ErrorCard
                            title="Swarm telemetry temporarily unavailable"
                            message={data.errorMessage}
                        />
                    ) : !data.isSchemaReady ? (
                        <EmptyState
                            title="Swarm cohort not provisioned yet"
                            subtitle="Apply the Phase 1 swarm database migration and run main.py swarm-daily to populate the 18 shadow books."
                        />
                    ) : visibleBooks.length === 0 ? (
                        <EmptyState
                            title="No swarm books in this view"
                            subtitle="Run main.py swarm-daily to initialize the 6 mirror controls and 12 exploratory archetype books."
                        />
                    ) : (
                        <>
                            <Table>
                                <TableHeader>
                                    <TableRow isHoverable={false}>
                                        <TableHead>Book</TableHead>
                                        <TableHead>Role</TableHead>
                                        <TableHead numeric>Equity</TableHead>
                                        <TableHead numeric>Return</TableHead>
                                        <TableHead numeric>vs SPY</TableHead>
                                        <TableHead numeric>Live Days</TableHead>
                                        <TableHead numeric>Batch</TableHead>
                                        <TableHead>Lifecycle</TableHead>
                                        <TableHead>Shadow Trust</TableHead>
                                    </TableRow>
                                </TableHeader>
                                <TableBody>
                                    {visibleBooks.map((book) => (
                                        <SwarmRosterRow
                                            key={book.slot.owner_id}
                                            book={book}
                                            isSelected={
                                                selectedBook?.slot.owner_id === book.slot.owner_id
                                            }
                                            onSelectOwner={onSelectOwner}
                                        />
                                    ))}
                                </TableBody>
                            </Table>

                            {selectedBook ? <SwarmInspectorSlot book={selectedBook} /> : null}
                        </>
                    )}
                </Card>
            </PageLayout>
        </div>
    );
}
