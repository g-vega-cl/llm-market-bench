import type { HomepageHeaderStat } from '@llm-market-bench/database';

const COLUMNS: ReadonlyArray<{ windowDays: HomepageHeaderStat['windowDays']; label: string }> = [
    { windowDays: 1, label: '1D' },
    { windowDays: 7, label: '7D' },
    { windowDays: 30, label: '30D' },
    { windowDays: 90, label: '90D' },
    { windowDays: 0, label: 'All' },
];

const METRICS: ReadonlyArray<{
    label: string;
    field: 'bestExcessPct' | 'avgExcessPct' | 'medExcessPct';
}> = [
    { label: 'Best', field: 'bestExcessPct' },
    { label: 'Avg', field: 'avgExcessPct' },
    { label: 'Median', field: 'medExcessPct' },
];

function normalizePct(value: number | null): number | null {
    if (value === null || !Number.isFinite(value)) return null;
    return Math.abs(value) < 0.05 ? 0 : value;
}

function formatSignedPct(value: number | null): string {
    const pct = normalizePct(value);
    if (pct === null) return '—';
    if (pct === 0) return '0.0%';
    return `${pct > 0 ? '+' : ''}${pct.toFixed(1)}%`;
}

function toneClass(value: number | null): string {
    const pct = normalizePct(value);
    if (pct === null || pct === 0) return 'text-muted';
    return pct > 0 ? 'text-success' : 'text-danger';
}

function findStat(
    stats: HomepageHeaderStat[],
    windowDays: HomepageHeaderStat['windowDays'],
): HomepageHeaderStat | null {
    return stats.find((stat) => stat.windowDays === windowDays) ?? null;
}

/**
 * Homepage metric-rows table for `/`: a static `{cohort} portfolios vs SPY`
 * table with Best / Avg / Median excess-vs-SPY rows across all active ranked
 * portfolios over 1D, 7D, 30D, 90D, and All (per-book since inception). Every
 * window is precomputed by `get_homepage_header_stats()`.
 */
export function HomepageHeaderBar({ stats }: { stats: HomepageHeaderStat[] }) {
    const bookCount = stats.reduce((max, stat) => Math.max(max, stat.cohortSize), 0);

    return (
        <header className="flex flex-col min-w-0 border-b border-rule">
            <h1 className="sr-only">Benchify Live Portfolio Arena</h1>

            <section
                data-testid="homepage-header-bar"
                aria-labelledby="portfolio-vs-spy-heading"
                className="relative flex flex-col min-w-0 pt-8 sm:pt-0"
            >
                <table
                    className="w-full table-fixed border-collapse"
                    aria-labelledby="portfolio-vs-spy-heading"
                >
                    <thead>
                        <tr>
                            <th
                                scope="col"
                                className="w-11 pb-1.5 text-left align-baseline border-b border-rule sm:w-48"
                            >
                                <span
                                    id="portfolio-vs-spy-heading"
                                    className="type-title text-ink absolute left-0 top-0 sm:static"
                                >
                                    {bookCount} {bookCount === 1 ? 'portfolio' : 'portfolios'} vs
                                    SPY
                                </span>
                            </th>
                            {COLUMNS.map((column) => (
                                <th
                                    key={column.windowDays}
                                    scope="col"
                                    className="pb-1.5 text-right align-baseline type-label-sm text-muted border-b border-rule"
                                >
                                    {column.label}
                                </th>
                            ))}
                        </tr>
                    </thead>
                    <tbody>
                        {METRICS.map((metric, rowIndex) => {
                            const rowRuleClass =
                                rowIndex < METRICS.length - 1 ? 'border-b border-rule' : '';
                            return (
                                <tr key={metric.field}>
                                    <th
                                        scope="row"
                                        className={`py-1.5 text-left type-label text-muted ${rowRuleClass}`}
                                    >
                                        {metric.label}
                                    </th>
                                    {COLUMNS.map((column) => {
                                        const stat = findStat(stats, column.windowDays);
                                        const value = stat ? stat[metric.field] : null;
                                        return (
                                            <td
                                                key={column.windowDays}
                                                className={`py-1.5 text-right type-mono-sm font-medium ${toneClass(value)} ${rowRuleClass}`}
                                            >
                                                {formatSignedPct(value)}
                                            </td>
                                        );
                                    })}
                                </tr>
                            );
                        })}
                    </tbody>
                </table>
            </section>
        </header>
    );
}
