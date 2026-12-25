import type { CauseAndEffectEntry } from '../api/fetch-cause-and-effect';

export function CauseAndEffectCard({ entry }: { entry: CauseAndEffectEntry }) {
    const { event, analysis, market_outcome, confidence, tags, created_at } = entry;

    return (
        <div className="bg-surface border border-rule rounded p-6 shadow-sm hover:border-info/40 transition-all group">
            <div className="flex flex-col md:flex-row md:items-start gap-6">
                <div className="flex-1 flex flex-col gap-4">
                    <div className="flex items-center gap-4 text-sm uppercase tracking-wider font-bold text-muted">
                        <span>
                            {new Date(created_at).toLocaleDateString('en-US', {
                                timeZone: 'America/New_York',
                                year: 'numeric',
                                month: 'short',
                                day: 'numeric',
                            })}
                        </span>
                        <span className="w-1 h-1 bg-stone rounded" />
                        <span className="text-info">Confidence: {confidence}%</span>
                    </div>

                    <div className="flex flex-col gap-1">
                        <h3 className="text-sm font-bold text-ink group-hover:text-info transition-colors">
                            {event?.content
                                ? event.content.split('\n')[0].substring(0, 80)
                                : 'Market Event Analysis'}
                        </h3>
                        <p className="text-xs font-normal text-muted leading-relaxed line-clamp-3">
                            {event?.content}
                        </p>
                    </div>

                    <div className="p-4 bg-info-tint border border-info/20 rounded flex flex-col gap-1">
                        <div className="text-sm uppercase tracking-wider font-bold text-info">
                            Market Outcome
                        </div>
                        <div className="text-sm font-bold text-ink">{market_outcome}</div>
                    </div>

                    <div className="flex flex-col gap-1">
                        <div className="text-sm uppercase tracking-wider font-bold text-muted">
                            Causal Analysis
                        </div>
                        <div className="text-xs font-normal text-muted leading-relaxed whitespace-pre-wrap">
                            {analysis}
                        </div>
                    </div>

                    <div className="flex flex-wrap gap-2 pt-2">
                        {tags?.map((tag: string) => (
                            <span
                                key={tag}
                                className="px-2.5 py-1 bg-stone text-muted text-sm uppercase font-bold rounded border border-rule"
                            >
                                {tag}
                            </span>
                        ))}
                    </div>
                </div>
            </div>
        </div>
    );
}
