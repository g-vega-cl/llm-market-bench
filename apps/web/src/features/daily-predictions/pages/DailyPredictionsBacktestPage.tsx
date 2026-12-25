import type { PromptExperiment } from '@llm-market-bench/database';
import {
    Badge,
    Button,
    Card,
    SectionHeading,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from '@llm-market-bench/ui-design-system';
import { Link } from '@tanstack/react-router';
import { useState } from 'react';
import { meanConvictionPoints, normalizeConvictionPoints } from '~/shared/conviction';
import { formatEasternShortDateWithYear } from '~/utils/date';
import { CognitiveToolboxCard } from '../../autoresearch/components/CognitiveToolboxCard';
import { PromptBlocksCard } from '../../autoresearch/components/PromptBlocksCard';
import { PromptChanges } from '../../autoresearch/components/PromptChanges';
import { ResearchRationaleCard } from '../../autoresearch/components/ResearchRationaleCard';
import { splitPromptSections } from '../../autoresearch/utils/promptSections';
import type { DailyPrediction } from '../api/fetch-daily-predictions';
import { DEFAULT_DAILY_PREDICTOR_TOOLS } from './DailyPredictionsPage';

interface Props {
    initialPredictions: DailyPrediction[];
    experiments: PromptExperiment[];
}

function PredictionTableRow({ pred }: { pred: DailyPrediction }) {
    const isUp = pred.predicted_direction === 'UP';
    const isCorrect = pred.is_correct === true;

    return (
        <TableRow>
            <TableCell>{pred.target_date || pred.prediction_date}</TableCell>
            <TableCell className="font-mono">{pred.ticker}</TableCell>
            <TableCell>
                <Badge colorScheme={isUp ? 'success' : 'danger'} variant="soft" size="xs">
                    {pred.predicted_direction}
                </Badge>
            </TableCell>
            <TableCell className="font-mono">{pred.confidence}%</TableCell>
            <TableCell tone="muted" className="font-mono">
                {pred.open_price !== null && pred.close_price !== null ? (
                    <span>
                        ${pred.open_price.toFixed(2)} → ${pred.close_price.toFixed(2)}
                    </span>
                ) : (
                    'Pending'
                )}
            </TableCell>
            <TableCell>
                {pred.status === 'evaluated' ? (
                    <span className={`font-bold ${isCorrect ? 'text-success' : 'text-danger'}`}>
                        {isCorrect ? '✓ Correct' : '✗ Incorrect'}
                    </span>
                ) : (
                    <span className="text-muted">Pending</span>
                )}
            </TableCell>
            <TableCell tone="muted" className="font-mono">
                {pred.conviction_score !== null && pred.conviction_score !== undefined
                    ? `${pred.conviction_score >= 0 ? '+' : ''}${pred.conviction_score.toFixed(2)}`
                    : '-'}
            </TableCell>
            <TableCell tone="muted">
                <code className="text-accent">{pred.prompt_variant_tag || 'baseline'}</code>
            </TableCell>
        </TableRow>
    );
}

export function DailyPredictionsBacktestPage({ initialPredictions, experiments }: Props) {
    const [selectedExpId, setSelectedExpId] = useState<string | null>(
        experiments.length > 0 ? experiments[0].id : null,
    );

    const evaluatedPredictions = initialPredictions.filter((p) => p.status === 'evaluated');
    const correctCount = evaluatedPredictions.filter((p) => p.is_correct === true).length;
    const totalEvaluated = evaluatedPredictions.length;
    const accuracyPct =
        totalEvaluated > 0 ? ((correctCount / totalEvaluated) * 100).toFixed(1) : '0.0';

    const meanConviction = meanConvictionPoints(evaluatedPredictions);
    const convictionScore =
        meanConviction === null ? 'N/A' : normalizeConvictionPoints(meanConviction).toFixed(1);

    const selectedExperiment = experiments.find((e) => e.id === selectedExpId) || experiments[0];

    return (
        <div className="w-full max-w-7xl mx-auto p-6 font-sans flex flex-col gap-6 min-w-0">
            {/* Header */}
            <div className="flex flex-wrap items-center justify-between gap-4">
                <div className="flex flex-col gap-1">
                    <div className="flex items-center gap-3 flex-wrap">
                        <SectionHeading>S&P Daily Predictor Backtest Arena</SectionHeading>
                        <Badge colorScheme="accent" variant="soft">
                            DeepSeek Flash Sandbox
                        </Badge>
                    </div>
                    <p className="text-xs font-normal text-muted">
                        Temporal sandbox audit of S&P 500 (SPY) daily open-to-close predictions and
                        weekly prompt mutations.
                    </p>
                </div>

                <div className="flex gap-2 flex-wrap">
                    <Link
                        to="/daily-predictions"
                        className="rounded border border-rule bg-surface px-4 py-2 text-sm font-medium text-ink no-underline hover:bg-parchment transition-colors duration-100"
                    >
                        ← Live Predictions
                    </Link>
                    <Link
                        to="/autoresearch-backtest"
                        className="rounded border border-rule bg-surface px-4 py-2 text-sm font-medium text-ink no-underline hover:bg-parchment transition-colors duration-100"
                    >
                        Portfolio Backtests →
                    </Link>
                </div>
            </div>

            {/* Metrics Overview Cards */}
            <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,13rem),1fr))] gap-4 items-stretch min-w-0">
                <Card className="p-5 flex flex-col justify-between gap-2 h-full rounded">
                    <div className="text-sm font-bold uppercase tracking-wider text-muted">
                        Backtest Directional Accuracy
                    </div>
                    <div className="text-sm font-bold font-mono text-ink tabular-nums">
                        {accuracyPct}%
                    </div>
                    <div className="text-xs font-normal text-muted">
                        {correctCount} / {totalEvaluated} correct predictions
                    </div>
                </Card>

                <Card className="p-5 flex flex-col justify-between gap-2 h-full rounded">
                    <div className="text-sm font-bold uppercase tracking-wider text-muted">
                        Conviction Score
                    </div>
                    <div className="text-sm font-bold font-mono text-ink tabular-nums">
                        {convictionScore}
                    </div>
                    <div className="text-xs font-normal text-muted">
                        Calibrated confidence · 50 = coin flip
                    </div>
                </Card>

                <Card className="p-5 flex flex-col justify-between gap-2 h-full rounded">
                    <div className="text-sm font-bold uppercase tracking-wider text-muted">
                        Backtest Runs Logged
                    </div>
                    <div className="text-sm font-bold font-mono text-ink tabular-nums">
                        {initialPredictions.length}
                    </div>
                    <div className="text-xs font-normal text-muted">
                        Model: DeepSeek Flash (`deepseek-flash`)
                    </div>
                </Card>

                <Card className="p-5 flex flex-col justify-between gap-2 h-full rounded">
                    <div className="text-sm font-bold uppercase tracking-wider text-muted">
                        Prompt Experiments
                    </div>
                    <div className="text-sm font-bold font-mono text-accent tabular-nums">
                        {experiments.length}
                    </div>
                    <div className="text-xs font-normal text-muted">
                        Mutated strategy variants tracked
                    </div>
                </Card>
            </div>

            {/* Backtest Predictions Log */}
            <Card className="p-6 flex flex-col gap-4 rounded min-w-0">
                <div className="text-sm font-bold text-ink uppercase tracking-wider">
                    Historical Backtest Predictions Log
                </div>

                {initialPredictions.length === 0 ? (
                    <div className="paper-slot p-6 text-center text-xs font-normal text-muted">
                        No backtest predictions found.
                    </div>
                ) : (
                    <div className="overflow-x-auto min-w-0">
                        <Table>
                            <TableHeader>
                                <TableRow>
                                    <TableHead>Date</TableHead>
                                    <TableHead>Ticker</TableHead>
                                    <TableHead>Predicted</TableHead>
                                    <TableHead>Confidence</TableHead>
                                    <TableHead>Actual Open / Close</TableHead>
                                    <TableHead>Outcome</TableHead>
                                    <TableHead>Conviction</TableHead>
                                    <TableHead>Prompt Variant</TableHead>
                                </TableRow>
                            </TableHeader>
                            <TableBody>
                                {initialPredictions.map((pred) => (
                                    <PredictionTableRow key={pred.id} pred={pred} />
                                ))}
                            </TableBody>
                        </Table>
                    </div>
                )}
            </Card>

            {/* Backtest Prompt Experiments Arena */}
            <Card className="p-6 flex flex-col gap-4 rounded min-w-0">
                <div className="text-sm font-bold text-ink uppercase tracking-wider">
                    Backtest Prompt Experiments Arena
                </div>

                {experiments.length === 0 ? (
                    <div className="paper-slot p-6 text-center text-xs font-normal text-muted">
                        No prompt experiments recorded in backtest database.
                    </div>
                ) : (
                    <div className="flex flex-wrap gap-6 items-start min-w-0 w-full">
                        {/* Variant List Sidebar */}
                        <div className="w-full flex-1 basis-72 min-w-0 flex flex-col gap-2">
                            <div className="text-sm font-bold uppercase tracking-wider text-muted">
                                Variant Lineage
                            </div>
                            <div className="flex flex-col gap-2 max-h-96 overflow-y-auto pr-1 min-w-0">
                                {experiments.map((exp) => {
                                    const isSelected = exp.id === selectedExperiment?.id;
                                    return (
                                        <Button
                                            type="button"
                                            key={exp.id}
                                            variant="outline"
                                            colorScheme={isSelected ? 'accent' : 'neutral'}
                                            onClick={() => setSelectedExpId(exp.id)}
                                            className="w-full text-left min-w-0 p-3 flex flex-col items-start gap-1"
                                        >
                                            <div className="text-sm font-bold break-all">
                                                {exp.variant_tag}
                                            </div>
                                            <div className="text-xs font-normal text-muted mt-1">
                                                {exp.status.toUpperCase()} •{' '}
                                                {exp.experiment_type || 'incremental'}
                                            </div>
                                        </Button>
                                    );
                                })}
                            </div>
                        </div>

                        {/* Variant Details */}
                        <div className="w-full flex-[3] basis-96 min-w-0 flex flex-col gap-6">
                            {selectedExperiment && (
                                <div className="min-w-0 flex flex-col gap-4">
                                    <div className="flex justify-between items-center flex-wrap gap-2 min-w-0">
                                        <h3 className="text-sm font-bold text-ink break-all m-0">
                                            Variant: {selectedExperiment.variant_tag}
                                        </h3>
                                        <span className="text-xs font-normal text-muted">
                                            Created:{' '}
                                            {formatEasternShortDateWithYear(
                                                selectedExperiment.created_at,
                                            )}
                                        </span>
                                    </div>

                                    {(() => {
                                        const parentExperiment = selectedExperiment.parent_tag
                                            ? experiments.find(
                                                  (e) =>
                                                      e.variant_tag ===
                                                      selectedExperiment.parent_tag,
                                              )
                                            : null;

                                        return (
                                            <div className="flex flex-col gap-6 min-w-0">
                                                {/* Cognitive Toolbox */}
                                                <CognitiveToolboxCard
                                                    selectedTools={
                                                        (
                                                            selectedExperiment.research_output as {
                                                                selected_tools?: string[];
                                                            }
                                                        )?.selected_tools ||
                                                        DEFAULT_DAILY_PREDICTOR_TOOLS
                                                    }
                                                    parentSelectedTools={
                                                        parentExperiment
                                                            ? (
                                                                  parentExperiment.research_output as {
                                                                      selected_tools?: string[];
                                                                  }
                                                              )?.selected_tools ||
                                                              DEFAULT_DAILY_PREDICTOR_TOOLS
                                                            : undefined
                                                    }
                                                    title="Daily Predictor Cognitive Toolbox"
                                                    subtitle="Contextual data feeds and analytical tools provided to the daily predictor model."
                                                />

                                                {/* Modular Reasoning Blocks */}
                                                <PromptBlocksCard
                                                    selectedBlocks={
                                                        (
                                                            selectedExperiment.research_output as {
                                                                selected_prompt_blocks?: string[];
                                                            }
                                                        )?.selected_prompt_blocks
                                                    }
                                                    parentSelectedBlocks={
                                                        parentExperiment
                                                            ? (
                                                                  parentExperiment.research_output as {
                                                                      selected_prompt_blocks?: string[];
                                                                  }
                                                              )?.selected_prompt_blocks
                                                            : undefined
                                                    }
                                                />

                                                {/* Meta-Researcher Rationale & Conviction */}
                                                <ResearchRationaleCard
                                                    experiment={selectedExperiment}
                                                />

                                                {/* Prompt Changes Diff */}
                                                <PromptChanges
                                                    experiment={selectedExperiment}
                                                    parentExperiment={parentExperiment}
                                                />

                                                {/* Segmented Prompt Inspector */}
                                                {(() => {
                                                    const { header, mutable, footer, isSplit } =
                                                        splitPromptSections(
                                                            selectedExperiment.prompt_content,
                                                        );

                                                    if (!isSplit) {
                                                        return (
                                                            <div className="p-4 paper-slot rounded flex flex-col gap-2 min-w-0">
                                                                <div className="text-sm font-bold uppercase tracking-wider text-muted">
                                                                    The Predictor Prompt
                                                                </div>
                                                                <pre className="whitespace-pre-wrap break-words font-mono text-xs max-h-96 overflow-y-auto m-0 text-ink">
                                                                    {
                                                                        selectedExperiment.prompt_content
                                                                    }
                                                                </pre>
                                                            </div>
                                                        );
                                                    }

                                                    return (
                                                        <div className="flex flex-col gap-4 min-w-0">
                                                            {header && (
                                                                <div className="p-4 paper-slot rounded flex flex-col gap-2 min-w-0">
                                                                    <div className="text-sm font-bold text-muted uppercase tracking-wider">
                                                                        Frozen System Header
                                                                    </div>
                                                                    <pre className="whitespace-pre-wrap break-words font-mono text-xs text-muted max-h-48 overflow-y-auto m-0">
                                                                        {header}
                                                                    </pre>
                                                                </div>
                                                            )}

                                                            <div className="p-4 paper-card rounded flex flex-col gap-2 min-w-0">
                                                                <div className="flex items-center justify-between">
                                                                    <div className="text-sm font-bold text-success uppercase tracking-wider">
                                                                        Mutable Analytical
                                                                        Strategies
                                                                    </div>
                                                                    <span className="text-sm text-success px-2 py-0.5 rounded font-mono font-bold paper-slot">
                                                                        v
                                                                        {
                                                                            selectedExperiment.variant_tag
                                                                        }
                                                                    </span>
                                                                </div>
                                                                <pre className="whitespace-pre-wrap break-words font-mono text-xs text-ink max-h-96 overflow-y-auto m-0">
                                                                    {mutable}
                                                                </pre>
                                                            </div>

                                                            {footer && (
                                                                <div className="p-4 paper-slot rounded flex flex-col gap-2 min-w-0">
                                                                    <div className="text-sm font-bold text-muted uppercase tracking-wider">
                                                                        Frozen Output Format &
                                                                        Schema
                                                                    </div>
                                                                    <pre className="whitespace-pre-wrap break-words font-mono text-xs text-muted max-h-48 overflow-y-auto m-0">
                                                                        {footer}
                                                                    </pre>
                                                                </div>
                                                            )}
                                                        </div>
                                                    );
                                                })()}
                                            </div>
                                        );
                                    })()}
                                </div>
                            )}
                        </div>
                    </div>
                )}
            </Card>
        </div>
    );
}
