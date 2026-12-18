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
    if (value === null || !Number.isFinite(value)) return 'text-voxel-muted';
    return value >= 0 ? 'text-success' : 'text-danger';
}

function findStat(
    stats: HomepageHeaderStat[],
    windowDays: HeaderWindowDays,
): HomepageHeaderStat | null {
    return stats.find((stat) => stat.windowDays === windowDays) ?? null;
}

/**
 * The `/` header: the question h1 and the V16 stacked micro-bar. Best/Avg/Med
 * are excess-vs-SPY returns for the Arena-eligible ranked cohort (the same
 * gate as the 180D Trustworthy chart); the toggle reads from the loader's
 * three precomputed windows and never refetches.
 */
export function HomepageHeaderBar({ stats }: { stats: HomepageHeaderStat[] }) {
    const [windowDays, setWindowDays] = React.useState<HeaderWindowDays>(DEFAULT_WINDOW_DAYS);
    const [hasSwitched, setHasSwitched] = React.useState(false);
    const stat = findStat(stats, windowDays);
    // Only after a visitor switches the window do the values fade in; the
    // first paint keeps the numbers at full opacity (no above-the-fold reveal).
    const statSwapClass = hasSwitched ? ' header-stat-swap' : '';
    const metrics: Array<{ label: string; value: number | null }> = [
        { label: 'Best', value: stat?.bestExcessPct ?? null },
        { label: 'Avg', value: stat?.avgExcessPct ?? null },
        { label: 'Med', value: stat?.medExcessPct ?? null },
    ];

    return (
        <header className="flex flex-wrap items-center gap-x-4 gap-y-3 min-w-0">
            <h1 className="text-lg font-bold text-voxel-ink min-w-0">
                Can AI outperform the market?
            </h1>
            <div
                data-testid="homepage-header-bar"
                className="voxel-trough flex flex-1 basis-72 flex-wrap items-center gap-x-4 gap-y-2 min-w-0 px-3 py-2 text-xs font-normal font-mono text-voxel-muted"
            >
                <fieldset
                    aria-label="Time window"
                    className="flex items-center gap-1 shrink-0 m-0 p-0 border-0 min-w-0"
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

                <span key={`cohort-${windowDays}`} className={`whitespace-nowrap${statSwapClass}`}>
                    <span className="sr-only">Arena-eligible cohort: </span>
                    {stat?.cohortSize ?? 0} books
                </span>

                <span className="whitespace-nowrap">vs SPY</span>

                {metrics.map((metric) => (
                    <span
                        key={`${metric.label}-${windowDays}`}
                        className={`whitespace-nowrap${statSwapClass}`}
                    >
                        {metric.label}{' '}
                        <span className={toneClass(metric.value)}>
                            {formatSignedPct(metric.value)}
                        </span>
                    </span>
                ))}

                <span key={`spy-${windowDays}`} className={`whitespace-nowrap${statSwapClass}`}>
                    <span className="sr-only">Benchmark </span>SPY:{' '}
                    <span className="text-accent">{formatSignedPct(stat?.spyPct ?? null)}</span>
                </span>

                <a
                    href="#trust-audits"
                    className="ml-auto whitespace-nowrap text-accent hover:underline focus-visible:underline"
                >
                    Inspect books →
                </a>
            </div>
        </header>
    );
}
