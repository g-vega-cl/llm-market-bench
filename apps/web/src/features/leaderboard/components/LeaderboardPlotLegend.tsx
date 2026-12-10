import { Button } from '@llm-market-bench/ui-design-system';

export interface PlotLegendSeries {
    portfolioId: string;
    name: string;
    returnPct: number | null;
    colorClass: string;
}

interface LeaderboardPlotLegendProps {
    series: PlotLegendSeries[];
    benchmarkTicker: string;
    benchmarkLabel: string;
    benchmarkReturnPct: number | null;
    /** False when no row in this cohort carries a portfolio, so nothing can be plotted. */
    hasPlottableRows?: boolean;
    onToggle: (portfolioId: string) => void;
}

function toneClass(value: number | null): string {
    if (value === null || !Number.isFinite(value)) return 'text-voxel-muted';
    return value >= 0 ? 'text-success' : 'text-danger';
}

function formatPct(value: number | null): string {
    if (value === null || !Number.isFinite(value)) return '—';
    return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
}

/**
 * The chip row under the chart. Each chip prints the standings return — the
 * number in the card above, not where the curve happens to end — and toggles
 * exactly the series it names.
 */
export function LeaderboardPlotLegend({
    series,
    benchmarkTicker,
    benchmarkLabel,
    benchmarkReturnPct,
    hasPlottableRows = true,
    onToggle,
}: LeaderboardPlotLegendProps) {
    return (
        <div className="flex flex-col gap-2 min-w-0">
            <div className="voxel-trough flex flex-wrap items-center gap-2 p-2 min-w-0">
                <div className="flex items-center gap-2 px-2 py-1 min-w-0">
                    <span className="inline-block h-2 w-2 shrink-0 bg-accent" aria-hidden="true" />
                    <span className="text-xs font-normal text-voxel-muted whitespace-nowrap">
                        {benchmarkLabel} ({benchmarkTicker})
                    </span>
                    <span
                        className={`font-mono text-xs font-normal tabular-nums whitespace-nowrap ${toneClass(
                            benchmarkReturnPct,
                        )}`}
                    >
                        {formatPct(benchmarkReturnPct)}
                    </span>
                </div>

                {series.map((item) => (
                    <Button
                        key={item.portfolioId}
                        type="button"
                        size="sm"
                        variant="outline"
                        colorScheme="neutral"
                        aria-pressed
                        aria-label={`Remove ${item.name} from the chart`}
                        onClick={() => onToggle(item.portfolioId)}
                    >
                        <span
                            className={`inline-block h-2 w-2 shrink-0 ${item.colorClass}`}
                            aria-hidden="true"
                        />
                        <span className="min-w-0 max-w-36 truncate">{item.name}</span>
                        <span
                            className={`font-mono tabular-nums whitespace-nowrap ${toneClass(
                                item.returnPct,
                            )}`}
                        >
                            {formatPct(item.returnPct)}
                        </span>
                    </Button>
                ))}

                {series.length === 0 ? (
                    <span className="text-xs font-normal text-voxel-muted px-2 py-1">
                        {hasPlottableRows
                            ? 'No curves plotted — tap Plot on a card, or Top 3.'
                            : 'No plottable curve in this cohort — every row here ranks without a portfolio.'}
                    </span>
                ) : null}
            </div>

            <p className="text-xs font-normal text-voxel-muted">
                Chip values are the standings return for the window. Each curve normalizes at that
                bot's own first data point, so a bot that started mid-window can end its line away
                from its chip — and the plotted set is the window's top three by that return, not
                the three highest curve ends. The benchmark chip measures the whole window slice.
            </p>
        </div>
    );
}
