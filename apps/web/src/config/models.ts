export const MODELS = {
    OPENAI: 'gpt-6-luna',
    ANTHROPIC: 'claude-haiku-5-5',
    GEMINI: 'gemini-3.5-flash-lite',
    DEEPSEEK: 'deepseek-flash',
    MINIMAX: 'MiniMax-M3.1-Flash',
} as const;

/**
 * Version-free portfolio owner slot -> current model version id. Mirrors
 * PORTFOLIO_MODELS in packages/config/models.json (engine + web).
 */
export const PORTFOLIO_MODELS = {
    'claude-haiku': 'claude-haiku-5-5',
    'gpt-luna': 'gpt-6-luna',
    'gemini-flash-lite': 'gemini-3.5-flash-lite',
    'deepseek-flash': 'deepseek-flash',
    'minimax-flash': 'MiniMax-M3.1-Flash',
} as const;

export type PortfolioSlot = keyof typeof PORTFOLIO_MODELS;

/**
 * Canonical model-owner key: drop a provider namespace (`google/`), lowercase, and
 * collapse spaces/underscores/dashes so `google/gemini-3.5-flash-lite`,
 * `MiniMax-M3.1-Flash` and `minimax_m3.1_flash` compare consistently.
 */
export function normalizeModelOwnerId(ownerId: string | null | undefined): string {
    if (!ownerId) return '';
    return ownerId
        .trim()
        .toLowerCase()
        .replace(/^.*\//, '')
        .replace(/[\s_-]+/g, '-')
        .replace(/^-+|-+$/g, '');
}

const LLM_OWNER_KEYS = new Set(
    Object.keys(PORTFOLIO_MODELS).map((slot) => normalizeModelOwnerId(slot)),
);

/** True only for the five active, version-free LLM portfolio slot ids (namespace- and case-insensitive). */
export function isLlmOwnerId(ownerId: string | null | undefined): boolean {
    const normalized = normalizeModelOwnerId(ownerId);
    return normalized !== '' && LLM_OWNER_KEYS.has(normalized);
}

/**
 * Resolve either a portfolio slot or a model version id to its family slot.
 * Returns undefined for ids that are not one of the five LLM families.
 */
export function portfolioSlotForModel(
    ownerId: string | null | undefined,
): PortfolioSlot | undefined {
    const normalized = normalizeModelOwnerId(ownerId);
    if (!normalized) return undefined;
    for (const [slot, model] of Object.entries(PORTFOLIO_MODELS) as [PortfolioSlot, string][]) {
        if (
            normalizeModelOwnerId(slot) === normalized ||
            normalizeModelOwnerId(model) === normalized
        ) {
            return slot;
        }
    }
    return undefined;
}

/** Current model version id mapped to a portfolio slot (accepts a slot or a version id). */
export function modelForPortfolioSlot(ownerId: string | null | undefined): string | undefined {
    const slot = portfolioSlotForModel(ownerId);
    return slot ? PORTFOLIO_MODELS[slot] : undefined;
}
