import type { DailyLedgerSeal } from '@llm-market-bench/database';
import {
    Button,
    ErrorCard,
    LoadingBoundary,
    PageLayout,
    SectionHeading,
    Skeleton,
    SubHeading,
} from '@llm-market-bench/ui-design-system';
import { useInfiniteQuery, useQuery } from '@tanstack/react-query';
import * as React from 'react';
import type { PaginatedAudits } from '../api/fetch-audits';
import type { LedgerReceipt } from '../api/fetch-ledger-receipts';
import { AuditCard } from '../components/AuditCard';
import { LedgerReceiptsSection } from '../components/LedgerReceiptsSection';
import { OnchainLedgerSection } from '../components/OnchainLedgerSection';
import { auditsQueries } from '../queries/options';

interface AuditsPageProps {
    fetchFn: (cursor: string | undefined) => Promise<PaginatedAudits>;
    fetchReceiptsFn?: () => Promise<LedgerReceipt[]>;
    fetchSealsFn?: () => Promise<DailyLedgerSeal[]>;
}

export function AuditsPage({ fetchFn, fetchReceiptsFn, fetchSealsFn }: AuditsPageProps) {
    const { data, fetchNextPage, hasNextPage, isFetching, isFetchingNextPage, status, error } =
        useInfiniteQuery({
            ...auditsQueries.list({ fetchFn }),
        });

    const receiptsQuery = useQuery({
        ...auditsQueries.ledgerReceipts({ fetchFn: fetchReceiptsFn }),
        enabled: Boolean(fetchReceiptsFn),
        retry: false,
    });
    const receipts = receiptsQuery.data ?? [];

    const sealsQuery = useQuery({
        ...auditsQueries.dailySeals({ fetchFn: fetchSealsFn }),
        enabled: Boolean(fetchSealsFn),
        retry: false,
    });
    const seals = sealsQuery.data ?? [];

    const allAudits = React.useMemo(() => data?.pages.flatMap((page) => page.data) || [], [data]);

    const severityOrder = { CRITICAL: 0, HIGH: 1, MEDIUM: 2, LOW: 3 };
    const sortedAudits = [...allAudits].sort(
        (a, b) =>
            severityOrder[a.severity as keyof typeof severityOrder] -
            severityOrder[b.severity as keyof typeof severityOrder],
    );

    const dbAudits = sortedAudits.filter(
        (a) =>
            a.audit_type === 'DB_ANOMALY' ||
            a.audit_type === 'DATA_QUALITY' ||
            a.audit_type === 'CODE_ERROR',
    );
    const logAudits = sortedAudits.filter((a) => a.audit_type === 'SYSTEM_LOG');

    if (status === 'pending') {
        return (
            <LoadingBoundary
                isLoading={true}
                loadingText="Loading audits"
                fallback={
                    <div className="flex flex-col w-full min-w-0">
                        <Skeleton variant="row" />
                        <Skeleton variant="row" />
                        <Skeleton variant="row" />
                        <Skeleton variant="row" />
                    </div>
                }
            >
                <div />
            </LoadingBoundary>
        );
    }

    if (status === 'error') {
        return <ErrorCard title="Failed to load audits" message={(error as Error).message} />;
    }

    return (
        <div className="min-h-screen bg-voxel-canvas text-voxel-ink">
            <PageLayout className="flex flex-col gap-6">
                <header className="flex flex-col gap-2">
                    <SectionHeading>System Audits</SectionHeading>
                    <p className="text-voxel-muted text-xs font-normal leading-relaxed">
                        Database integrity checks, code error monitoring, and continuous improvement
                        suggestions. Updated weekly.
                    </p>
                </header>

                <div className="flex flex-col gap-6">
                    <section className="flex flex-col gap-4">
                        <SubHeading
                            rightElement={
                                <span className="text-xs font-normal text-voxel-muted">
                                    ({dbAudits.length} findings)
                                </span>
                            }
                        >
                            Database Audits
                        </SubHeading>
                        {dbAudits.length === 0 ? (
                            <p className="text-xs font-normal text-voxel-muted">
                                No database anomalies found.
                            </p>
                        ) : (
                            <div className="flex flex-col gap-4">
                                {dbAudits.map((audit) => (
                                    <AuditCard key={audit.id} audit={audit} />
                                ))}
                            </div>
                        )}
                    </section>

                    <section className="flex flex-col gap-4">
                        <SubHeading
                            rightElement={
                                <span className="text-xs font-normal text-voxel-muted">
                                    ({logAudits.length} findings)
                                </span>
                            }
                        >
                            System Log Analysis
                        </SubHeading>
                        {logAudits.length === 0 ? (
                            <p className="text-xs font-normal text-voxel-muted">
                                No system log issues found.
                            </p>
                        ) : (
                            <div className="flex flex-col gap-4">
                                {logAudits.map((audit) => (
                                    <AuditCard key={audit.id} audit={audit} />
                                ))}
                            </div>
                        )}
                    </section>

                    {hasNextPage && (
                        <div>
                            <Button
                                variant="solid"
                                size="md"
                                colorScheme="neutral"
                                onClick={() => fetchNextPage()}
                                isLoading={isFetchingNextPage}
                                className="w-full"
                            >
                                Load More
                            </Button>
                        </div>
                    )}

                    {!hasNextPage && allAudits.length > 0 && (
                        <div className="text-center py-4 text-voxel-muted text-xs font-normal uppercase tracking-widest">
                            • End of audit findings •
                        </div>
                    )}

                    {isFetching && !isFetchingNextPage && <Skeleton variant="card" lines={3} />}

                    <section className="flex flex-col gap-6 min-w-0">
                        <SubHeading
                            rightElement={
                                <span className="text-xs font-normal text-voxel-muted">
                                    ({receipts.length} receipts)
                                </span>
                            }
                        >
                            Ledger &amp; IC Receipts
                        </SubHeading>
                        <OnchainLedgerSection seals={seals} />
                        <LedgerReceiptsSection receipts={receipts} />
                    </section>
                </div>
            </PageLayout>
        </div>
    );
}
