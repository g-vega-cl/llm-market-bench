import type { PromptExperiment } from '@llm-market-bench/database';
import { EmptyState, PageLayout, SectionHeading } from '@llm-market-bench/ui-design-system';
import { useSuspenseQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useState } from 'react';
import { ExperimentDetails } from '../components/ExperimentDetails';
import { ExperimentList } from '../components/ExperimentList';
import { ScoreCalculation } from '../components/ScoreCalculation';
import { autoresearchQueries } from '../queries/options';

interface BacktestAutoresearchPageProps {
    initialData: PromptExperiment[];
    fetchFn: () => Promise<PromptExperiment[]>;
}

export function BacktestAutoresearchPage({ initialData, fetchFn }: BacktestAutoresearchPageProps) {
    const { data: experiments } = useSuspenseQuery({
        ...autoresearchQueries.backtest({ fetchFn }),
        initialData,
    });

    const [selectedExperiment, setSelectedExperiment] = useState<PromptExperiment | null>(
        experiments.length > 0 ? experiments[0] : null,
    );

    return (
        <div className="min-h-screen bg-ground">
            {/* Page Header */}
            <div className="bg-surface border-b border-rule py-12">
                <PageLayout>
                    <div className="flex flex-col gap-4">
                        <div className="flex flex-wrap items-center justify-between gap-4">
                            <div className="flex flex-col gap-1">
                                <div className="flex items-center gap-2">
                                    <span className="text-xs font-normal uppercase tracking-widest text-accent bg-stone border border-rule px-2.5 py-0.5 rounded">
                                        Simulation Sandbox
                                    </span>
                                    <span className="text-xs font-normal text-muted">•</span>
                                    <span className="text-xs font-mono font-normal text-muted">
                                        12-Week Window
                                    </span>
                                </div>
                                <h1 className="text-sm font-bold text-ink tracking-tight uppercase">
                                    Backtest Auto-Research{' '}
                                    <span className="text-accent">Arena</span>
                                </h1>
                            </div>
                            <Link
                                to="/autoresearch"
                                className="inline-flex items-center justify-center rounded border border-rule bg-surface px-4 py-2 text-sm font-medium text-ink hover:bg-parchment transition-colors duration-100"
                            >
                                ← Switch to Live Arena
                            </Link>
                        </div>
                        <p className="text-muted text-xs font-normal max-w-2xl leading-relaxed">
                            Audit the performance of backtested prompts. Trace mutations, weekly
                            scores, and meta-researcher hypotheses generated inside our
                            point-in-time temporal sandbox.
                        </p>
                    </div>
                </PageLayout>
            </div>

            <PageLayout className="px-6 md:px-12 py-12 space-y-12" withPadding={false}>
                {/* Score Formula Reference Card */}
                <div className="bg-surface border border-rule rounded p-6">
                    <ScoreCalculation />
                </div>

                <div className="grid grid-cols-1 xl:grid-cols-12 gap-8">
                    {/* Sidebar: List of Backtest Experiments */}
                    <div className="xl:col-span-4 space-y-6">
                        <div className="flex items-center justify-between px-2">
                            <SectionHeading>Simulation Runs</SectionHeading>
                            <span className="text-xs font-normal text-muted uppercase tracking-widest bg-stone border border-rule px-2 py-0.5 rounded">
                                {experiments.length} Runs
                            </span>
                        </div>
                        <ExperimentList
                            experiments={experiments}
                            onSelect={setSelectedExperiment}
                            selectedId={selectedExperiment?.id}
                        />
                    </div>

                    {/* Main Details Panel */}
                    <div className="xl:col-span-8 space-y-6">
                        {selectedExperiment ? (
                            <div className="space-y-6">
                                <div className="flex items-center space-x-4 px-2">
                                    <SectionHeading>Run Details</SectionHeading>
                                    <div className="h-px flex-1 bg-rule" />
                                    <span className="text-sm font-mono text-info bg-info-tint px-2.5 py-0.5 rounded border border-info/20">
                                        {selectedExperiment.variant_tag}
                                    </span>
                                </div>
                                <ExperimentDetails
                                    experiment={selectedExperiment}
                                    parentExperiment={
                                        selectedExperiment.parent_tag
                                            ? experiments.find(
                                                  (e) =>
                                                      e.variant_tag ===
                                                      selectedExperiment.parent_tag,
                                              )
                                            : null
                                    }
                                />
                            </div>
                        ) : experiments.length === 0 ? (
                            <EmptyState
                                title="No backtest runs recorded yet"
                                subtitle="No simulation runs have been logged yet. New backtest prompt evaluations will appear here once completed."
                            />
                        ) : (
                            <div className="h-full flex items-center justify-center p-12 border-2 border-dashed border-rule rounded text-xs font-normal text-muted">
                                Select a backtest run to view prompt details and mutation reasoning
                            </div>
                        )}
                    </div>
                </div>
            </PageLayout>
        </div>
    );
}
