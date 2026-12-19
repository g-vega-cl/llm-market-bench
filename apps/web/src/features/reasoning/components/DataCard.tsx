import { Badge } from '@llm-market-bench/ui-design-system';

// biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
export function DataCard({ item }: { item: Record<string, any> }) {
    if (typeof item !== 'object' || item === null) {
        return (
            <div className="rounded-none bg-voxel-trough p-3 font-mono text-xs font-normal text-voxel-ink">
                {String(item)}
            </div>
        );
    }

    const entries = Object.entries(item);
    const longTextFields = entries.filter(
        ([k, v]) =>
            typeof v === 'string' &&
            (v.length > 60 || k.includes('reasoning') || k.includes('summary')),
    );
    const shortFields = entries.filter(([k, _v]) => !longTextFields.find(([lk]) => lk === k));

    return (
        <div className="flex h-full flex-col gap-4 rounded-none bg-voxel-trough p-4">
            <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,12rem),1fr))] items-stretch gap-4">
                {shortFields.map(([k, v]) => (
                    <div key={k} className="flex flex-col gap-1">
                        <h6 className="text-sm font-bold uppercase tracking-wider text-voxel-muted">
                            {k.replace(/_/g, ' ')}
                        </h6>
                        <div className="break-words text-sm font-bold text-voxel-ink">
                            {typeof v === 'boolean' ? (
                                <Badge
                                    variant="soft"
                                    colorScheme={v ? 'success' : 'danger'}
                                    size="sm"
                                >
                                    {v ? 'YES' : 'NO'}
                                </Badge>
                            ) : (
                                String(v)
                            )}
                        </div>
                    </div>
                ))}
            </div>
            {longTextFields.length > 0 && (
                <div className="flex flex-col gap-4 border-t border-voxel-bevel-hi pt-4">
                    {longTextFields.map(([k, v]) => (
                        <div key={k} className="flex flex-col gap-2">
                            <h6 className="text-sm font-bold uppercase tracking-wider text-voxel-muted">
                                {k.replace(/_/g, ' ')}
                            </h6>
                            <div className="whitespace-pre-wrap rounded-none bg-voxel-surface p-3 text-xs font-normal leading-relaxed text-voxel-ink">
                                {String(v)}
                            </div>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}
