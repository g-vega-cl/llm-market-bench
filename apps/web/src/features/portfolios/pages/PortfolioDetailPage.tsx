import type {
    Portfolio,
    PortfolioPerformance,
    PositionWithReasoning,
    TradeWithReasoning,
} from '@llm-market-bench/database';
import { Badge, Card, PageLayout, SectionHeading } from '@llm-market-bench/ui-design-system';
import { usePostHog } from '@posthog/react';
import { useSuspenseQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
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
        <span className="font-mono text-xs text-muted tabular-nums whitespace-nowrap">
            Last updated: {formatEasternDateTime(timestamp)}
        </span>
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

    const totalEquity = Number(portfolio.total_equity ?? portfolio.cash_balance ?? 0);
    const cashBalance = Number(portfolio.cash_balance ?? 0);

    return (
        <div className="min-h-screen bg-ground text-ink">
            <PageLayout className="px-6 py-8 flex flex-col gap-8" withPadding={false}>
                <header className="flex flex-col gap-4">
                    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b border-rule pb-2 font-mono text-xs text-muted">
                        <Link to="/" className="hover:text-ink whitespace-nowrap">
                            ‹ Live Portfolios
                        </Link>
                        <PortfolioLastUpdatedText timestamp={portfolio.last_updated_at} />
                    </div>

                    <div className="flex flex-col gap-2 border-b-2 border-ink pb-4">
                        <h1 className="type-display text-ink capitalize">
                            {portfolio.owner_id.replace(/-/g, ' ')}
                        </h1>
                        <p className="type-body-sm text-muted">
                            Portfolio analysis and performance timeline.
                            {modelEpoch && (
                                <>
                                    {' '}
                                    <span
                                        className="font-mono text-ink"
                                        data-testid="portfolio-model-epoch"
                                    >
                                        {formatModelEpoch(modelEpoch)}
                                    </span>
                                </>
                            )}
                        </p>
                    </div>

                    <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,14rem),1fr))] gap-4 border-b border-rule pb-4">
                        <div className="flex flex-col gap-1">
                            <span className="type-label-sm text-muted">Total Equity</span>
                            <span className="type-mono-lg text-ink">
                                $
                                {totalEquity.toLocaleString('en-US', {
                                    minimumFractionDigits: 2,
                                    maximumFractionDigits: 2,
                                })}
                            </span>
                        </div>
                        {todayPct !== null && (
                            <div className="flex flex-col gap-1">
                                <span className="type-label-sm text-muted">Daily Move</span>
                                <span
                                    className={`type-mono-lg ${
                                        todayPct >= 0 ? 'text-pine' : 'text-terracotta'
                                    }`}
                                >
                                    {`${todayPct >= 0 ? '+' : ''}${todayPct.toFixed(2)}%`}
                                </span>
                            </div>
                        )}
                        <div className="flex flex-col gap-1">
                            <span className="type-label-sm text-muted">Cash Balance</span>
                            <span className="type-mono-lg text-ink">
                                $
                                {cashBalance.toLocaleString('en-US', {
                                    minimumFractionDigits: 2,
                                    maximumFractionDigits: 2,
                                })}
                            </span>
                        </div>
                    </div>
                </header>

                <div className="flex flex-col gap-8">
                    <StrategyExplainer ownerId={portfolio.owner_id} />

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
                                className="text-center text-muted"
                            >
                                No performance history available yet. Performance is recorded daily.
                            </Card>
                        )}
                    </section>

                    {themes && themes.length > 0 && (
                        <FrontierThemeCards themes={themes} positions={positions} />
                    )}

                    {forces && forces.length > 0 && (
                        <FutureForceCards forces={forces} positions={positions} />
                    )}

                    <section className="flex flex-col gap-4 border-t border-rule pt-6">
                        <SectionHeading>Current Positions</SectionHeading>
                        <PositionsTable positions={positions} themes={themes} trades={trades} />
                    </section>

                    <section className="flex flex-col gap-4 border-t border-rule pt-6">
                        <div className="flex flex-wrap items-center justify-between gap-2">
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
