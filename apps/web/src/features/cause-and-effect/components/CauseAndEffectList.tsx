import type { CauseAndEffectEntry } from '../api/fetch-cause-and-effect';
import { CauseAndEffectCard } from './CauseAndEffectCard';

export function CauseAndEffectList({ entries }: { entries: CauseAndEffectEntry[] }) {
    if (entries.length === 0) {
        return (
            <div className="text-muted py-12 text-center border border-dashed border-rule rounded text-xs font-normal">
                No cause and effect entries found yet. The AI library is still growing.
            </div>
        );
    }

    return (
        <div className="grid grid-cols-1 gap-6">
            {entries.map((entry) => (
                <CauseAndEffectCard key={entry.id} entry={entry} />
            ))}
        </div>
    );
}
