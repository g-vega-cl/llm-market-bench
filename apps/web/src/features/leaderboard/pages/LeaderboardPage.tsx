import type { LeaderboardPagePayload, LLMLeaderboardRow } from '@llm-market-bench/database';
import {
    type AtmospherePhase,
    Button,
    Card,
    Label,
    PageLayout,
    SceneStage,
    Select,
    Skeleton,
} from '@llm-market-bench/ui-design-system';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { createServerFn } from '@tanstack/react-start';
import * as React from 'react';
import { CedarRidgeBackdrop } from '~/features/home/backdrop/CedarRidgeBackdrop';
import { SceneHudControls } from '~/features/home/backdrop/SceneHudControls';
import { useDioramaStage } from '~/features/home/backdrop/useDioramaStage';
import type { ComparisonPayload } from '~/features/portfolios/api/fetch-portfolios';
import { BENCHMARK_OPTIONS } from '~/features/portfolios/components/BenchmarkSelector';
import { PortfolioComparisonChart } from '~/features/portfolios/components/PortfolioComparisonChart';
import { precomputeAllTimeframes } from '~/features/portfolios/lib/comparison-timeframes';
import {
    type FetchLeaderboardPageParams,
    fetchLeaderboardPage,
    type LeaderboardCategory,
    type LeaderboardSortDir,
    type LeaderboardSortField,
} from '../api/fetch-leaderboard';
import {
    LEADERBOARD_PAGE_SIZE,
    LeaderboardTable,
    MAX_PLOTTED_SERIES,
} from '../components/LeaderboardTable';

const getLeaderboardPageFn = createServerFn({ method: 'GET' })
    .validator((d: FetchLeaderboardPageParams) => d)
    .handler(async ({ data }: { data: FetchLeaderboardPageParams }) => {
        return fetchLeaderboardPage(data);
    });

interface LeaderboardPageProps {
    initialData?: LeaderboardPagePayload;
    initialAtmosphere?: AtmospherePhase;
    initialComparisonData?: ComparisonPayload;
    comparisonFetchFn?: () => Promise<ComparisonPayload>;
}

const EMPTY_LEADERBOARD_PAGE: LeaderboardPagePayload = {
    rows: [],
    podium: [],
    totalCount: 0,
    counts: { all: 0, llm: 0, system: 0, user_bot: 0 },
};

const WINDOWS: { label: string; value: number | null }[] = [
    { label: '7D', value: 7 },
    { label: '30D', value: 30 },
    { label: '90D', value: 90 },
    { label: 'ALL', value: null },
];

const COHORTS: { id: LeaderboardCategory; label: string }[] = [
    { id: 'all', label: 'All' },
    { id: 'llm', label: 'LLMs' },
    { id: 'system', label: 'System' },
    { id: 'user_bot', label: 'User Bots' },
];

function timeframeKey(days: number | null): '7d' | '30d' | '90d' | 'all' {
    if (days === 7) return '7d';
    if (days === 90) return '90d';
    if (days === null) return 'all';
    return '30d';
}

// Window/category switches replay no previous rows; page/sort changes do.
function placeholderFor(keepPrevious: boolean) {
    return keepPrevious ? keepPreviousData : undefined;
}

export function LeaderboardPage({
    initialData,
    initialAtmosphere,
    initialComparisonData,
    comparisonFetchFn,
}: LeaderboardPageProps) {
    const [timeframe, setTimeframe] = React.useState<number | null>(30);
    const [category, setCategory] = React.useState<LeaderboardCategory>('all');
    const [sortField, setSortField] = React.useState<LeaderboardSortField>('return_pct');
    const [sortOrder, setSortOrder] = React.useState<LeaderboardSortDir>('desc');
    const [currentPage, setCurrentPage] = React.useState<number>(1);
    const [plottedIds, setPlottedIds] = React.useState<string[]>([]);
    const [benchmark, setBenchmark] = React.useState<string>('SPY');
    const keepPreviousRef = React.useRef(true);

    const { atmosphere, motion, cycleAtmosphere, toggleMotion } =
        useDioramaStage(initialAtmosphere);

    const isDefaultQuery =
        timeframe === 30 &&
        category === 'all' &&
        sortField === 'return_pct' &&
        sortOrder === 'desc' &&
        currentPage === 1;

    const { data, isLoading, isFetching } = useQuery<LeaderboardPagePayload>({
        queryKey: ['leaderboard', timeframe, category, sortField, sortOrder, currentPage],
        queryFn: async () => {
            const result = await getLeaderboardPageFn({
                data: {
                    timeWindowDays: timeframe,
                    category,
                    sortBy: sortField,
                    sortDir: sortOrder,
                    page: currentPage,
                    pageSize: LEADERBOARD_PAGE_SIZE,
                },
            });
            return result ?? EMPTY_LEADERBOARD_PAGE;
        },
        initialData: isDefaultQuery ? initialData : undefined,
        staleTime: 60_000,
        refetchOnWindowFocus: false,
        placeholderData: placeholderFor(keepPreviousRef.current),
    });

    const comparisonQuery = useQuery<ComparisonPayload>({
        queryKey: ['leaderboard-comparison'],
        queryFn: () => {
            if (!comparisonFetchFn) throw new Error('comparison fetch is not wired');
            return comparisonFetchFn();
        },
        initialData: initialComparisonData,
        staleTime: 4 * 60 * 60 * 1000,
        refetchOnWindowFocus: false,
    });

    const pageData = data ?? EMPTY_LEADERBOARD_PAGE;
    const rows = pageData.rows;
    const counts = pageData.counts;

    const slice = React.useMemo(
        () => precomputeAllTimeframes(comparisonQuery.data)[timeframeKey(timeframe)],
        [comparisonQuery.data, timeframe],
    );

    const handleSortChange = (field: LeaderboardSortField) => {
        keepPreviousRef.current = true;
        if (sortField === field) {
            setSortOrder((prev) => (prev === 'asc' ? 'desc' : 'asc'));
        } else {
            setSortField(field);
            setSortOrder('desc');
        }
        setCurrentPage(1);
    };

    const handleWindowChange = (next: number | null) => {
        keepPreviousRef.current = false;
        setTimeframe(next);
        setCurrentPage(1);
    };

    const handlePageChange = (next: number) => {
        keepPreviousRef.current = true;
        setCurrentPage(next);
    };

    const handleCategoryChange = (next: LeaderboardCategory) => {
        keepPreviousRef.current = false;
        setCategory(next);
        setCurrentPage(1);
    };

    const handleToggleSelect = (portfolioId: string) => {
        setPlottedIds((prev) => {
            if (prev.includes(portfolioId)) return prev.filter((id) => id !== portfolioId);
            if (prev.length >= MAX_PLOTTED_SERIES) return prev;
            return [...prev, portfolioId];
        });
    };

    const handlePlotTop = () => {
        // The top of the standings currently on screen; under any other sort
        // "Top 5" would be a claim about a ranking the reader cannot see.
        setPlottedIds(
            rows
                .filter((r: LLMLeaderboardRow) => r.is_active !== false && r.portfolio_id)
                .slice(0, MAX_PLOTTED_SERIES)
                .map((r) => r.portfolio_id as string),
        );
    };

    return (
        <div className="min-h-svh bg-voxel-canvas text-voxel-ink flex flex-col">
            <SceneStage
                variant="hero"
                backdropMode="page"
                atmosphere={atmosphere}
                motionRole="reactive"
                aria-label="Leaderboard header"
                backdrop={
                    <CedarRidgeBackdrop
                        atmosphere={atmosphere}
                        motion={motion}
                        className="h-full w-full"
                    />
                }
            >
                <Card variant="default" padding="md" className="scene-scrim flex flex-col gap-4">
                    <div className="flex flex-wrap items-start justify-between gap-4 min-w-0">
                        <div className="flex flex-col gap-1 min-w-0 flex-1 basis-72">
                            <h1 className="text-lg font-bold text-voxel-ink">Leaderboard</h1>
                            <p className="text-xs font-normal text-voxel-muted leading-relaxed">
                                Return, win rate and realized P&amp;L across LLMs, systematic
                                strategies and public bots — the table and the curve always share
                                one window.
                            </p>
                        </div>
                        <div className="flex flex-wrap items-center gap-2">
                            <SceneHudControls
                                atmosphere={atmosphere}
                                motion={motion}
                                onCycleAtmosphere={cycleAtmosphere}
                                onTogglePaused={toggleMotion}
                            />
                        </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-4 pt-3 border-t border-voxel-bevel-hi">
                        <div className="voxel-trough flex flex-wrap items-center gap-1 p-1">
                            {COHORTS.map((tab) => (
                                <Button
                                    key={tab.id}
                                    type="button"
                                    size="sm"
                                    variant={category === tab.id ? 'solid' : 'outline'}
                                    colorScheme={category === tab.id ? 'accent' : 'neutral'}
                                    onClick={() => handleCategoryChange(tab.id)}
                                >
                                    {tab.label} ({counts[tab.id]})
                                </Button>
                            ))}
                        </div>

                        <div className="voxel-trough flex flex-wrap items-center gap-1 p-1">
                            {WINDOWS.map((w) => (
                                <Button
                                    key={w.label}
                                    type="button"
                                    size="sm"
                                    variant={timeframe === w.value ? 'solid' : 'outline'}
                                    colorScheme={timeframe === w.value ? 'accent' : 'neutral'}
                                    onClick={() => handleWindowChange(w.value)}
                                    className="font-mono"
                                >
                                    {w.label}
                                </Button>
                            ))}
                        </div>
                    </div>
                </Card>
            </SceneStage>

            <PageLayout
                maxWidth="xl"
                withPadding={false}
                className="relative z-10 flex flex-col gap-6 px-6 pb-8"
            >
                {isLoading && rows.length === 0 ? (
                    <Skeleton variant="block" className="h-96" />
                ) : (
                    <>
                        <div className="flex flex-wrap items-center justify-between gap-4 min-w-0">
                            <div className="flex flex-wrap items-end gap-2 ml-auto">
                                <div className="flex flex-col gap-1 min-w-0">
                                    <Label htmlFor="benchmark-select">Benchmark</Label>
                                    <Select
                                        id="benchmark-select"
                                        aria-label="Benchmark"
                                        value={benchmark}
                                        onChange={(e) => setBenchmark(e.target.value)}
                                        options={BENCHMARK_OPTIONS.map((opt) => ({
                                            label: `${opt.label} (${opt.ticker})`,
                                            value: opt.ticker,
                                        }))}
                                    />
                                </div>
                                <Button
                                    type="button"
                                    size="sm"
                                    variant="outline"
                                    colorScheme="neutral"
                                    onClick={handlePlotTop}
                                >
                                    Plot Top {MAX_PLOTTED_SERIES}
                                </Button>
                                <Button
                                    type="button"
                                    size="sm"
                                    variant="outline"
                                    colorScheme="neutral"
                                    onClick={() => setPlottedIds([])}
                                >
                                    Clear
                                </Button>
                            </div>
                        </div>

                        <PortfolioComparisonChart
                            data={slice.portfolios}
                            benchmarkData={slice.benchmarkData}
                            selectedBenchmark={benchmark}
                            timeframe={timeframeKey(timeframe)}
                            hideSelector
                            selectedIds={plottedIds}
                            onSelectionChange={setPlottedIds}
                            maxSelected={MAX_PLOTTED_SERIES}
                        />

                        <LeaderboardTable
                            models={rows}
                            selectedPortfolioIds={plottedIds}
                            currentPage={currentPage}
                            pageSize={LEADERBOARD_PAGE_SIZE}
                            totalCount={pageData.totalCount}
                            sortField={sortField}
                            sortOrder={sortOrder}
                            isFetching={isFetching}
                            onSortChange={handleSortChange}
                            onPageChange={handlePageChange}
                            onToggleSelect={handleToggleSelect}
                        />
                    </>
                )}
            </PageLayout>
        </div>
    );
}

export default LeaderboardPage;
