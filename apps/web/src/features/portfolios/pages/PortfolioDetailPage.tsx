import type {
    Portfolio,
    PortfolioPerformance,
    PositionWithReasoning,
    TradeWithReasoning,
} from '@llm-market-bench/database';
import {
    Badge,
    Card,
    MetricTile,
    PageLayout,
    SectionHeading,
} from '@llm-market-bench/ui-design-system';
import { usePostHog } from '@posthog/react';
import { useSuspenseQuery } from '@tanstack/react-query';
import * as React from 'react';
import { formatEasternDateTime, getEasternDate } from '~/utils/date';
import type {
    BenchmarkDataPoint,
    FrontierTheme,
    FutureForce,
    PortfolioModelEpochSummary,
} from '../api/fetch-portfolios';
import { BenchmarkSelector } from '../components/BenchmarkSelector';
import { FrontierThemeCards } from '../components/FrontierThemeCards';
import { FutureForceCards } from '../components/FutureForceCards';
import { PerformanceChart } from '../components/PerformanceChart';
import { PositionsTable } from '../components/PositionsTable';
import { StrategyExplainer } from '../components/StrategyExplainer';
import { TradesTable } from '../components/TradesTable';
import { usePortfolioBenchmark } from '../hooks/usePortfolioBenchmark';
import { portfolioQueries } from '../queries/options';

interface PortfolioDetailData {
    portfolio: Portfolio;
    positions: PositionWithReasoning[];
    history: PortfolioPerformance[];
    trades: TradeWithReasoning[];
    themes?: FrontierTheme[];
    forces?: FutureForce[];
    modelEpoch?: PortfolioModelEpochSummary | null;
}

interface PortfolioDetailPageProps {
    initialData: PortfolioDetailData;
    fetchFn: (portfolioId: string) => Promise<PortfolioDetailData>;
    benchmarkFetchFn: (
        tickers: string[],
        startDate: string,
        endDate: string,
    ) => Promise<Record<string, BenchmarkDataPoint[]>>;
}

function PortfolioLastUpdatedText({ timestamp }: { timestamp?: string | null }) {
    if (!timestamp) return null;
    return (
        <p className="text-xs text-voxel-muted font-mono">
            Last updated: {formatEasternDateTime(timestamp)}
        </p>
    );
}

function formatModelEpoch(epoch: PortfolioModelEpochSummary): string {
    const parts = [epoch.model_id];
    if (epoch.provider_revision) parts.push(epoch.provider_revision);
    const start = getEasternDate(epoch.started_at);
    if (epoch.ended_at) {
        parts.push(`${start} → ${getEasternDate(epoch.ended_at)}`);
    } else {
        parts.push(`since ${start}`);
    }
    return parts.join(' · ');
}

export function PortfolioDetailPage({
    initialData,
    fetchFn,
    benchmarkFetchFn,
}: PortfolioDetailPageProps) {
    const posthog = usePostHog();

    const { data } = useSuspenseQuery({
        ...portfolioQueries.detail({
            id: initialData.portfolio.id,
            fetchFn: () => fetchFn(initialData.portfolio.id),
        }),
        initialData,
    });

    const { portfolio, positions, history, trades, themes, forces, modelEpoch } = data;

    const todayPct = React.useMemo(() => {
        if (!history || history.length < 2) return null;
        const len = history.length;
        const last = Number(history[len - 1].total_equity);
        const prev = Number(history[len - 2].total_equity);
        return prev > 0 ? ((last - prev) / prev) * 100 : 0;
    }, [history]);

    const hasHistory = history && history.length > 0;
    const startDate = hasHistory ? history[0].date : '';
    const endDate = hasHistory ? history[history.length - 1].date : '';

    const {
        selectedBenchmark,
        onBenchmarkChange,
        benchmarkData,
        settledBenchmark,
        pendingBenchmark,
        benchmarkError,
    } = usePortfolioBenchmark({
        startDate,
        endDate,
        benchmarkFetchFn,
    });

    const portfolioId = portfolio?.id;
    const portfolioOwnerId = portfolio?.owner_id;
    React.useEffect(() => {
        if (!portfolioId || !portfolioOwnerId) return;
        posthog.capture('portfolio_viewed', {
            portfolio_id: portfolioId,
            owner_id: portfolioOwnerId,
        });
    }, [portfolioId, portfolioOwnerId, posthog]);

    if (!portfolio) {
        return <div>Portfolio not found</div>;
    }

    return (
        <div className="min-h-screen bg-voxel-canvas text-voxel-ink">
            <PageLayout className="px-4 py-8 flex flex-col gap-8" withPadding={false}>
                <header className="flex flex-wrap items-end justify-between gap-6 pb-4 border-b-2 border-voxel-bevel-hi">
                    <div className="flex flex-col gap-1">
                        <div className="flex items-center gap-3">
                            <SectionHeading>{portfolio.owner_id.replace(/-/g, ' ')}</SectionHeading>
                        </div>
                        <p className="text-voxel-muted text-xs font-normal">
                            Portfolio analysis and performance timeline.
                            {modelEpoch && (
                                <>
                                    {' '}
                                    <span className="font-mono" data-testid="portfolio-model-epoch">
                                        {formatModelEpoch(modelEpoch)}
                                    </span>
                                </>
                            )}
                        </p>
                        <PortfolioLastUpdatedText timestamp={portfolio.last_updated_at} />
                    </div>

                    <Card
                        padding="md"
                        className="grid grid-cols-[repeat(auto-fit,minmax(theme(spacing.36),1fr))] gap-4 items-stretch w-full"
                    >
                        <MetricTile
                            label="Total Equity"
                            value={`$${Number(portfolio.total_equity ?? portfolio.cash_balance ?? 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}
                        />
                        {todayPct !== null && (
                            <MetricTile
                                label="Daily Move"
                                value={`${todayPct >= 0 ? '+' : ''}${todayPct.toFixed(2)}%`}
                            />
                        )}
                        <MetricTile
                            label="Cash"
                            value={`$${Number(portfolio.cash_balance).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}
                        />
                    </Card>
                </header>

                <div className="flex flex-col gap-8">
                    <StrategyExplainer ownerId={portfolio.owner_id} />

                    {/* Performance Chart */}
                    <section className="flex flex-col gap-4">
                        <div className="flex flex-wrap items-center justify-between gap-4 w-full">
                            <BenchmarkSelector
                                selected={selectedBenchmark}
                                onChange={onBenchmarkChange}
                            />
                        </div>
                        <PerformanceChart
                            data={history || []}
                            benchmarkData={benchmarkData}
                            selectedBenchmark={settledBenchmark}
                            pendingBenchmark={pendingBenchmark}
                            benchmarkError={benchmarkError}
                            showPercentage={!!settledBenchmark}
                        />
                        {(!history || history.length === 0) && (
                            <Card
                                variant="outlined"
                                padding="md"
                                className="text-center text-voxel-muted"
                            >
                                No performance history available yet. Performance is recorded daily.
                            </Card>
                        )}
                    </section>

                    {/* Frontier Themes (sys-frontier-tech) */}
                    {themes && themes.length > 0 && (
                        <FrontierThemeCards themes={themes} positions={positions} />
                    )}

                    {/* Future Forces (sys-future-forces) */}
                    {forces && forces.length > 0 && (
                        <FutureForceCards forces={forces} positions={positions} />
                    )}

                    {/* Positions Table */}
                    <section className="flex flex-col gap-4">
                        <SectionHeading>Current Positions</SectionHeading>
                        <PositionsTable positions={positions} themes={themes} trades={trades} />
                    </section>

                    {/* Recent Trades Table */}
                    <section className="flex flex-col gap-4">
                        <div className="flex items-center justify-between">
                            <SectionHeading>Recent Trades</SectionHeading>
                            <Badge variant="soft" size="sm" colorScheme="neutral">
                                Audit Trail
                            </Badge>
                        </div>
                        <TradesTable trades={trades} />
                    </section>
                </div>
            </PageLayout>
        </div>
    );
}
