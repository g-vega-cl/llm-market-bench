import type {
    LeaderboardCategoryCounts,
    LeaderboardPagePayload,
    LLMLeaderboardRow,
    PortfolioTrustAudit,
} from '@llm-market-bench/database';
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
import { Link } from '@tanstack/react-router';
import { createServerFn } from '@tanstack/react-start';
import * as React from 'react';
import { CedarRidgeBackdrop } from '~/features/home/backdrop/CedarRidgeBackdrop';
import { SceneHudControls } from '~/features/home/backdrop/SceneHudControls';
import { useDioramaStage } from '~/features/home/backdrop/useDioramaStage';
import type { ComparisonPayload } from '~/features/portfolios/api/fetch-portfolios';
import { BENCHMARK_OPTIONS } from '~/features/portfolios/components/BenchmarkSelector';
import {
    assignPortfolioColors,
    PORTFOLIO_COLORS,
    PortfolioComparisonChart,
} from '~/features/portfolios/components/PortfolioComparisonChart';
import { precomputeAllTimeframes } from '~/features/portfolios/lib/comparison-timeframes';
import {
    type FetchLeaderboardPageParams,
    fetchLeaderboardPage,
    type LeaderboardCategory,
    type LeaderboardSortDir,
    type LeaderboardSortField,
} from '../api/fetch-leaderboard';
import { fetchLeaderboardTopPlots } from '../api/fetch-top-plots';
import { LeaderboardCards } from '../components/LeaderboardCards';
import { LeaderboardPlotLegend, type PlotLegendSeries } from '../components/LeaderboardPlotLegend';
import {
    DEFAULT_PLOTTED_SERIES,
    LEADERBOARD_PAGE_SIZE,
    MAX_PLOTTED_SERIES,
    pickDefaultPlots,
} from '../lib/constants';
import { getLeaderboardDisplayInfo } from '../lib/model-helper';

const getLeaderboardPageFn = createServerFn({ method: 'GET' })
    .validator((d: FetchLeaderboardPageParams) => d)
    .handler(async ({ data }: { data: FetchLeaderboardPageParams }) => {
        return fetchLeaderboardPage(data);
    });

/**
 * The chart's opening set: the window+category leaders by trustworthiness.
 * Separate from the standings read because that one follows the reader's sort,
 * and sorting must not move the curves.
 */
const getLeaderboardTopPlotsFn = createServerFn({ method: 'GET' })
    .validator((d: { timeWindowDays: number | null; category: LeaderboardCategory }) => d)
    .handler(
        async ({
            data,
        }: {
            data: { timeWindowDays: number | null; category: LeaderboardCategory };
        }) => {
            return fetchLeaderboardTopPlots(data);
        },
    );

interface LeaderboardPageProps {
    initialData?: LeaderboardPagePayload;
    initialAtmosphere?: AtmospherePhase;
    initialComparisonData?: ComparisonPayload;
    initialTrustAudits?: Record<string, PortfolioTrustAudit>;
    comparisonFetchFn?: () => Promise<ComparisonPayload>;
}

const EMPTY_LEADERBOARD_PAGE: LeaderboardPagePayload = {
    rows: [],
    podium: [],
    totalCount: 0,
    counts: { all: 0, llm: 0, system: 0 },
};

/** Swatches in the chart's colour order, so a chip can never borrow a series' hue. */
const SWATCH_CLASSES = [
    'bg-sky-500',
    'bg-emerald-500',
    'bg-violet-500',
    'bg-pink-500',
    'bg-cyan-500',
];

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

interface ReceiptsSummary {
    auditedCount: number;
    totalFills: number;
    alpacaMatchPct: number;
    latestDate: string;
}

/** Aggregate live audit & Alpaca paper-order receipt coverage for the hero bar. */
function summarizeReceipts(audits: Record<string, PortfolioTrustAudit>): ReceiptsSummary | null {
    const entries = Object.values(audits);
    if (entries.length === 0) return null;
    const totalFills = entries.reduce((sum, a) => sum + (a.total_trades ?? 0), 0);
    const alpacaMatchPct =
        totalFills > 0
            ? entries.reduce(
                  (sum, a) => sum + (a.alpaca_match_pct ?? 0) * (a.total_trades ?? 0),
                  0,
              ) / totalFills
            : entries.reduce((sum, a) => sum + (a.alpaca_match_pct ?? 0), 0) / entries.length;
    const latestDate = entries.reduce(
        (latest, a) => (a.as_of_date > latest ? a.as_of_date : latest),
        entries[0]?.as_of_date ?? '',
    );
    return { auditedCount: entries.length, totalFills, alpacaMatchPct, latestDate };
}

/** Percent change across the window slice, the same anchor the cards read. */
function benchmarkReturn(points: { price: number }[] | undefined): number | null {
    if (!points || points.length < 2) return null;
    const first = points[0].price;
    const last = points[points.length - 1].price;
    if (!Number.isFinite(first) || !Number.isFinite(last) || first === 0) return null;
    return ((last - first) / first) * 100;
}

export function LeaderboardPage({
    initialData,
    initialAtmosphere,
    initialComparisonData,
    initialTrustAudits = {},
    comparisonFetchFn,
}: LeaderboardPageProps) {
    const [timeframe, setTimeframe] = React.useState<number | null>(30);
    const [category, setCategory] = React.useState<LeaderboardCategory>('all');
    const [sortField, setSortField] = React.useState<LeaderboardSortField>('trust');
    const [sortOrder, setSortOrder] = React.useState<LeaderboardSortDir>('desc');
    const [currentPage, setCurrentPage] = React.useState<number>(1);
    const [manualSelection, setManualSelection] = React.useState<{
        key: string;
        ids: string[];
    } | null>(null);
    const [benchmark, setBenchmark] = React.useState<string>('SPY');
    const keepPreviousRef = React.useRef(true);

    const { atmosphere, motion, cycleAtmosphere, toggleMotion } =
        useDioramaStage(initialAtmosphere);

    const isDefaultQuery =
        timeframe === 30 &&
        category === 'all' &&
        sortField === 'trust' &&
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

    const plotDefaultsQuery = useQuery<LLMLeaderboardRow[]>({
        queryKey: ['leaderboard-top-plots', timeframe, category],
        queryFn: async () => {
            const topRows = await getLeaderboardTopPlotsFn({
                data: { timeWindowDays: timeframe, category },
            });
            return topRows ?? [];
        },
        initialData: isDefaultQuery ? (initialData?.rows ?? []) : undefined,
        staleTime: 60_000,
        refetchOnWindowFocus: false,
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

    // Cohort counts are window-level totals that do not depend on the
    // selected category, so keep the last known counts while a
    // window/category switch is in flight instead of flashing (0).
    const lastCountsRef = React.useRef<LeaderboardCategoryCounts | null>(null);
    React.useEffect(() => {
        if (data?.counts) {
            lastCountsRef.current = data.counts;
        }
    }, [data?.counts]);

    const pageData = data ?? EMPTY_LEADERBOARD_PAGE;
    const rows = pageData.rows;
    const counts = data?.counts ?? lastCountsRef.current ?? EMPTY_LEADERBOARD_PAGE.counts;
    const topRows = plotDefaultsQuery.data ?? [];

    const slice = React.useMemo(
        () => precomputeAllTimeframes(comparisonQuery.data)[timeframeKey(timeframe)],
        [comparisonQuery.data, timeframe],
    );

    // Window and category own the plotted set; a manual pick survives paging
    // and sorting, but not a window or category it was not made in.
    const selectionKey = `${timeframe ?? 'all'}|${category}`;

    // Keep each window's derived set after it has loaded once, so returning to
    // 30D re-plots 30D's top 3 on the first paint instead of a benchmark-only
    // chart while the read is in flight.
    const defaultsCacheRef = React.useRef<Record<string, string[]>>({});
    React.useEffect(() => {
        if (plotDefaultsQuery.data) {
            defaultsCacheRef.current[selectionKey] = pickDefaultPlots(plotDefaultsQuery.data);
        }
    }, [plotDefaultsQuery.data, selectionKey]);

    const defaultPlottedIds =
        defaultsCacheRef.current[selectionKey] ??
        (plotDefaultsQuery.data ? pickDefaultPlots(plotDefaultsQuery.data) : []);

    const plottedIds =
        manualSelection && manualSelection.key === selectionKey
            ? manualSelection.ids
            : defaultPlottedIds;

    // Rows the page has rendered, so a chip keeps its standings number after
    // the reader pages away from the card it came from.
    const seenRowsRef = React.useRef<Record<string, LLMLeaderboardRow>>({});
    React.useEffect(() => {
        for (const row of [...rows, ...topRows]) {
            if (row.portfolio_id) seenRowsRef.current[row.portfolio_id] = row;
        }
    }, [rows, topRows]);

    const rowByPortfolioId = React.useMemo(() => {
        const lookup: Record<string, LLMLeaderboardRow> = { ...seenRowsRef.current };
        for (const row of [...rows, ...topRows]) {
            if (row.portfolio_id) lookup[row.portfolio_id] = row;
        }
        return lookup;
    }, [rows, topRows]);

    const benchmarkLabel =
        BENCHMARK_OPTIONS.find((option) => option.ticker === benchmark)?.label ?? benchmark;
    const benchmarkReturnPct = React.useMemo(
        () => benchmarkReturn(slice.benchmarkData?.[benchmark]),
        [slice, benchmark],
    );

    const legendSeries = React.useMemo<PlotLegendSeries[]>(() => {
        const active = slice.portfolios.filter((portfolio) =>
            plottedIds.includes(portfolio.portfolioId),
        );
        const colors = assignPortfolioColors(active.map((portfolio) => portfolio.portfolioId));
        return active.map((portfolio) => {
            const swatchIndex = PORTFOLIO_COLORS.indexOf(colors[portfolio.portfolioId]);
            const row = rowByPortfolioId[portfolio.portfolioId];
            return {
                portfolioId: portfolio.portfolioId,
                name: row ? getLeaderboardDisplayInfo(row).name : portfolio.portfolioId.slice(0, 8),
                returnPct: row ? row.return_pct : null,
                colorClass: SWATCH_CLASSES[swatchIndex] ?? SWATCH_CLASSES[0],
            };
        });
    }, [slice, plottedIds, rowByPortfolioId]);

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
        if (next === timeframe) return;
        keepPreviousRef.current = false;
        setManualSelection(null);
        setTimeframe(next);
        setCurrentPage(1);
    };

    const handlePageChange = (next: number) => {
        keepPreviousRef.current = true;
        setCurrentPage(next);
    };

    const handleCategoryChange = (next: LeaderboardCategory) => {
        if (next === category) return;
        keepPreviousRef.current = false;
        setManualSelection(null);
        setCategory(next);
        setCurrentPage(1);
    };

    const handleTogglePlot = (portfolioId: string) => {
        const current = plottedIds;
        if (current.includes(portfolioId)) {
            setManualSelection({
                key: selectionKey,
                ids: current.filter((id) => id !== portfolioId),
            });
            return;
        }
        if (current.length >= MAX_PLOTTED_SERIES) return;
        const row = rowByPortfolioId[portfolioId];
        if (row) seenRowsRef.current[portfolioId] = row;
        setManualSelection({ key: selectionKey, ids: [...current, portfolioId] });
    };

    const handlePlotTop = () => {
        // While the derived set is still loading — or when this cohort ranks
        // nothing with a portfolio — do not pin an empty manual set: it would
        // suppress the top three that lands a moment later.
        if (defaultPlottedIds.length === 0) {
            setManualSelection(null);
            return;
        }
        setManualSelection({ key: selectionKey, ids: defaultPlottedIds });
    };

    const handleClearPlot = () => {
        setManualSelection({ key: selectionKey, ids: [] });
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
                            <h1 className="text-lg font-bold text-voxel-ink">Audited Strategies</h1>
                            <p className="text-xs font-normal text-voxel-muted leading-relaxed">
                                Live LLM and systematic trading portfolios benchmarked against SPY
                                with full trade ledgers and external Alpaca paper-order receipts.
                            </p>
                            {(() => {
                                const receipts = summarizeReceipts(initialTrustAudits);
                                return (
                                    <div
                                        data-testid="receipts-summary"
                                        className="voxel-trough px-3 py-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs font-normal font-mono text-voxel-muted"
                                    >
                                        {receipts ? (
                                            <>
                                                <span className="text-voxel-ink whitespace-nowrap">
                                                    {receipts.auditedCount} audited
                                                </span>
                                                <span className="whitespace-nowrap">
                                                    {receipts.totalFills.toLocaleString('en-US')}{' '}
                                                    fills · Alpaca{' '}
                                                    {receipts.alpacaMatchPct.toFixed(0)}%
                                                </span>
                                                <span className="whitespace-nowrap">
                                                    As of {receipts.latestDate}
                                                </span>
                                            </>
                                        ) : (
                                            <span className="whitespace-nowrap">
                                                Live SPY audit pending post-close run
                                            </span>
                                        )}
                                        <Link
                                            to="/audits"
                                            className="text-accent hover:underline whitespace-nowrap ml-auto"
                                        >
                                            Ledger receipts →
                                        </Link>
                                    </div>
                                );
                            })()}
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
                                    aria-pressed={category === tab.id}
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
                                    aria-pressed={timeframe === w.value}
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
                                    Top {DEFAULT_PLOTTED_SERIES}
                                </Button>
                                <Button
                                    type="button"
                                    size="sm"
                                    variant="outline"
                                    colorScheme="neutral"
                                    onClick={handleClearPlot}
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
                            onSelectionChange={(ids) =>
                                setManualSelection({ key: selectionKey, ids })
                            }
                            maxSelected={MAX_PLOTTED_SERIES}
                            legend={
                                <LeaderboardPlotLegend
                                    series={legendSeries}
                                    benchmarkTicker={benchmark}
                                    benchmarkLabel={benchmarkLabel}
                                    benchmarkReturnPct={benchmarkReturnPct}
                                    hasPlottableRows={rows.some((row) => !!row.portfolio_id)}
                                    onToggle={handleTogglePlot}
                                />
                            }
                        />

                        <LeaderboardCards
                            rows={rows}
                            plottedIds={plottedIds}
                            benchmarkTicker={benchmark}
                            benchmarkReturnPct={benchmarkReturnPct}
                            trustAudits={initialTrustAudits}
                            currentPage={currentPage}
                            pageSize={LEADERBOARD_PAGE_SIZE}
                            totalCount={pageData.totalCount}
                            sortField={sortField}
                            sortOrder={sortOrder}
                            isFetching={isFetching}
                            onSortChange={handleSortChange}
                            onPageChange={handlePageChange}
                            onTogglePlot={handleTogglePlot}
                        />
                    </>
                )}
            </PageLayout>
        </div>
    );
}

export default LeaderboardPage;
