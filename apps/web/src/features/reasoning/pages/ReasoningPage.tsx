import {
    Badge,
    Button,
    EmptyState,
    ErrorCard,
    LoadingBoundary,
    PageLayout,
    SectionHeading,
    Select,
    Skeleton,
} from '@llm-market-bench/ui-design-system';
import { usePostHog } from '@posthog/react';
import { useInfiniteQuery } from '@tanstack/react-query';
import * as React from 'react';
import { formatEasternDateTime, formatEasternShortTime } from '~/utils/date';
import type { PaginatedReasoningLogs } from '../api/fetch-reasoning-logs';
import { HumanFriendlyPrompt } from '../components/HumanFriendlyPrompt';
import { HumanFriendlyResponse } from '../components/HumanFriendlyResponse';
import { reasoningQueries } from '../queries/options';

interface ReasoningPageProps {
    initialData: PaginatedReasoningLogs;
    fetchFn: (cursor: string | undefined) => Promise<PaginatedReasoningLogs>;
}

export function ReasoningPage({ initialData, fetchFn }: ReasoningPageProps) {
    const posthog = usePostHog();
    const [activeTab, setActiveTab] = React.useState<string>('ALL');
    const [selectedModel, setSelectedModel] = React.useState<string>('ALL');
    const [selectedLogId, setSelectedLogId] = React.useState<string | null>(null);

    const { data, fetchNextPage, hasNextPage, isFetching, isFetchingNextPage, isPending, error } =
        useInfiniteQuery({
            ...reasoningQueries.list({ fetchFn }),
            initialData: {
                pages: [initialData],
                pageParams: [undefined],
            },
            // SSR ships a small slice; mark it stale so the full page loads on mount.
            initialDataUpdatedAt: 0,
        });

    const allLogs = React.useMemo(() => data?.pages.flatMap((page) => page.data) || [], [data]);

    const categories = ['ALL', ...new Set(allLogs?.map((l) => l.task_type) || [])];
    const availableModels = [
        { label: 'All Models', value: 'ALL' },
        ...Array.from(new Set(allLogs?.map((l) => l.model_name).filter(Boolean) || [])).map(
            (m) => ({ label: m, value: m }),
        ),
    ];

    const filteredLogs = allLogs?.filter((l) => {
        const matchesTab = activeTab === 'ALL' || l.task_type === activeTab;
        const matchesModel = selectedModel === 'ALL' || l.model_name === selectedModel;
        return matchesTab && matchesModel;
    });

    const selectedLog = allLogs?.find((l) => l.id === selectedLogId);

    if (isPending && allLogs.length === 0) {
        return (
            <LoadingBoundary
                isLoading={true}
                loadingText="Loading reasoning logs"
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

    if (error) {
        return (
            <div className="flex min-h-svh items-center justify-center p-6">
                <ErrorCard
                    title="Failed to load reasoning logs"
                    message={(error as Error).message}
                />
            </div>
        );
    }

    return (
        <div className="min-h-svh bg-voxel-canvas text-voxel-ink">
            <PageLayout className="flex flex-col gap-6">
                <header className="flex flex-col gap-2">
                    <SectionHeading>LLM Research Audit Trail</SectionHeading>
                    <p className="max-w-3xl text-xs font-normal leading-relaxed text-voxel-muted">
                        Exact prompts, tool calls, and parsed responses recorded for each model run.
                    </p>
                </header>

                {/* Filters Row (Tabs + Model Dropdown) */}
                <div className="flex flex-wrap items-center justify-between gap-4">
                    <div className="min-w-0 max-w-full overflow-x-auto">
                        <div className="flex w-fit min-w-max gap-2 rounded-none bg-voxel-trough p-1.5">
                            {categories.map((cat) => (
                                <Button
                                    key={cat}
                                    variant={activeTab === cat ? 'solid' : 'outline'}
                                    size="sm"
                                    colorScheme={activeTab === cat ? 'accent' : 'neutral'}
                                    onClick={() => {
                                        setActiveTab(cat);
                                        posthog.capture('reasoning_category_filtered', {
                                            category: cat,
                                        });
                                    }}
                                    className="whitespace-nowrap rounded-none text-sm font-bold uppercase tracking-wider"
                                >
                                    {cat}
                                </Button>
                            ))}
                        </div>
                    </div>

                    {/* Model Filter */}
                    <div className="w-full flex-1 basis-56 min-w-0 max-w-sm">
                        <Select
                            aria-label="Filter reasoning traces by model"
                            value={selectedModel}
                            options={availableModels}
                            onChange={(e) => {
                                const newModel = e.target.value;
                                setSelectedModel(newModel);
                                posthog.capture('reasoning_model_filtered', {
                                    model: newModel,
                                });
                            }}
                        />
                    </div>
                </div>

                {/* Master-detail split */}
                <div className="flex flex-wrap items-start gap-6 min-w-0 w-full">
                    {/* Logs list */}
                    <div className="w-full flex-1 basis-72 min-w-0 flex flex-col gap-2">
                        {filteredLogs?.map((log) => {
                            const isSelected = selectedLogId === log.id;
                            const selectLog = () => {
                                setSelectedLogId(log.id);
                                posthog.capture('reasoning_trace_selected', {
                                    trace_id: log.id,
                                    task_type: log.task_type,
                                    model_provider: log.model_provider,
                                    model_name: log.model_name,
                                });
                            };
                            return (
                                // biome-ignore lint/a11y/useSemanticElements: design-variant-budget bans raw button tags and Button's .voxel-btn bevels override selection borders.
                                <div
                                    key={log.id}
                                    role="button"
                                    tabIndex={0}
                                    aria-pressed={isSelected}
                                    onClick={selectLog}
                                    onKeyDown={(e) => {
                                        if (e.key === 'Enter' || e.key === ' ') {
                                            e.preventDefault();
                                            selectLog();
                                        }
                                    }}
                                    className={`flex w-full cursor-pointer flex-col gap-2 rounded-none p-4 text-left transition-colors focus:outline-none focus:ring-2 focus:ring-accent/40 ${
                                        isSelected
                                            ? 'border-l-2 border-accent bg-voxel-elevated'
                                            : 'border-l-2 border-transparent bg-voxel-surface hover:bg-voxel-elevated'
                                    }`}
                                >
                                    <div className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-1">
                                        <Badge variant="soft" size="sm" colorScheme="neutral">
                                            {log.task_type}
                                        </Badge>
                                        <span className="whitespace-nowrap font-mono text-xs font-normal tabular-nums text-voxel-muted">
                                            {log.created_at
                                                ? formatEasternShortTime(log.created_at)
                                                : '-'}
                                        </span>
                                    </div>
                                    <span className="text-sm font-bold leading-tight text-voxel-ink">
                                        {log.metadata?.ticker || 'Global Analysis'}
                                    </span>
                                    <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                                        <span
                                            aria-hidden="true"
                                            className="h-1.5 w-1.5 shrink-0 rounded-none bg-accent"
                                        />
                                        <span className="min-w-0 truncate text-xs font-normal uppercase tracking-wider text-voxel-muted">
                                            {log.model_provider}
                                        </span>
                                        <span className="min-w-0 truncate text-xs font-normal uppercase tracking-wider text-voxel-muted">
                                            {`• ${log.model_name}`}
                                        </span>
                                    </div>
                                </div>
                            );
                        })}

                        {(!filteredLogs || filteredLogs.length === 0) && !isFetching && (
                            <div className="rounded-none bg-voxel-trough p-6 text-center text-xs font-normal text-voxel-muted">
                                No logs found for this category.
                            </div>
                        )}

                        {hasNextPage && (
                            <Button
                                variant="solid"
                                size="md"
                                colorScheme="accent"
                                onClick={() => {
                                    fetchNextPage();
                                    posthog.capture('reasoning_load_more_clicked');
                                }}
                                isLoading={isFetchingNextPage}
                                className="w-full rounded-none text-sm font-bold"
                            >
                                Load More
                            </Button>
                        )}

                        {!hasNextPage && filteredLogs && filteredLogs.length > 0 && (
                            <p className="py-2 text-center text-xs font-normal uppercase tracking-wider text-voxel-muted">
                                End of reasoning traces
                            </p>
                        )}

                        {isFetching && !isFetchingNextPage && <Skeleton variant="card" lines={2} />}
                    </div>

                    {/* Trace viewer */}
                    <div className="voxel-card w-full flex-[3] basis-96 min-w-0 flex flex-col gap-6 rounded-none p-6">
                        {!selectedLog ? (
                            <EmptyState
                                title="No trace selected"
                                subtitle="Select a reasoning trace to inspect the thinking process."
                            />
                        ) : (
                            <>
                                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-voxel-bevel-hi pb-4">
                                    <div className="flex min-w-0 flex-col gap-2">
                                        <div className="flex flex-wrap items-center gap-2">
                                            <h2 className="text-sm font-bold tracking-tight text-voxel-ink">
                                                {selectedLog.metadata?.ticker ||
                                                    selectedLog.task_type}
                                            </h2>
                                            <Badge variant="soft" size="sm" colorScheme="accent">
                                                Audit Mode
                                            </Badge>
                                        </div>
                                        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1 bg-voxel-trough px-2 py-1 font-mono text-xs font-normal text-voxel-muted">
                                            <span className="break-all">
                                                UUID: {selectedLog.id}
                                            </span>
                                            <span className="whitespace-nowrap">
                                                {selectedLog.created_at
                                                    ? `• ${formatEasternDateTime(selectedLog.created_at)}`
                                                    : '• -'}
                                            </span>
                                        </div>
                                    </div>
                                    <Button
                                        variant="outline"
                                        size="sm"
                                        colorScheme="neutral"
                                        onClick={() => setSelectedLogId(null)}
                                    >
                                        Clear selection
                                    </Button>
                                </div>

                                <div className="flex min-w-0 flex-col gap-6">
                                    <HumanFriendlyPrompt prompt={selectedLog.prompt} />
                                    <HumanFriendlyResponse response={selectedLog.response} />
                                </div>
                            </>
                        )}
                    </div>
                </div>
            </PageLayout>
        </div>
    );
}
