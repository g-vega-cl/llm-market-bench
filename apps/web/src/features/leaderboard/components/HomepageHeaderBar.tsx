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
 * Compact homepage stats bar for `/`.
 * Best/Avg/Med are excess-vs-SPY returns across all active ranked portfolios.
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
        <header className="flex flex-col min-w-0">
            <h1 className="sr-only">Benchify Live Portfolio Arena</h1>

            <div
                data-testid="homepage-header-bar"
                className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-rule pb-3 font-mono text-xs text-muted min-w-0"
            >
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

                {/* One wrapping item: holds the label + metrics together so a narrow bar gives the label its own row rather than stranding it beside the toggle. */}
                <div
                    data-testid="homepage-header-stats"
                    className="flex flex-wrap items-center gap-x-4 gap-y-2 min-w-0"
                >
                    <span
                        key={`cohort-${windowDays}`}
                        className={`whitespace-nowrap${statSwapClass}`}
                    >
                        <span className="sr-only">Active portfolios: </span>
                        {cohortLabel}
                    </span>

                    {/* One flex item so wrapped rows keep Best/Avg/Med together instead of splitting them around the basis label. */}
                    <span
                        data-testid="homepage-header-metrics"
                        className="inline-flex items-center gap-x-4"
                    >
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
                    </span>
                </div>

                <a
                    href="#trust-audits"
                    className="whitespace-nowrap text-ink font-medium hover:underline focus-visible:underline"
                >
                    Inspect books ›
                </a>
            </div>
        </header>
    );
}
