import modelsJson from '../../../../../packages/config/models.json';

/**
 * The benchmark's own model traders, grouped by autoresearch track.
 *
 * A track is the unit the tuned prompt is stored under (`prompt_experiments`),
 * and `AUTORESEARCH_TRACKS` in `models.json` is the single source of truth for
 * which models run on which track. This module only adds display order and the
 * vendor labels a reader recognises; raw model ids never render.
 */

const AUTORESEARCH_TRACKS =
    (modelsJson as { AUTORESEARCH_TRACKS?: Record<string, string[]> }).AUTORESEARCH_TRACKS ?? {};

/** Display order: the order the traders are introduced on the page. */
const TRACK_ORDER = ['track_openai', 'track_claude', 'track_default'];

const TRACK_TITLES: Record<string, string> = {
    track_openai: 'GPT Luna',
    track_claude: 'Claude Haiku + DeepSeek',
    track_default: 'MiniMax + Gemini',
};

const MODEL_LABELS: Record<string, string> = {
    'gpt-6-luna': 'GPT Luna',
    'claude-haiku-5-5': 'Claude Haiku',
    'deepseek-flash': 'DeepSeek',
    'MiniMax-M3.1-Flash': 'MiniMax',
    'gemini-3.5-flash-lite': 'Gemini',
};

export interface TraderTrack {
    trackId: string;
    title: string;
    /** Raw model ids, resolved to labels at render time. */
    models: string[];
}

export const TRADER_TRACKS: TraderTrack[] = TRACK_ORDER.filter((trackId) =>
    Array.isArray(AUTORESEARCH_TRACKS[trackId]),
).map((trackId) => ({
    trackId,
    title: TRACK_TITLES[trackId] ?? trackId,
    models: AUTORESEARCH_TRACKS[trackId] ?? [],
}));

export function modelLabel(modelName: string): string {
    return MODEL_LABELS[modelName] ?? modelName;
}

export function resolveTraderTrack(trackId: string): TraderTrack | null {
    return TRADER_TRACKS.find((track) => track.trackId === trackId) ?? null;
}
