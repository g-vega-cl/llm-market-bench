import type { HomepageHeaderStat } from '@llm-market-bench/database';
import { Button } from '@llm-market-bench/ui-design-system';
import * as React from 'react';

const WINDOW_OPTIONS = [
    { days: 1, label: '1D' },
    { days: 7, label: '7D' },
    { days: 30, label: '30D' },
] as const;

export type HeaderWindowDays = (typeof WINDOW_OPTIONS)[number]['days'];

/**
 * V16 defaulted to 1D; 30D is the first-paint default until the engine's
 * open-snapshot lane has captured a session (1D reads `—` without an open mark).
 */
const DEFAULT_WINDOW_DAYS: HeaderWindowDays = 30;

function formatSignedPct(value: number | null): string {
    if (value === null || !Number.isFinite(value)) return '—';
    return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
}

function toneClass(value: number | null): string {
    if (value === null || !Number.isFinite(value)) return 'text-muted';
    return value >= 0 ? 'text-success' : 'text-danger';
}

function findStat(
    stats: HomepageHeaderStat[],
    windowDays: HeaderWindowDays,
): HomepageHeaderStat | null {
    return stats.find((stat) => stat.windowDays === windowDays) ?? null;
}

/**
 * NYT broadsheet double-ruled masthead for `/`.
 * Best/Avg/Med are excess-vs-SPY returns for the Arena-eligible ranked cohort.
 * Switches client-side across the three precomputed windows without refetching.
 */
export function HomepageHeaderBar({ stats }: { stats: HomepageHeaderStat[] }) {
    const [windowDays, setWindowDays] = React.useState<HeaderWindowDays>(DEFAULT_WINDOW_DAYS);
    const [hasSwitched, setHasSwitched] = React.useState(false);
    const stat = findStat(stats, windowDays);
    const statSwapClass = hasSwitched ? ' header-stat-swap' : '';
    const cohortSize = stat?.cohortSize ?? 0;
    const cohortLabel =
        cohortSize === 1 ? "1 book's excess vs SPY:" : `${cohortSize} books' excess vs SPY:`;
    const metrics: Array<{ label: string; value: number | null }> = [
        { label: 'Best', value: stat?.bestExcessPct ?? null },
        { label: 'Avg', value: stat?.avgExcessPct ?? null },
        { label: 'Med', value: stat?.medExcessPct ?? null },
    ];

    return (
        <header className="flex flex-col gap-3 min-w-0">
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b border-rule pb-2 font-mono text-xs text-muted tabular-nums">
                <span className="whitespace-nowrap">benchify.dev · Live Audit Edition</span>
                <span className="whitespace-nowrap">
                    {stat?.asOf ? `As of ${stat.asOf}` : 'Sequential SPRT Audit'}
                </span>
            </div>

            <div className="flex flex-col items-center text-center gap-2 py-4 border-b-2 border-ink min-w-0">
                <h1 className="type-display text-ink text-balance">
                    Can AI outperform the market?
                </h1>
                <p className="type-body-sm text-muted max-w-2xl">
                    Live autonomous portfolios and frontier models scored against SPY with
                    independent venue receipts and sequential significance bounds.
                </p>
            </div>

            <div
                data-testid="homepage-header-bar"
                className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-rule pb-3 font-mono text-xs text-muted min-w-0"
            >
                <div className="flex flex-wrap items-center gap-x-4 gap-y-2 min-w-0">
                    <fieldset
                        aria-label="Time window"
                        className="inline-flex items-center gap-1 rounded border border-rule bg-stone p-1 shrink-0 m-0 min-w-0"
                    >
                        {WINDOW_OPTIONS.map((option) => (
                            <Button
                                key={option.days}
                                size="sm"
                                variant={windowDays === option.days ? 'solid' : 'outline'}
                                colorScheme={windowDays === option.days ? 'accent' : 'neutral'}
                                aria-pressed={windowDays === option.days}
                                onClick={() => {
                                    if (option.days === windowDays) return;
                                    setHasSwitched(true);
                                    setWindowDays(option.days);
                                }}
                            >
                                {option.label}
                            </Button>
                        ))}
                    </fieldset>

                    <span
                        key={`cohort-${windowDays}`}
                        className={`whitespace-nowrap${statSwapClass}`}
                    >
                        <span className="sr-only">Arena-eligible cohort: </span>
                        {cohortLabel}
                    </span>

                    {metrics.map((metric) => (
                        <span
                            key={`${metric.label}-${windowDays}`}
                            className={`whitespace-nowrap tabular-nums${statSwapClass}`}
                        >
                            {metric.label}{' '}
                            <span className={toneClass(metric.value)}>
                                {formatSignedPct(metric.value)}
                            </span>
                        </span>
                    ))}
                </div>

                <a
                    href="#trust-audits"
                    className="ml-auto whitespace-nowrap text-ink font-medium hover:underline focus-visible:underline"
                >
                    Inspect books ›
                </a>
            </div>
        </header>
    );
}
