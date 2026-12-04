/**
 * Shared shapes for the public prompt library.
 *
 * The library is a read-only projection over `strategy_recipes.graph_json`:
 * every row that is public or a starter template has one assembled prompt, and
 * the index never needs the run history behind it.
 */

export interface PromptBlockSummary {
    type: string;
    label: string;
}

export interface PromptSummary {
    recipeId: string;
    name: string;
    description: string;
    isTemplate: boolean;
    /** First 180 characters of the template, collapsed; the index never ships the whole prompt. */
    excerpt: string;
    promptChars: number;
    blocks: PromptBlockSummary[];
}

export interface PromptDetail extends PromptSummary {
    /** The full template, sent only by the detail read. */
    promptText: string;
    cadence: string;
    isLive: boolean;
}

export interface PromptLibrary {
    templates: PromptSummary[];
    bots: PromptSummary[];
    /** How many prompts this payload carries, after unusable rows are dropped. */
    listed: number;
    /** Matching rows in the database, so a capped payload can say so. */
    total: number;
}

export interface TopPromptRow {
    recipeId: string;
    name: string;
    returnPct: number | null;
    /** Laplace-smoothed up-day rate, materialised by the runner. */
    consistencyScore: number | null;
    trades: number;
    winRate: number | null;
}

export interface PromptIndexPayload {
    library: PromptLibrary;
    /** The library read failed, so the empty lists mean unknown, not none. */
    libraryUnavailable: boolean;
    /** The library hit its row ceiling, so the lists are the first N. */
    libraryTruncated: boolean;
    top: {
        rows: TopPromptRow[];
        windowDays: number;
        /** Bots with activity inside the window, before the top three. */
        eligibleCount: number;
        /** False when the count query failed, so "of N" is withheld. */
        eligibleKnown: boolean;
        /** Read failed, so the strip states nothing rather than guessing. */
        unavailable: boolean;
    };
    /** The benchmark's own model traders, one entry per active track. */
    traders: {
        tracks: TraderTrackPrompt[];
        /** The trader-prompt read failed, so an empty list means unknown, not none. */
        unavailable: boolean;
    };
}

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

export const BLOCK_LABELS: Record<string, string> = {
    prompt: 'Strategy',
    news: 'News feed',
    memories: 'Memories',
    technicals: 'Technicals',
    output_format: 'Output format',
};
