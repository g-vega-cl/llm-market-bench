import { Badge, Card, SectionHeading } from '@llm-market-bench/ui-design-system';
import type { DailyPrediction } from '../api/fetch-daily-predictions';

export interface DailyLessonsLedgerCardProps {
    predictions?: DailyPrediction[];
}

function getCategoryColorScheme(
    category?: string | null,
): 'success' | 'danger' | 'warning' | 'info' | 'neutral' {
    switch (category) {
        case 'ACCURATE_CAPTURE':
            return 'success';
        case 'INTRADAY_REVERSAL':
        case 'CATALYST_INVERSION':
            return 'danger';
        case 'TIMID_MAGNITUDE':
            return 'info';
        case 'OVERSHOT_TARGET':
        case 'UNFORESEEN_SHOCK':
            return 'warning';
        default:
            return 'neutral';
    }
}

function LessonItem({ prediction }: { prediction: DailyPrediction }) {
    const category = prediction.postmortem_category;
    const categoryScheme = getCategoryColorScheme(category);
    const hasFlawedAssumption =
        Boolean(prediction.postmortem_flawed_assumption) &&
        prediction.postmortem_flawed_assumption?.trim().toLowerCase() !== 'none';

    return (
        <div className="p-4 rounded bg-stone/70 border border-rule flex flex-col gap-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                    <span className="font-mono text-sm font-bold text-ink">
                        {prediction.target_date}
                    </span>
                    <Badge
                        variant="soft"
                        colorScheme={prediction.is_correct ? 'success' : 'danger'}
                        size="xs"
                    >
                        {prediction.is_correct ? 'CORRECT' : 'MISSED'}
                    </Badge>
                    <span className="text-sm font-bold text-muted">
                        {prediction.predicted_direction === 'UP' ? '▲ UP' : '▼ DOWN'} (
                        {prediction.confidence}%)
                    </span>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                    {category && (
                        <Badge variant="solid" colorScheme={categoryScheme} size="xs">
                            {category.replace(/_/g, ' ')}
                        </Badge>
                    )}
                    {prediction.was_predictable !== null &&
                        prediction.was_predictable !== undefined && (
                            <Badge
                                variant={prediction.was_predictable ? 'soft' : 'soft'}
                                colorScheme={prediction.was_predictable ? 'accent' : 'neutral'}
                                size="xs"
                            >
                                {prediction.was_predictable ? 'PREDICTABLE' : 'UNFORESEEN'}
                            </Badge>
                        )}
                </div>
            </div>

            {hasFlawedAssumption && (
                <div className="flex flex-col gap-1">
                    <div className="text-sm font-bold uppercase tracking-wider text-terracotta">
                        Flawed Morning Assumption
                    </div>
                    <p className="text-xs text-terracotta leading-relaxed p-2.5 rounded bg-terracotta-tint border border-terracotta/30 font-normal m-0">
                        {prediction.postmortem_flawed_assumption}
                    </p>
                </div>
            )}

            {prediction.postmortem_lesson && (
                <div className="flex flex-col gap-1">
                    <div className="text-sm font-bold uppercase tracking-wider text-pine">
                        Actionable Lesson
                    </div>
                    <p className="text-xs text-pine leading-relaxed font-normal p-2.5 rounded bg-pine-tint border border-pine/30 m-0">
                        {prediction.postmortem_lesson}
                    </p>
                </div>
            )}
        </div>
    );
}

export function DailyLessonsLedgerCard({ predictions = [] }: DailyLessonsLedgerCardProps) {
    const predictionsWithLessons = predictions.filter((p) =>
        Boolean(p.postmortem_lesson || p.postmortem_category),
    );

    // Sort by target_date descending
    const sortedLessons = [...predictionsWithLessons].sort((a, b) =>
        b.target_date.localeCompare(a.target_date),
    );

    return (
        <Card className="p-5 flex flex-col gap-5 min-w-0 rounded">
            <div className="flex flex-col gap-1">
                <SectionHeading>Daily Causal Lessons & Post-Mortems</SectionHeading>
                <p className="text-xs text-muted leading-relaxed m-0">
                    Durable causal rules and flawed assumptions diagnosed daily at 5:15 PM ET by
                    GPT-6 Luna to feed weekly Sunday autoresearch prompt evolution.
                </p>
            </div>

            {sortedLessons.length === 0 ? (
                <div className="p-4 bg-stone/70 rounded border border-rule text-xs text-muted italic">
                    No daily post-mortem lessons recorded for this track yet. Evaluations run
                    automatically at session close (5:15 PM ET).
                </div>
            ) : (
                <div className="flex flex-col gap-3">
                    {sortedLessons.map((p) => (
                        <LessonItem key={p.id} prediction={p} />
                    ))}
                </div>
            )}
        </Card>
    );
}
