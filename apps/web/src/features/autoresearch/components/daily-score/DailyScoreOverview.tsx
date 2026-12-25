import { Badge, MetricTile, SectionHeading } from '@llm-market-bench/ui-design-system';

interface DailyScoreOverviewProps {
    isActive: boolean;
    isPending?: boolean;
    dailyScore: number;
    dailyExcessReturn: number;
    opportunityCost: number;
    dailyDrawdownPenalty: number;
}

function StatusBadges({ isActive, isPending }: { isActive: boolean; isPending: boolean }) {
    if (!isActive) {
        return (
            <Badge variant="soft" colorScheme="neutral" className="rounded">
                COMPLETED WEEK
            </Badge>
        );
    }

    return (
        <>
            <Badge variant="soft" colorScheme="success" showDot>
                LIVE TRACKING
            </Badge>
            {isPending ? (
                <Badge
                    variant="soft"
                    colorScheme="warning"
                    className="tracking-wider uppercase px-2 py-0.5"
                >
                    Day 1 In Progress (First Close 4:00 PM ET)
                </Badge>
            ) : (
                <Badge
                    variant="soft"
                    colorScheme="warning"
                    className="tracking-wider uppercase px-2 py-0.5"
                >
                    Provisional Do-Nothing (0.00%)
                </Badge>
            )}
        </>
    );
}

function RunningScoreDisplay({
    isPending,
    dailyScore,
}: {
    isPending: boolean;
    dailyScore: number;
}) {
    if (isPending) {
        return (
            <div className="text-sm font-bold font-mono tracking-tight text-warning">Pending</div>
        );
    }

    const isPositive = dailyScore >= 0;
    const scoreColor = isPositive
        ? 'text-pine drop-shadow-[0_0_10px_rgba(52,211,153,0.15)]'
        : 'text-terracotta';

    return (
        <div className={`text-sm font-bold font-mono tracking-tight ${scoreColor}`}>
            {isPositive ? '+' : ''}
            {dailyScore.toFixed(4)}
        </div>
    );
}

export function DailyScoreOverview({
    isActive,
    isPending = false,
    dailyScore,
    dailyExcessReturn,
    opportunityCost,
    dailyDrawdownPenalty,
}: DailyScoreOverviewProps) {
    return (
        <>
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 relative z-10">
                <div className="flex flex-col gap-1">
                    <div className="flex items-center gap-2 flex-wrap">
                        <SectionHeading className="tracking-tight">
                            Daily Autoresearch Score
                        </SectionHeading>
                        <StatusBadges isActive={isActive} isPending={isPending} />
                    </div>
                    <p className="text-muted text-xs font-normal max-w-lg">
                        Real-time daily evaluation of the Meta-Researcher prompt performance against
                        active benchmark parameters.
                    </p>
                </div>

                <div className="flex flex-col items-end">
                    <div className="text-sm font-bold text-muted uppercase tracking-wider">
                        Running Score
                    </div>
                    <RunningScoreDisplay isPending={isPending} dailyScore={dailyScore} />
                </div>
            </div>

            {/* Daily Metric Grid */}
            <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,12rem),1fr))] gap-4 relative z-10 items-stretch">
                <MetricTile
                    label="Daily Excess Return"
                    value={
                        isPending ? (
                            <span className="text-amber font-mono text-sm">Pending EOD Close</span>
                        ) : (
                            <span
                                className={dailyExcessReturn >= 0 ? 'text-pine' : 'text-terracotta'}
                            >
                                {dailyExcessReturn >= 0 ? '+' : ''}
                                {dailyExcessReturn.toFixed(4)}%
                            </span>
                        )
                    }
                    className="bg-stone border-rule hover:border-pine/20"
                />
                <MetricTile
                    label="Risk-Free Excess (vs 10Y Bond)"
                    value={
                        isPending ? (
                            <span className="text-amber font-mono text-sm">Pending EOD Close</span>
                        ) : (
                            <span
                                className={
                                    opportunityCost >= 0
                                        ? 'text-pine font-mono'
                                        : 'text-terracotta font-mono'
                                }
                            >
                                {opportunityCost >= 0 ? '+' : ''}
                                {opportunityCost.toFixed(4)}%
                            </span>
                        )
                    }
                    className="bg-stone border-rule hover:border-pine/20"
                />
                <MetricTile
                    label="Daily Risk Penalty"
                    value={
                        isPending ? (
                            <span className="text-muted font-mono text-sm">0.00%</span>
                        ) : (
                            <span className="text-terracotta font-mono">
                                -{dailyDrawdownPenalty.toFixed(4)}%
                            </span>
                        )
                    }
                    className="bg-stone border-rule hover:border-terracotta/20"
                />
            </div>
        </>
    );
}
