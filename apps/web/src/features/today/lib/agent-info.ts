/**
 * Agent configuration and helpers for the Today feature.
 *
 * NOTE: This is internal to the Today feature slice.
 * Other features must not import from here.
 */

import { MODELS } from '~/config/models';

export const agentConfig: Record<string, { name: string; color: string; bgColor: string }> = {
    [MODELS.OPENAI]: {
        name: 'OpenAI',
        color: 'text-emerald-500',
        bgColor: 'bg-emerald-500',
    },
    [MODELS.ANTHROPIC]: {
        name: 'Claude',
        color: 'text-accent',
        bgColor: 'bg-amber-600',
    },
    [MODELS.GEMINI]: {
        name: 'Gemini',
        color: 'text-blue-500',
        bgColor: 'bg-blue-500',
    },
    [MODELS.DEEPSEEK]: {
        name: 'DeepSeek',
        color: 'text-purple-500',
        bgColor: 'bg-purple-500',
    },
    [MODELS.MINIMAX]: {
        name: 'MiniMax',
        color: 'text-pink-500',
        bgColor: 'bg-pink-500',
    },
};

export function getAgentInfo(ownerId: string | null | undefined) {
    if (!ownerId) return { name: 'Unknown', color: 'text-voxel-muted', bgColor: 'bg-zinc-500' };
    const normalized = ownerId.toLowerCase().trim();
    if (!normalized) return { name: 'Unknown', color: 'text-voxel-muted', bgColor: 'bg-zinc-500' };
    // Exact match
    const exact = agentConfig[normalized];
    if (exact) return exact;
    // Fuzzy match: normalized string contains key or vice versa
    for (const [key, config] of Object.entries(agentConfig)) {
        const keyLower = key.toLowerCase();
        if (normalized.includes(keyLower) || keyLower.includes(normalized)) {
            return config;
        }
    }
    // Brand-level fallback for historical or variant model names
    if (normalized.includes('claude') || normalized.includes('haiku')) {
        return agentConfig[MODELS.ANTHROPIC];
    }
    return { name: 'Unknown', color: 'text-voxel-muted', bgColor: 'bg-zinc-500' };
}
