import { Badge } from '@llm-market-bench/ui-design-system';
import { formatEasternTime } from '~/utils/date';
import type { DailyPrediction } from '../api/fetch-daily-predictions';

export interface DailyPostMortemCardProps {
    prediction: DailyPrediction;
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

export function DailyPostMortemCard({ prediction }: DailyPostMortemCardProps) {
    const hasPostMortem = Boolean(
        prediction.postmortem_evaluated_at ||
            prediction.postmortem_category ||
            prediction.postmortem_lesson,
    );

    if (!hasPostMortem) {
        return null;
    }

    const category = prediction.postmortem_category;
    const categoryScheme = getCategoryColorScheme(category);
    const hasFlawedAssumption =
        Boolean(prediction.postmortem_flawed_assumption) &&
        prediction.postmortem_flawed_assumption?.trim().toLowerCase() !== 'none';

    return (
        <div className="flex flex-col gap-3 p-4 rounded bg-surface border border-rule">
            <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                    <span className="text-sm font-bold uppercase tracking-wider text-ink">
                        Post-Market Evaluation (GPT-6 Luna)
                    </span>
                    {prediction.postmortem_evaluated_at && (
                        <span className="text-xs font-normal text-muted font-mono">
                            {formatEasternTime(prediction.postmortem_evaluated_at)}
                        </span>
                    )}
                </div>

                <div className="flex flex-wrap items-center gap-2">
                    {category && (
                        <Badge variant="solid" colorScheme={categoryScheme} size="sm">
                            {category.replace(/_/g, ' ')}
                        </Badge>
                    )}
                    {prediction.was_predictable !== null &&
                        prediction.was_predictable !== undefined && (
                            <Badge
                                variant={prediction.was_predictable ? 'soft' : 'soft'}
                                colorScheme={prediction.was_predictable ? 'accent' : 'neutral'}
                                size="sm"
                            >
                                {prediction.was_predictable
                                    ? 'PREDICTABLE PRE-MARKET'
                                    : 'UNFORESEEN / NOISE'}
                            </Badge>
                        )}
                </div>
            </div>

            {/* Flawed Assumption (if any) */}
            {hasFlawedAssumption && (
                <div className="flex flex-col gap-1">
                    <div className="text-sm font-bold uppercase tracking-wider text-terracotta">
                        Flawed Morning Assumption
                    </div>
                    <p className="text-xs font-normal text-terracotta leading-relaxed p-3 rounded bg-terracotta-tint border border-terracotta/30 m-0">
                        {prediction.postmortem_flawed_assumption}
                    </p>
                </div>
            )}

            {/* Actionable Lesson Learned */}
            {prediction.postmortem_lesson && (
                <div className="flex flex-col gap-1">
                    <div className="text-sm font-bold uppercase tracking-wider text-pine flex items-center gap-1.5">
                        <span>Actionable Lesson Learned</span>
                    </div>
                    <p className="text-xs text-pine leading-relaxed font-normal p-3 rounded bg-pine-tint border border-pine/30 m-0">
                        {prediction.postmortem_lesson}
                    </p>
                </div>
            )}
        </div>
    );
}
