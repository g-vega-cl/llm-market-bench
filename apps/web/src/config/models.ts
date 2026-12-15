export const MODELS = {
    OPENAI: 'gpt-6-luna',
    ANTHROPIC: 'claude-haiku-5-5',
    GEMINI: 'gemini-3.5-flash-lite',
    DEEPSEEK: 'deepseek-flash',
    MINIMAX: 'MiniMax-M3.1-Flash',
} as const;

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

const LLM_OWNER_KEYS = new Set(Object.values(MODELS).map((model) => normalizeModelOwnerId(model)));

/** True only for the five active LLM model owner ids (namespace- and case-insensitive). */
export function isLlmOwnerId(ownerId: string | null | undefined): boolean {
    const normalized = normalizeModelOwnerId(ownerId);
    return normalized !== '' && LLM_OWNER_KEYS.has(normalized);
}
