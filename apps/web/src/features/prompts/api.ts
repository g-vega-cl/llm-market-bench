import { createServerFn } from '@tanstack/react-start';
import { fetchLeaderboard } from '~/features/leaderboard/api/fetch-leaderboard';
import { getDbServerClient } from '~/lib/db';
import {
    type PromptSourceRow,
    promptExcerpt,
    toPromptDetail,
    toPromptSummary,
} from './prompt-view';
import { modelLabel, resolveTraderTrack, TRADER_TRACKS, type TraderTrack } from './traders';
import type {
    PromptDetail,
    PromptIndexPayload,
    PromptLibrary,
    PromptSummary,
    TopPromptRow,
    TraderModelRef,
    TraderPromptDetail,
    TraderTrackPrompt,
} from './types';

/**
 * Public prompt library reads.
 *
 * One projection over `strategy_recipes` for the library, and one over the
 * materialised `user_bot_leaderboard_stats` for the ranking. Nothing here parses
 * `paper_*` JSONB for a number, and nothing filters a page of rows in JS: both
 * predicates live in the query, so the counts are the population rather than a
 * page size.
 */

const LIST_COLUMNS =
    'id, name, description, cadence, is_template, is_public, is_live, archived_at, graph_json';

/** Hard ceiling on library rows per render; the payload reports when it bites. */
const LIBRARY_LIMIT = 200;

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export interface RankingRow {
    recipe_id: string;
    name?: string | null;
    return_pct: number | null;
    total_trades: number | string | null;
    win_rate: number | null;
    consistency_score: number | null;
}

export function isRecipeId(value: unknown): value is string {
    return typeof value === 'string' && UUID_PATTERN.test(value);
}

function toNumber(value: number | string | null | undefined): number | null {
    if (value === null || value === undefined) return null;
    const numeric = typeof value === 'number' ? value : Number(value);
    return Number.isFinite(numeric) ? numeric : null;
}

export function toTopPromptRow(row: RankingRow, name?: string | null): TopPromptRow | null {
    if (!isRecipeId(row.recipe_id)) return null;
    return {
        recipeId: row.recipe_id,
        name: name || row.name || 'Untitled strategy',
        returnPct: toNumber(row.return_pct),
        consistencyScore: toNumber(row.consistency_score),
        trades: toNumber(row.total_trades) ?? 0,
        winRate: toNumber(row.win_rate),
    };
}

async function readLibrary(): Promise<{ library: PromptLibrary; truncated: boolean }> {
    const db = getDbServerClient({ useServiceRole: true });
    const { data, error, count } = await db
        .from('strategy_recipes')
        .select(LIST_COLUMNS, { count: 'exact' })
        .or('is_template.eq.true,is_public.eq.true')
        .is('archived_at', null)
        .order('is_template', { ascending: false })
        .order('updated_at', { ascending: false })
        .limit(LIBRARY_LIMIT);

    if (error) {
        throw new Error(`Prompt library read failed: ${error.code}: ${error.message}`);
    }

    const templates: PromptSummary[] = [];
    const bots: PromptSummary[] = [];
    for (const row of (data ?? []) as PromptSourceRow[]) {
        const summary = toPromptSummary(row);
        if (!summary) continue;
        if (summary.isTemplate) templates.push(summary);
        else bots.push(summary);
    }
    const listed = templates.length + bots.length;
    return {
        library: { templates, bots, listed, total: typeof count === 'number' ? count : listed },
        truncated: typeof count === 'number' && count > (data ?? []).length,
    };
}

/**
 * The strip reads the per-window stats table, not the leaderboard page RPC.
 *
 * `has_activity` is the stored "this bot actually traded" flag (closed fills,
 * open positions, active return days or a moved equity curve). `total_trades`
 * counts closed exits only, so a bot that bought and still holds would be
 * dropped by a trades filter; and the RPC's `is_podium` is pinned to the
 * composite-score top three, so it cannot answer a return-sorted question.
 */
async function readTopPrompts(): Promise<PromptIndexPayload['top']> {
    const empty = {
        rows: [],
        windowDays: 30,
        eligibleCount: 0,
        eligibleKnown: false,
        unavailable: true,
    };
    try {
        const db = getDbServerClient({ useServiceRole: true });
        const { data, error, count } = await db
            .from('user_bot_leaderboard_stats')
            .select(
                'recipe_id, return_pct, total_trades, win_rate, consistency_score, strategy_recipes!inner(name, is_public, is_template, archived_at)',
                { count: 'exact' },
            )
            .eq('time_window_days', 30)
            .eq('has_activity', true)
            .eq('strategy_recipes.is_public', true)
            .eq('strategy_recipes.is_template', false)
            .is('strategy_recipes.archived_at', null)
            .order('return_pct', { ascending: false })
            // Deterministic places: return_pct alone lets #1 and #2 swap between
            // server renders when two bots tie.
            .order('recipe_id', { ascending: true })
            .limit(3);

        if (error) throw error;

        const rows = (
            (data ?? []) as (RankingRow & {
                strategy_recipes?: { name?: string | null } | null;
            })[]
        )
            .map((row) => toTopPromptRow(row, row.strategy_recipes?.name ?? null))
            .filter((row): row is TopPromptRow => row !== null);

        return {
            rows,
            windowDays: 30,
            eligibleCount: typeof count === 'number' ? count : rows.length,
            eligibleKnown: typeof count === 'number',
            unavailable: false,
        };
    } catch (error) {
        console.error('[prompts] ranking read failed; degrading', error);
        return empty;
    }
}

export async function loadPromptIndex(): Promise<PromptIndexPayload> {
    const [library, top, traders] = await Promise.all([
        readLibrary().catch((error: unknown) => {
            console.error('[prompts] library read failed; degrading', error);
            return null;
        }),
        readTopPrompts(),
        readTraderPrompts(),
    ]);
    return {
        library: library?.library ?? { templates: [], bots: [], listed: 0, total: 0 },
        libraryTruncated: library?.truncated ?? false,
        libraryUnavailable: library === null,
        top,
        traders,
    };
}

/**
 * Three outcomes, because "missing" and "the database is down" deserve different
 * pages: collapsing a failed read into "this bot is private" states a false cause.
 */
export type PromptLoadResult =
    | { status: 'ok'; prompt: PromptDetail }
    | { status: 'missing' }
    | { status: 'unavailable' };

export async function loadPromptDetail(recipeId: string): Promise<PromptLoadResult> {
    // A non-UUID segment (a retired slug, `/prompts/system`, a crawler guess)
    // never reaches a uuid column; PostgREST would answer 22P02 and the route
    // would 500 on a public URL.
    if (!isRecipeId(recipeId)) return { status: 'missing' };

    const db = getDbServerClient({ useServiceRole: true });
    const { data: row, error } = await db
        .from('strategy_recipes')
        .select(LIST_COLUMNS)
        .eq('id', recipeId)
        .maybeSingle();

    if (error) {
        console.error('[prompts] detail read failed', error);
        return { status: 'unavailable' };
    }
    if (!row) return { status: 'missing' };
    const recipe = row as PromptSourceRow;
    const isReadable = Boolean(recipe.is_public) || Boolean(recipe.is_template);
    if (!isReadable || recipe.archived_at) return { status: 'missing' };
    const prompt = toPromptDetail(recipe);
    return prompt ? { status: 'ok', prompt } : { status: 'missing' };
}

export const fetchPromptIndexFn = createServerFn({ method: 'GET' }).handler(
    async (): Promise<PromptIndexPayload> => await loadPromptIndex(),
);

export const fetchPromptDetailFn = createServerFn({ method: 'GET' })
    .validator((data: { recipeId: string }) => data)
    .handler(async ({ data }): Promise<PromptLoadResult> => await loadPromptDetail(data.recipeId));

/** A `prompt_experiments` row, projected to the fields a trader card needs. */
interface TraderPromptRow {
    track_id: string;
    variant_tag: string | null;
    week_start: string | null;
    week_end: string | null;
    change_description: string | null;
    prompt_content: string | null;
}

const TRADER_SELECT =
    'track_id, variant_tag, week_start, week_end, change_description, prompt_content';

/** Model → 30-day return, from the same RPC the leaderboard reads. */
async function readTraderReturns(): Promise<Map<string, number>> {
    const returns = new Map<string, number>();
    try {
        const rows = await fetchLeaderboard(30);
        for (const row of rows) {
            if (typeof row.model_name === 'string' && typeof row.return_pct === 'number') {
                returns.set(row.model_name, row.return_pct);
            }
        }
    } catch (error) {
        // Returns are auxiliary: a failed read shows "—" rather than sinking the
        // whole trader section.
        console.error('[prompts] trader return read failed; showing —', error);
    }
    return returns;
}

function toTraderModels(track: TraderTrack, returns: Map<string, number>): TraderModelRef[] {
    return track.models.map((modelName) => ({
        modelName,
        label: modelLabel(modelName),
        returnPct: returns.get(modelName) ?? null,
    }));
}

/**
 * The benchmark's own model traders, one card per active track.
 *
 * Reads the live (`status = active`, `is_backtest = false`) prompt per track and
 * the 30-day leaderboard return per model. A track with no active row is still
 * listed, flagged `hasActivePrompt: false`, so a quiet track reads as quiet
 * rather than missing.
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

/** Same three outcomes as the bot detail: ok, missing, unavailable. */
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
