/**
 * Shared shapes for the public prompt library (benchmark system prompts and AI trader tracks).
 */

export interface TraderModelRef {
    /** Raw model id, resolved to a vendor label at render time. */
    modelName: string;
    label: string;
    /** 30-day return from the leaderboard, or null when the model has no row. */
    returnPct: number | null;
}

export interface TraderTrackPrompt {
    trackId: string;
    title: string;
    models: TraderModelRef[];
    variantTag: string | null;
    weekStart: string | null;
    weekEnd: string | null;
    changeDescription: string;
    /** First 180 characters of the tuned prompt; the index never ships the whole text. */
    excerpt: string;
    promptChars: number;
    /** False when the track has no active non-backtest prompt row. */
    hasActivePrompt: boolean;
}

export interface TraderPromptDetail extends TraderTrackPrompt {
    /** The full tuned prompt, sent only by the detail read. */
    promptText: string;
}

export interface PromptIndexPayload {
    /** The benchmark's own model traders, one entry per active track. */
    traders: {
        tracks: TraderTrackPrompt[];
        /** The trader-prompt read failed, so an empty list means unknown, not none. */
        unavailable: boolean;
    };
}

export interface PromptCatalogSection {
    label: string;
    text: string;
}

export interface PromptCatalogEntry {
    slug: string;
    title: string;
    domain: string;
    summary: string;
    source: string;
    /** `core.config` slot names, resolved to vendor labels at render time. */
    modelSlots: string[];
    /** What the engine composes on top of these constants at run time. */
    runtimeNote: string;
    sections: PromptCatalogSection[];
    charCount: number;
}
