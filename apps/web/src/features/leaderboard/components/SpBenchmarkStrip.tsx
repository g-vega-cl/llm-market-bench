export interface SpBenchmarkStripProps {
    benchmark: {
        todayPct: number;
        weekPct: number;
    };
}

function normalizePct(value: number): number {
    return Math.abs(value) < 0.005 ? 0 : value;
}

function formatMovePct(value: number): string {
    const pct = normalizePct(value);
    if (pct === 0) return '0.00%';
    return `${pct > 0 ? '+' : ''}${pct.toFixed(2)}%`;
}

function moveToneClass(value: number): string {
    const pct = normalizePct(value);
    if (pct === 0) return 'text-muted';
    return pct > 0 ? 'text-success' : 'text-danger';
}

export function SpBenchmarkStrip({ benchmark }: SpBenchmarkStripProps) {
    const spToday = benchmark.todayPct;
    const spWeek = benchmark.weekPct;

    return (
        <div
            data-testid="sp-benchmark-strip"
            className="paper-slot flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-xs font-normal"
        >
            <span className="type-label text-ink">S&amp;P 500 Benchmark</span>
            <div className="flex flex-wrap items-center gap-x-5 gap-y-1 font-mono tabular-nums">
                <div className="flex items-center gap-1.5">
                    <span className="text-muted">Today</span>
                    <span className={`font-medium ${moveToneClass(spToday)}`}>
                        {formatMovePct(spToday)}
                    </span>
                </div>
                <div className="flex items-center gap-1.5">
                    <span className="text-muted">Week</span>
                    <span className={`font-medium ${moveToneClass(spWeek)}`}>
                        {formatMovePct(spWeek)}
                    </span>
                </div>
            </div>
        </div>
    );
}
