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
import { formatLaneLabel, renderLifecycleCell, SwarmInspectorSlot } from './SwarmInspectorSlot';
import type {
    SwarmBookSummary,
    SwarmDashboardPayload,
    SwarmLaneFilter,
    SwarmRoleFilter,
    SwarmTrustVerdict,
} from './types';

export interface SwarmLabViewProps {
    data: SwarmDashboardPayload;
    roleFilter: SwarmRoleFilter;
    laneFilter?: SwarmLaneFilter;
    selectedOwner: string | null;
    onRoleFilterChange: (next: SwarmRoleFilter) => void;
    onLaneFilterChange?: (next: SwarmLaneFilter) => void;
    onSelectOwner: (ownerId: string | null) => void;
}

const LANE_OPTIONS: ReadonlyArray<{ value: SwarmLaneFilter; label: string }> = [
    { value: 'all', label: 'All Lanes' },
    { value: 'daily_portfolio', label: 'Daily Portfolios' },
    { value: 'live', label: 'Live 5m' },
    { value: 'predictors', label: 'Predictors' },
];

const ROLE_OPTIONS: ReadonlyArray<{ value: SwarmRoleFilter; label: string }> = [
    { value: 'all', label: 'All Roles' },
    { value: 'exploratory', label: 'Exploratory' },
    { value: 'mirror', label: 'Mirrors' },
];

const LIVE_LANES = new Set(['live_spy', 'live_btc']);
const PREDICTOR_LANES = new Set(['daily_spy', 'daily_tlt', 'daily_picks', 'weekly_sector']);

function matchesLaneFilter(lane: string, filter: SwarmLaneFilter): boolean {
    if (filter === 'all') return true;
    if (filter === 'daily_portfolio') return lane === 'daily_portfolio';
    if (filter === 'live') return LIVE_LANES.has(lane);
    return PREDICTOR_LANES.has(lane);
}

function formatPct(value: number | null | undefined): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '—';
    const sign = value > 0 ? '+' : '';
    return `${sign}${value.toFixed(2)}%`;
}

function formatMoney(value: number): string {
    return `$${value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function toneForNumber(value: number | null | undefined): 'positive' | 'negative' | 'muted' {
    if (value === null || value === undefined || Number.isNaN(value) || value === 0) return 'muted';
    return value > 0 ? 'positive' : 'negative';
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
            <TableCell tone="muted">{formatLaneLabel(book.slot.lane)}</TableCell>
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
    laneFilter = 'all',
    selectedOwner,
    onRoleFilterChange,
    onLaneFilterChange,
    onSelectOwner,
}: SwarmLabViewProps) {
    const liveCount = useMemo(
        () => data.books.filter((b) => LIVE_LANES.has(b.slot.lane)).length,
        [data.books],
    );
    const predictorCount = useMemo(
        () => data.books.filter((b) => PREDICTOR_LANES.has(b.slot.lane)).length,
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

    const visibleBooks = useMemo(
        () =>
            data.books.filter(
                (b) =>
                    (roleFilter === 'all' || b.slot.role === roleFilter) &&
                    matchesLaneFilter(b.slot.lane, laneFilter),
            ),
        [data.books, roleFilter, laneFilter],
    );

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
                            Isolated shadow portfolios, 5-minute live intraday traders, and
                            predictors running on auto-go. Excluded from the 32-portfolio homepage
                            cohort, Alpaca mirroring, and trade broadcasts.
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
                    <MetricTile label="Live 5m Books" value={liveCount} />
                    <MetricTile label="Predictor Books" value={predictorCount} />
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
                                Select any row to inspect its frozen charter, full active prompt,
                                autoresearch lineage, isolated Holm/BH stats, and recent turns.
                            </p>
                        </div>
                        <div className="flex flex-wrap items-center gap-2">
                            {onLaneFilterChange ? (
                                <SegmentedControl
                                    options={LANE_OPTIONS}
                                    value={laneFilter}
                                    onValueChange={onLaneFilterChange}
                                    ariaLabel="Filter swarm books by lane"
                                />
                            ) : null}
                            <SegmentedControl
                                options={ROLE_OPTIONS}
                                value={roleFilter}
                                onValueChange={onRoleFilterChange}
                                ariaLabel="Filter swarm books by role"
                            />
                        </div>
                    </div>

                    {data.errorMessage ? (
                        <ErrorCard
                            title="Swarm telemetry temporarily unavailable"
                            message={data.errorMessage}
                        />
                    ) : !data.isSchemaReady ? (
                        <EmptyState
                            title="Swarm cohort not provisioned yet"
                            subtitle="Apply the swarm database migrations and run main.py swarm-daily to populate the shadow books."
                        />
                    ) : visibleBooks.length === 0 ? (
                        <EmptyState
                            title="No swarm books in this view"
                            subtitle="Switch lane or role filters, or run swarm-daily, swarm-live, and swarm-predict to populate slots."
                        />
                    ) : (
                        <>
                            <Table>
                                <TableHeader>
                                    <TableRow isHoverable={false}>
                                        <TableHead>Book</TableHead>
                                        <TableHead>Lane</TableHead>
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
