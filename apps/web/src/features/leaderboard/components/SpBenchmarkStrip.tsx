export interface SpBenchmarkStripProps {
    benchmark: {
        todayPct: number;
        weekPct: number;
    };
}

export function SpBenchmarkStrip({ benchmark }: SpBenchmarkStripProps) {
    const spToday = benchmark.todayPct;
    const spWeek = benchmark.weekPct;

    return (
        <div
            data-testid="sp-benchmark-strip"
            className="paper-slot flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-xs font-normal"
        >
            <span className="font-bold text-accent tracking-wider uppercase">
                S&amp;P 500 Benchmark
            </span>
            <div className="flex items-center gap-4 font-mono">
                <div className="flex items-center gap-1.5">
                    <span className="text-muted">Today</span>
                    <span
                        className={
                            spToday >= 0 ? 'text-success font-bold' : 'text-danger font-bold'
                        }
                    >
                        {spToday > 0 ? '+' : ''}
                        {spToday}%
                    </span>
                </div>
                <span className="text-muted">|</span>
                <div className="flex items-center gap-1.5">
                    <span className="text-muted">Week</span>
                    <span
                        className={spWeek >= 0 ? 'text-success font-bold' : 'text-danger font-bold'}
                    >
                        {spWeek > 0 ? '+' : ''}
                        {spWeek}%
                    </span>
                </div>
            </div>
        </div>
    );
}
