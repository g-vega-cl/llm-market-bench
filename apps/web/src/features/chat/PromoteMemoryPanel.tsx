import { Badge, Button, Input, Label } from '@llm-market-bench/ui-design-system';
import type React from 'react';
import { useEffect, useState } from 'react';
import type { ChatMemory, DistillMemoryResult, SaveChatMemoryRequest } from './chat-types';

export interface PromoteMemoryPanelProps {
    isOpen: boolean;
    onClose: () => void;
    userQuery: string;
    assistantResponse: string;
    initialData: DistillMemoryResult;
    onSave: (payload: SaveChatMemoryRequest) => Promise<ChatMemory>;
    onRedistill: (instruction: string) => Promise<DistillMemoryResult>;
    onSavedSuccess: (memory: ChatMemory) => void;
}

/**
 * In-flow confirmation panel for promoting an assistant reply into private memory.
 * Renders inline beneath the reply instead of using a blocking overlay modal.
 */
export function PromoteMemoryPanel({
    isOpen,
    onClose,
    userQuery,
    assistantResponse: _assistantResponse,
    initialData,
    onSave,
    onRedistill,
    onSavedSuccess,
}: PromoteMemoryPanelProps) {
    const [ticker, setTicker] = useState(initialData.ticker || '');
    const [thesis, setThesis] = useState(initialData.thesis || '');
    const [importanceScore, setImportanceScore] = useState<number>(
        initialData.importance_score || 7,
    );
    const [tags, setTags] = useState<string[]>(initialData.tags || []);
    const [tagInput, setTagInput] = useState('');
    const [customInstruction, setCustomInstruction] = useState('');
    const [isSaving, setIsSaving] = useState(false);
    const [isRedistilling, setIsRedistilling] = useState(false);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        setTicker(initialData.ticker || '');
        setThesis(initialData.thesis || '');
        setImportanceScore(initialData.importance_score || 7);
        setTags(initialData.tags || []);
        setError(null);
    }, [initialData]);

    if (!isOpen) return null;

    const handleAddTag = (e: React.KeyboardEvent | React.MouseEvent) => {
        if ('key' in e && e.key !== 'Enter') return;
        e.preventDefault();
        const trimmed = tagInput.trim().toLowerCase();
        if (trimmed && !tags.includes(trimmed)) {
            setTags([...tags, trimmed]);
            setTagInput('');
        }
    };

    const handleRemoveTag = (tagToRemove: string) => {
        setTags(tags.filter((t) => t !== tagToRemove));
    };

    const applyDistilledUpdate = (updated: DistillMemoryResult) => {
        if (updated.ticker) setTicker(updated.ticker);
        if (updated.thesis) setThesis(updated.thesis);
        if (updated.importance_score) setImportanceScore(updated.importance_score);
        if (updated.tags && updated.tags.length > 0) setTags(updated.tags);
    };

    const handleRedistill = async () => {
        if (!customInstruction.trim() || isRedistilling) return;
        setIsRedistilling(true);
        setError(null);
        try {
            const updated = await onRedistill(customInstruction.trim());
            applyDistilledUpdate(updated);
            setCustomInstruction('');
        } catch (err) {
            const msg = err instanceof Error ? err.message : 'Failed to re-distill memory';
            setError(msg);
        } finally {
            setIsRedistilling(false);
        }
    };

    const handleSave = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!thesis.trim() || isSaving) return;

        setIsSaving(true);
        setError(null);
        try {
            const saved = await onSave({
                ticker: ticker.trim() ? ticker.trim().toUpperCase() : undefined,
                thesis: thesis.trim(),
                tags,
                importance_score: Math.min(10, Math.max(1, importanceScore)),
                sourceQuery: userQuery,
            });
            onSavedSuccess(saved);
            onClose();
        } catch (err) {
            const msg = err instanceof Error ? err.message : 'Failed to save memory';
            setError(msg);
        } finally {
            setIsSaving(false);
        }
    };

    return (
        <section
            aria-label="Promote Insight to Private Memory"
            className="flex w-full max-w-[90%] flex-col gap-4 rounded-none border-l-2 border-accent bg-voxel-trough p-4"
        >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-voxel-bevel-hi pb-3">
                <div className="flex min-w-0 flex-col gap-1">
                    <h3 className="text-sm font-bold text-voxel-ink">
                        Promote Insight to Private Memory
                    </h3>
                    <p className="text-xs font-normal text-voxel-muted">
                        Saved strictly to your personal research vault.
                    </p>
                </div>
                <Button
                    type="button"
                    variant="outline"
                    colorScheme="neutral"
                    size="sm"
                    onClick={onClose}
                >
                    Cancel
                </Button>
            </div>

            {error && (
                <div
                    role="alert"
                    className="rounded-none border-l-2 border-danger bg-voxel-surface p-2.5 text-xs font-normal text-danger"
                >
                    {error}
                </div>
            )}

            <form onSubmit={handleSave} className="flex flex-col gap-4">
                <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,12rem),1fr))] items-stretch gap-3">
                    <div className="flex flex-col gap-1.5">
                        <Label htmlFor="promote-ticker">Stock Ticker (Optional)</Label>
                        <Input
                            id="promote-ticker"
                            type="text"
                            value={ticker}
                            onChange={(e) => setTicker(e.target.value.toUpperCase())}
                            placeholder="e.g. NVO, NVDA"
                        />
                    </div>

                    <div className="flex flex-col gap-1.5">
                        <Label htmlFor="promote-score">Importance Score (1-10)</Label>
                        <Input
                            id="promote-score"
                            type="number"
                            min={1}
                            max={10}
                            value={importanceScore}
                            onChange={(e) => setImportanceScore(Number(e.target.value))}
                        />
                    </div>
                </div>

                <div className="flex flex-col gap-1.5">
                    <Label htmlFor="promote-thesis">Distilled Market Thesis</Label>
                    <textarea
                        id="promote-thesis"
                        rows={4}
                        value={thesis}
                        onChange={(e) => setThesis(e.target.value)}
                        required
                        placeholder="State the core catalyst, mechanism, and actionable conclusion..."
                        className="h-24 w-full resize-none overflow-y-auto rounded-none border border-voxel-bevel-hi bg-voxel-surface p-3 text-xs font-normal leading-relaxed text-voxel-ink placeholder:text-voxel-muted outline-none transition-colors focus:border-accent"
                    />
                </div>

                <div className="flex flex-col gap-1.5">
                    <Label htmlFor="promote-tag-input">Topic Tags</Label>
                    {tags.length > 0 && (
                        <div className="flex flex-wrap gap-2">
                            {tags.map((tag) => (
                                <div key={tag} className="flex items-center gap-1">
                                    <Badge variant="soft" size="sm" colorScheme="accent">
                                        {tag}
                                    </Badge>
                                    <Button
                                        type="button"
                                        variant="outline"
                                        colorScheme="danger"
                                        size="sm"
                                        aria-label={`Remove tag ${tag}`}
                                        onClick={() => handleRemoveTag(tag)}
                                    >
                                        ×
                                    </Button>
                                </div>
                            ))}
                        </div>
                    )}
                    <div className="flex flex-wrap gap-2">
                        <div className="flex-1 basis-44 min-w-0">
                            <Input
                                id="promote-tag-input"
                                type="text"
                                value={tagInput}
                                onChange={(e) => setTagInput(e.target.value)}
                                onKeyDown={handleAddTag}
                                placeholder="Add a tag..."
                            />
                        </div>
                        <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            colorScheme="neutral"
                            onClick={handleAddTag}
                        >
                            Add
                        </Button>
                    </div>
                </div>

                <div className="flex flex-col gap-1.5 border-t border-voxel-bevel-hi pt-3">
                    <Label htmlFor="promote-refine">Refinement Instruction (Optional)</Label>
                    <div className="flex flex-wrap gap-2">
                        <div className="flex-1 basis-52 min-w-0">
                            <Input
                                id="promote-refine"
                                type="text"
                                value={customInstruction}
                                onChange={(e) => setCustomInstruction(e.target.value)}
                                placeholder="e.g. Focus on supply bottleneck timing..."
                            />
                        </div>
                        <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            colorScheme="accent"
                            disabled={!customInstruction.trim() || isRedistilling}
                            isLoading={isRedistilling}
                            onClick={handleRedistill}
                        >
                            {isRedistilling ? 'Distilling...' : 'Re-distill'}
                        </Button>
                    </div>
                </div>

                <div className="flex flex-wrap items-center justify-end gap-2 border-t border-voxel-bevel-hi pt-3">
                    <Button
                        type="submit"
                        variant="solid"
                        size="sm"
                        colorScheme="accent"
                        disabled={!thesis.trim() || isSaving}
                        isLoading={isSaving}
                    >
                        {isSaving ? 'Saving...' : 'Save to My Theses'}
                    </Button>
                </div>
            </form>
        </section>
    );
}
