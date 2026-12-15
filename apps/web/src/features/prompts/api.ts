import { createServerFn } from '@tanstack/react-start';
import { portfolioSlotForModel } from '~/config/models';
import { fetchLeaderboard } from '~/features/leaderboard/api/fetch-leaderboard';
import { getDbServerClient } from '~/lib/db';
import { modelLabel, resolveTraderTrack, TRADER_TRACKS, type TraderTrack } from './traders';
import type {
    PromptIndexPayload,
    TraderModelRef,
    TraderPromptDetail,
    TraderTrackPrompt,
} from './types';

const TRADER_SELECT =
    'track_id, variant_tag, week_start, week_end, change_description, prompt_content';

interface TraderPromptRow {
    track_id: string | null;
    variant_tag: string | null;
    week_start: string | null;
    week_end: string | null;
    change_description: string | null;
    prompt_content: string | null;
}

export function promptExcerpt(text: string, max = 180): string {
    const collapsed = text.replace(/\s+/g, ' ').trim();
    return collapsed.length > max ? `${collapsed.slice(0, max - 3)}...` : collapsed;
}

/** Model slot -> 30-day return, from the same RPC the leaderboard reads.
 *
 * The leaderboard RPC now keys LLM rows by their version-free portfolio slot while
 * `TRADER_TRACKS` still lists model version ids, so both sides resolve through
 * `portfolioSlotForModel`.
 */
async function readTraderReturns(): Promise<Map<string, number>> {
    const returns = new Map<string, number>();
    try {
        const rows = await fetchLeaderboard(30);
        for (const row of rows) {
            if (typeof row.model_name === 'string' && typeof row.return_pct === 'number') {
                returns.set(
                    portfolioSlotForModel(row.model_name) ?? row.model_name,
                    row.return_pct,
                );
            }
        }
    } catch (error) {
        console.error('[prompts] trader return read failed; showing —', error);
    }
    return returns;
}

function toTraderModels(track: TraderTrack, returns: Map<string, number>): TraderModelRef[] {
    return track.models.map((modelName) => ({
        modelName,
        label: modelLabel(modelName),
        returnPct: returns.get(portfolioSlotForModel(modelName) ?? modelName) ?? null,
    }));
}

/**
 * The benchmark's own model traders, one card per active track.
 */
export async function readTraderPrompts(): Promise<PromptIndexPayload['traders']> {
    try {
        const db = getDbServerClient({ useServiceRole: true });
        const [result, returns] = await Promise.all([
            db
                .from('prompt_experiments')
                .select(TRADER_SELECT)
                .eq('status', 'active')
                .eq('is_backtest', false)
                .eq('prompt_name', 'CORE_ANALYSIS_SYSTEM_PROMPT'),
            readTraderReturns(),
        ]);
        if (result.error) throw result.error;

        const byTrack = new Map<string, TraderPromptRow>();
        for (const row of (result.data ?? []) as TraderPromptRow[]) {
            if (row && typeof row.track_id === 'string') byTrack.set(row.track_id, row);
        }

        const tracks: TraderTrackPrompt[] = TRADER_TRACKS.map((track) => {
            const row = byTrack.get(track.trackId);
            const text = row?.prompt_content?.trim() ?? '';
            return {
                trackId: track.trackId,
                title: track.title,
                models: toTraderModels(track, returns),
                variantTag: row?.variant_tag ?? null,
                weekStart: row?.week_start ?? null,
                weekEnd: row?.week_end ?? null,
                changeDescription: row?.change_description ?? '',
                excerpt: promptExcerpt(text),
                promptChars: text.length,
                hasActivePrompt: text.length > 0,
            };
        });
        return { tracks, unavailable: false };
    } catch (error) {
        console.error('[prompts] trader prompt read failed; degrading', error);
        return { tracks: [], unavailable: true };
    }
}

export async function loadPromptIndex(): Promise<PromptIndexPayload> {
    const traders = await readTraderPrompts();
    return { traders };
}

export const fetchPromptIndexFn = createServerFn({ method: 'GET' }).handler(
    async (): Promise<PromptIndexPayload> => await loadPromptIndex(),
);

export type TraderPromptLoadResult =
    | { status: 'ok'; prompt: TraderPromptDetail }
    | { status: 'missing' }
    | { status: 'unavailable' };

/** One track's full tuned prompt. An unknown slug never reaches the database. */
export async function loadTraderPrompt(trackId: string): Promise<TraderPromptLoadResult> {
    const track = resolveTraderTrack(trackId);
    if (!track) return { status: 'missing' };

    try {
        const db = getDbServerClient({ useServiceRole: true });
        const [result, returns] = await Promise.all([
            db
                .from('prompt_experiments')
                .select(TRADER_SELECT)
                .eq('status', 'active')
                .eq('is_backtest', false)
                .eq('prompt_name', 'CORE_ANALYSIS_SYSTEM_PROMPT')
                .eq('track_id', trackId)
                .maybeSingle(),
            readTraderReturns(),
        ]);
        if (result.error) throw result.error;

        const row = (result.data ?? null) as TraderPromptRow | null;
        const text = row?.prompt_content?.trim() ?? '';
        const prompt: TraderPromptDetail = {
            trackId: track.trackId,
            title: track.title,
            models: toTraderModels(track, returns),
            variantTag: row?.variant_tag ?? null,
            weekStart: row?.week_start ?? null,
            weekEnd: row?.week_end ?? null,
            changeDescription: row?.change_description ?? '',
            excerpt: promptExcerpt(text),
            promptChars: text.length,
            hasActivePrompt: text.length > 0,
            promptText: text,
        };
        return { status: 'ok', prompt };
    } catch (error) {
        console.error('[prompts] trader detail read failed', error);
        return { status: 'unavailable' };
    }
}

export const fetchTraderPromptFn = createServerFn({ method: 'GET' })
    .validator((data: { trackId: string }) => data)
    .handler(
        async ({ data }): Promise<TraderPromptLoadResult> => await loadTraderPrompt(data.trackId),
    );
