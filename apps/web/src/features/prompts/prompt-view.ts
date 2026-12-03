import { buildStagePromptPreview } from '~/features/recipes/prompt-builder';
import type { PushStrategy } from '~/features/recipes/types';
import {
    BLOCK_LABELS,
    type PromptBlockSummary,
    type PromptDetail,
    type PromptSummary,
} from './types';

/**
 * Pure projections from a stored recipe row to a renderable prompt.
 *
 * Kept free of server imports so the same mapping can be unit-tested and so a
 * route loader never drags a database client into the client bundle.
 */

export interface PromptSourceRow {
    id: string;
    name: string | null;
    description: string | null;
    cadence: string | null;
    is_template: boolean | null;
    is_public: boolean | null;
    is_live: boolean | null;
    archived_at: string | null;
    graph_json: PushStrategy | null;
}

function firstStage(row: PromptSourceRow): PushStrategy['stages'][number] | null {
    const graph = row.graph_json;
    if (!graph || !Array.isArray(graph.stages) || graph.stages.length !== 1) return null;
    return graph.stages[0] ?? null;
}

export function blocksOf(stage: PushStrategy['stages'][number]): PromptBlockSummary[] {
    const seen = new Set<string>();
    const blocks: PromptBlockSummary[] = [];
    for (const block of stage.blocks) {
        if (seen.has(block.type)) continue;
        seen.add(block.type);
        blocks.push({ type: block.type, label: BLOCK_LABELS[block.type] ?? block.type });
    }
    return blocks;
}

export function promptExcerpt(text: string, max = 180): string {
    const collapsed = text.replace(/\s+/g, ' ').trim();
    return collapsed.length > max ? `${collapsed.slice(0, max - 3)}...` : collapsed;
}

export function toPromptSummary(row: PromptSourceRow): PromptSummary | null {
    const stage = firstStage(row);
    if (!stage) return null;
    // A graph with no strategy block still renders the immutable output-format
    // footer, so an empty recipe would otherwise be listed as "a prompt".
    const hasStrategy = stage.blocks.some(
        (block) => block.type === 'prompt' && block.text.trim().length > 0,
    );
    if (!hasStrategy) return null;
    const promptText = buildStagePromptPreview(stage).trim();
    if (!promptText) return null;
    return {
        recipeId: row.id,
        name: row.name || 'Untitled strategy',
        description: row.description ?? '',
        isTemplate: Boolean(row.is_template),
        excerpt: promptExcerpt(promptText),
        promptChars: promptText.length,
        blocks: blocksOf(stage),
    };
}

export function toPromptDetail(row: PromptSourceRow): PromptDetail | null {
    const stage = firstStage(row);
    const summary = toPromptSummary(row);
    if (!stage || !summary) return null;
    return {
        ...summary,
        promptText: buildStagePromptPreview(stage).trim(),
        cadence: row.cadence ?? '3h',
        isLive: Boolean(row.is_live),
    };
}
