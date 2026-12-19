interface FormattedContentProps {
    content: unknown;
}

/** Derive a stable key from part content — deterministic, no index dependency. */
function partKey(part: unknown): string {
    const str = JSON.stringify(part);
    let hash = 0;
    for (let i = 0; i < str.length; i++) {
        const ch = str.charCodeAt(i);
        hash = (hash << 5) - hash + ch;
        hash |= 0;
    }
    return String(hash);
}

export function FormattedContent({ content }: FormattedContentProps) {
    if (typeof content === 'string') {
        try {
            if (content.trim().startsWith('{') || content.trim().startsWith('[')) {
                const parsed = JSON.parse(content);
                return (
                    <pre className="whitespace-pre-wrap break-all font-mono text-xs font-normal leading-relaxed">
                        {JSON.stringify(parsed, null, 2)}
                    </pre>
                );
            }
        } catch (_e) {
            // not JSON
        }
        return <>{content}</>;
    }

    if (Array.isArray(content)) {
        return (
            <div className="flex flex-col gap-3">
                {content.map((part) => (
                    <div
                        key={partKey(part)}
                        className="flex flex-col gap-2 border-l-2 border-voxel-bevel-hi pl-3 py-1"
                    >
                        {part.text && (
                            <p className="whitespace-pre-wrap break-words text-xs font-normal text-voxel-ink">
                                {part.text}
                            </p>
                        )}
                        {part.thought && (
                            <div className="flex flex-col gap-1 rounded-none border-l-2 border-accent bg-voxel-surface p-3">
                                <span className="text-sm font-bold uppercase tracking-wider text-accent">
                                    Internal Thought
                                </span>
                                <p className="break-words text-xs font-normal text-voxel-ink">
                                    {part.thought}
                                </p>
                            </div>
                        )}
                        {part.function_call && (
                            <div className="flex flex-col gap-1 rounded-none border-l-2 border-info bg-voxel-surface p-3">
                                <span className="text-sm font-bold uppercase tracking-wider text-info">
                                    Tool Call: {part.function_call.name}
                                </span>
                                <pre className="whitespace-pre-wrap break-all font-mono text-xs font-normal text-voxel-ink">
                                    {JSON.stringify(part.function_call.args, null, 2)}
                                </pre>
                            </div>
                        )}
                        {part.function_response && (
                            <div className="flex flex-col gap-1 rounded-none border-l-2 border-success bg-voxel-surface p-3">
                                <span className="text-sm font-bold uppercase tracking-wider text-success">
                                    Tool Response: {part.function_response.name}
                                </span>
                                <pre className="whitespace-pre-wrap break-all font-mono text-xs font-normal text-voxel-ink">
                                    {JSON.stringify(part.function_response.response, null, 2)}
                                </pre>
                            </div>
                        )}
                        {!part.text &&
                            !part.thought &&
                            !part.function_call &&
                            !part.function_response && (
                                <pre className="whitespace-pre-wrap break-all font-mono text-xs font-normal">
                                    {JSON.stringify(part, null, 2)}
                                </pre>
                            )}
                    </div>
                ))}
            </div>
        );
    }

    return (
        <pre className="whitespace-pre-wrap break-all font-mono text-xs font-normal leading-relaxed">
            {JSON.stringify(content, null, 2)}
        </pre>
    );
}
