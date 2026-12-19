import { Badge, Button } from '@llm-market-bench/ui-design-system';
import * as React from 'react';
import { FormattedContent } from './FormattedContent';

interface PromptMessage {
    role: string;
    content?: string;
    // biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
    parts?: any[]; // Parts can be complex and model-specific
    // biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
    [key: string]: any;
}

export function HumanFriendlyPrompt({
    prompt: rawPrompt,
}: {
    // biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
    prompt: PromptMessage[] | Record<string, any>;
}) {
    const prompt = Array.isArray(rawPrompt) ? (rawPrompt as PromptMessage[]) : [];
    const roles = ['ALL', ...new Set(prompt?.map((m) => m.role) || [])];
    const [activeRole, setActiveRole] = React.useState('ALL');

    const filteredMessages =
        activeRole === 'ALL' ? prompt : prompt?.filter((m) => m.role === activeRole);

    const shouldShowTabs = (prompt?.length || 0) > 3;

    return (
        <section className="flex min-w-0 flex-col gap-4">
            <div className="flex flex-wrap items-center justify-between gap-4">
                <div className="flex min-w-0 flex-1 items-center gap-3">
                    <h4 className="whitespace-nowrap text-sm font-bold uppercase tracking-wider text-voxel-muted">
                        Cognitive Flow
                    </h4>
                    <div className="h-px flex-1 bg-voxel-bevel-hi" />
                </div>
                {shouldShowTabs && (
                    <div className="flex gap-1 overflow-x-auto rounded-none bg-voxel-trough p-1">
                        {roles.map((role) => (
                            <Button
                                key={role}
                                size="sm"
                                variant={activeRole === role ? 'solid' : 'outline'}
                                colorScheme={activeRole === role ? 'accent' : 'neutral'}
                                onClick={() => setActiveRole(role)}
                            >
                                {role}
                            </Button>
                        ))}
                    </div>
                )}
            </div>

            <div className="flex flex-col gap-3">
                {filteredMessages?.map((msg, idx) => {
                    const isSystem = msg.role === 'system';
                    const isAssistant = msg.role === 'assistant' || msg.role === 'model';
                    const isTool =
                        msg.role === 'tool' ||
                        msg.parts?.some(
                            (p: { function_response?: unknown; [key: string]: unknown }) =>
                                p.function_response,
                        );

                    const toneClass = isAssistant
                        ? 'border-l-2 border-accent bg-voxel-trough'
                        : isTool
                          ? 'border-l-2 border-success bg-voxel-trough'
                          : isSystem
                            ? 'border-l-2 border-voxel-bevel-hi bg-voxel-trough'
                            : 'border-l-2 border-info bg-voxel-elevated';

                    return (
                        <div
                            key={`${msg.role}-${idx}`}
                            className={`flex min-w-0 flex-col gap-2 rounded-none p-4 ${toneClass}`}
                        >
                            <div className="flex items-center gap-2">
                                <Badge
                                    size="xs"
                                    variant={isSystem ? 'soft' : 'solid'}
                                    colorScheme={
                                        isAssistant ? 'accent' : isTool ? 'success' : 'neutral'
                                    }
                                >
                                    {msg.role}
                                </Badge>
                            </div>
                            <div className="overflow-x-hidden whitespace-pre-wrap break-words font-mono text-xs font-normal leading-relaxed text-voxel-ink">
                                <FormattedContent content={msg.content || msg.parts || msg} />
                            </div>
                        </div>
                    );
                })}
            </div>
        </section>
    );
}
