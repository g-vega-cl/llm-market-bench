import { Badge } from '@llm-market-bench/ui-design-system';
import { splitPromptSections } from '../../autoresearch/utils/promptSections';

export interface SegmentedPromptInspectorProps {
    promptContent: string;
}

export function SegmentedPromptInspector({ promptContent }: SegmentedPromptInspectorProps) {
    const { header, mutable, footer, isSplit } = splitPromptSections(promptContent);

    if (!isSplit) {
        return (
            <div className="p-6 bg-surface text-ink rounded flex flex-col gap-3 min-w-0">
                <div className="text-sm font-bold uppercase tracking-wider text-muted">
                    The Predictor Prompt
                </div>
                <pre className="whitespace-pre-wrap break-words font-mono text-xs max-h-96 overflow-y-auto m-0">
                    {promptContent}
                </pre>
            </div>
        );
    }

    return (
        <div className="flex flex-col gap-6 min-w-0">
            {header && (
                <div className="flex flex-col gap-2 min-w-0">
                    <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2">
                            <span className="text-sm font-bold text-ink">
                                1. Trader Identity & Market Context
                            </span>
                            <span className="text-xs font-normal text-muted font-mono">
                                (Header)
                            </span>
                        </div>
                        <Badge variant="soft" colorScheme="warning" className="uppercase">
                            Frozen / System Managed
                        </Badge>
                    </div>
                    <p className="text-xs font-normal text-muted m-0">
                        Unchangeable system framing (trader identity and the market context provided
                        to the model). Autoresearch cannot edit this.
                    </p>
                    <pre className="p-4 bg-stone text-muted rounded overflow-x-auto text-xs font-mono leading-relaxed border border-amber/20 max-h-[250px] overflow-y-auto whitespace-pre-wrap break-words m-0">
                        {header}
                    </pre>
                </div>
            )}

            <div className="flex flex-col gap-2 min-w-0">
                <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                        <span className="text-sm font-bold text-ink">
                            2. Intraday Trading Strategy & Analysis Rules
                        </span>
                        <span className="text-xs font-normal text-success font-mono">
                            (Evolved Target)
                        </span>
                    </div>
                    <Badge variant="soft" colorScheme="success" className="uppercase">
                        Mutable / Evolved by Autoresearch
                    </Badge>
                </div>
                <p className="text-xs font-normal text-muted m-0">
                    Analytical heuristics, technical levels, and catalyst transmission rules. This
                    section is iteratively tested and optimized by daily autoresearch.
                </p>
                <pre className="p-4 bg-ground text-ink rounded overflow-x-auto text-xs font-mono leading-relaxed border border-pine/30 ring-1 ring-pine/20 max-h-[400px] overflow-y-auto whitespace-pre-wrap break-words m-0">
                    {mutable}
                </pre>
            </div>

            {footer && (
                <div className="flex flex-col gap-2 min-w-0">
                    <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2">
                            <span className="text-sm font-bold text-ink">
                                3. Risk Rules & Output JSON Schema
                            </span>
                            <span className="text-xs font-normal text-muted font-mono">
                                (Footer)
                            </span>
                        </div>
                        <Badge variant="soft" colorScheme="warning" className="uppercase">
                            Frozen / System Managed
                        </Badge>
                    </div>
                    <p className="text-xs font-normal text-muted m-0">
                        Mandatory structured JSON output schema and format constraints. Autoresearch
                        cannot edit this.
                    </p>
                    <pre className="p-4 bg-stone text-muted rounded overflow-x-auto text-xs font-mono leading-relaxed border border-amber/20 max-h-[250px] overflow-y-auto whitespace-pre-wrap break-words m-0">
                        {footer}
                    </pre>
                </div>
            )}
        </div>
    );
}
