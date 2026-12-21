import { Button } from '@llm-market-bench/ui-design-system';
import * as React from 'react';
import { DataCard } from './DataCard';

function copyToClipboard(text: string): void {
    if (typeof navigator === 'undefined' || !navigator.clipboard?.writeText) return;
    navigator.clipboard.writeText(text).catch((err) => {
        console.error('Clipboard copy failed:', err);
    });
}

function RawJsonBlock({ value, label }: { value: unknown; label: string }) {
    const serialized = JSON.stringify(value, null, 2);
    return (
        <div className="flex min-w-0 flex-col gap-2 rounded-none bg-voxel-trough p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-voxel-bevel-hi pb-2">
                <span className="font-mono text-xs font-normal uppercase tracking-wider text-voxel-muted">
                    JSON payload
                </span>
                <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    colorScheme="neutral"
                    onClick={() => copyToClipboard(serialized)}
                >
                    {label}
                </Button>
            </div>
            <pre className="whitespace-pre-wrap break-all font-mono text-xs font-normal leading-relaxed text-voxel-ink">
                {serialized}
            </pre>
        </div>
    );
}

export function HumanFriendlyResponse({ response }: { response: unknown }) {
    const [activeTab, setActiveTab] = React.useState('RAW');

    if (!response || typeof response !== 'object') {
        return (
            <section className="flex min-w-0 flex-col gap-4">
                <div className="flex items-center gap-3">
                    <h4 className="whitespace-nowrap text-sm font-bold uppercase tracking-wider text-voxel-muted">
                        Output Schema
                    </h4>
                    <div className="h-px flex-1 bg-voxel-bevel-hi" />
                </div>
                <RawJsonBlock value={response} label="Copy" />
            </section>
        );
    }

    const resp = response as Record<string, unknown>;
    const keys = Object.keys(resp);
    const displayedKeys = [...keys, 'RAW'];

    return (
        <section className="flex min-w-0 flex-col gap-4">
            <div className="flex flex-wrap items-center justify-between gap-4">
                <div className="flex min-w-0 flex-1 items-center gap-3">
                    <h4 className="whitespace-nowrap text-sm font-bold uppercase tracking-wider text-voxel-muted">
                        Output Schema
                    </h4>
                    <div className="h-px flex-1 bg-voxel-bevel-hi" />
                </div>
                <div className="flex gap-1 overflow-x-auto rounded-none bg-voxel-trough p-1">
                    {displayedKeys.map((key) => (
                        <Button
                            key={key}
                            size="sm"
                            variant={activeTab === key ? 'solid' : 'outline'}
                            colorScheme={activeTab === key ? 'accent' : 'neutral'}
                            onClick={() => setActiveTab(key)}
                            className="whitespace-nowrap"
                        >
                            {key.replace(/_/g, ' ')}
                        </Button>
                    ))}
                </div>
            </div>

            <div>
                {activeTab === 'RAW' ? (
                    <RawJsonBlock value={response} label="Copy JSON" />
                ) : (
                    <ResponseDataView value={resp[activeTab]} label={activeTab} />
                )}
            </div>
        </section>
    );
}

function ResponseDataView({ value, label }: { value: unknown; label: string }) {
    if (Array.isArray(value)) {
        return (
            <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))] items-stretch gap-4">
                {value.map((item, i) => (
                    <DataCard key={i} item={item} />
                ))}
                {value.length === 0 && (
                    <p className="text-xs font-normal text-voxel-muted">Empty list.</p>
                )}
            </div>
        );
    }

    if (typeof value === 'object' && value !== null) {
        return <DataCard item={value} />;
    }

    const isLongText = typeof value === 'string' && value.length > 100;

    return (
        <div
            className={`flex flex-col gap-2 rounded-none bg-voxel-trough p-4 ${
                isLongText ? 'col-span-full' : ''
            }`}
        >
            <h5 className="text-sm font-bold uppercase tracking-wider text-voxel-muted">
                {label.replace(/_/g, ' ')}
            </h5>
            <div
                className={`text-xs ${
                    isLongText
                        ? 'font-normal leading-relaxed text-voxel-ink'
                        : 'font-bold text-voxel-ink'
                }`}
            >
                {String(value)}
            </div>
        </div>
    );
}
