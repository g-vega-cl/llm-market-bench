import { getDbServerClient } from '~/lib/db';
import type {
    SwarmBookSummary,
    SwarmDashboardPayload,
    SwarmPredictionRow,
    SwarmPredictionSummary,
    SwarmPromptVariantRow,
    SwarmSlotRow,
    SwarmTrustAuditRow,
    SwarmTurnRow,
} from '../types';

const INITIAL_SWARM_EQUITY = 10000;
const SWARM_EXPLORATORY_PROMPT_NAMES = [
    'SWARM_CORE_ANALYSIS_SYSTEM_PROMPT',
    'SWARM_LIVE_INTRADAY_PROMPT',
    'SWARM_PREDICTOR_PROMPT',
];
const LIVE_LANE_SET = new Set(['live_spy', 'live_btc']);
const PREDICTOR_LANE_SET = new Set(['daily_spy', 'daily_tlt', 'daily_picks', 'weekly_sector']);

export function computeActiveStaggerBatch(referenceDate: Date = new Date()): number {
    const utc = new Date(
        Date.UTC(
            referenceDate.getUTCFullYear(),
            referenceDate.getUTCMonth(),
            referenceDate.getUTCDate(),
        ),
    );
    const dayNum = utc.getUTCDay() || 7;
    utc.setUTCDate(utc.getUTCDate() + 4 - dayNum);
    const yearStart = new Date(Date.UTC(utc.getUTCFullYear(), 0, 1));
    const isoWeek = Math.ceil(((utc.getTime() - yearStart.getTime()) / 86400000 + 1) / 7);
    return (isoWeek - 1) % 4;
}

interface PortfolioBalanceRow {
    id: string;
    owner_id: string;
    total_equity: number | null;
    cash_balance: number | null;
}

interface RawPromptRow {
    variant_tag: string;
    prompt_name: string;
    track_id: string;
    status: string;
    experiment_type: string | null;
    prompt_content: string | null;
    change_description: string | null;
    parent_tag: string | null;
    metrics: Record<string, unknown> | null;
    research_output: Record<string, unknown> | null;
    created_at: string;
}

function isMissingRelationError(error: { code?: string; message?: string } | null): boolean {
    if (!error) return false;
    const code = error.code ?? '';
    const msg = (error.message ?? '').toLowerCase();
    return (
        code === 'PGRST205' ||
        code === '42P01' ||
        msg.includes('could not find the table') ||
        msg.includes('does not exist')
    );
}

function toFiniteNumber(value: unknown): number | null {
    if (value === null || value === undefined || value === '') return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
}

function normalizePromptRow(raw: RawPromptRow): SwarmPromptVariantRow {
    const metrics = raw.metrics && typeof raw.metrics === 'object' ? raw.metrics : {};
    const ro =
        raw.research_output && typeof raw.research_output === 'object' ? raw.research_output : {};
    const rawBlocks = Array.isArray(ro.selected_prompt_blocks) ? ro.selected_prompt_blocks : [];
    const blocks = rawBlocks.filter((b): b is string => typeof b === 'string' && b.length > 0);
    const scoreZ = toFiniteNumber(metrics.score_z ?? metrics.score);
    const excessReturnPct = toFiniteNumber(metrics.excess_return_pct);
    const insight = typeof ro.research_insight === 'string' ? ro.research_insight : null;

    return {
        variant_tag: raw.variant_tag,
        prompt_name: raw.prompt_name,
        track_id: raw.track_id,
        status: raw.status,
        experiment_type: raw.experiment_type ?? 'baseline',
        prompt_content: raw.prompt_content ?? '',
        change_description: raw.change_description,
        parent_tag: raw.parent_tag,
        score_z: scoreZ,
        excess_return_pct: excessReturnPct,
        selected_prompt_blocks: blocks,
        research_insight: insight,
        created_at: raw.created_at,
    };
}

function summarizePredictions(rows: SwarmPredictionRow[]): SwarmPredictionSummary | null {
    if (rows.length === 0) return null;
    const settled = rows.filter((r) => r.status === 'settled' && r.is_correct !== null);
    const hitCount = settled.filter((r) => r.is_correct === true).length;
    const briers = settled
        .map((r) => toFiniteNumber(r.brier_score))
        .filter((v): v is number => v !== null);
    const avgBrier =
        briers.length > 0
            ? Number((briers.reduce((acc, v) => acc + v, 0) / briers.length).toFixed(4))
            : null;
    const hitRatePct =
        settled.length > 0 ? Number(((hitCount / settled.length) * 100).toFixed(1)) : null;

    return {
        totalCalls: rows.length,
        settledCount: settled.length,
        hitCount,
        hitRatePct,
        avgBrier,
    };
}

function indexPromptsForSlots(
    slots: SwarmSlotRow[],
    promptRows: SwarmPromptVariantRow[],
): Map<string, { active: SwarmPromptVariantRow | null; history: SwarmPromptVariantRow[] }> {
    const byTrackAndName = new Map<string, SwarmPromptVariantRow[]>();
    for (const row of promptRows) {
        const key = `${row.prompt_name}::${row.track_id}`;
        const list = byTrackAndName.get(key) ?? [];
        list.push(row);
        byTrackAndName.set(key, list);
    }

    const expectedPromptName = (slot: SwarmSlotRow): string => {
        if (slot.role === 'mirror') return 'CORE_ANALYSIS_SYSTEM_PROMPT';
        if (slot.lane === 'live_spy' || slot.lane === 'live_btc') {
            return 'SWARM_LIVE_INTRADAY_PROMPT';
        }
        if (
            slot.lane === 'daily_spy' ||
            slot.lane === 'daily_tlt' ||
            slot.lane === 'daily_picks' ||
            slot.lane === 'weekly_sector'
        ) {
            return 'SWARM_PREDICTOR_PROMPT';
        }
        return 'SWARM_CORE_ANALYSIS_SYSTEM_PROMPT';
    };

    const result = new Map<
        string,
        { active: SwarmPromptVariantRow | null; history: SwarmPromptVariantRow[] }
    >();
    for (const slot of slots) {
        const track = slot.role === 'mirror' ? slot.mirrored_track_id : slot.owner_id;
        if (!track) {
            result.set(slot.owner_id, { active: null, history: [] });
            continue;
        }
        const allRows = byTrackAndName.get(`${expectedPromptName(slot)}::${track}`) ?? [];
        const active =
            (slot.active_variant_tag
                ? allRows.find((r) => r.variant_tag === slot.active_variant_tag)
                : undefined) ??
            allRows.find((r) => r.status === 'active') ??
            allRows[0] ??
            null;
        result.set(slot.owner_id, { active, history: allRows.slice(0, 8) });
    }
    return result;
}

function groupEpochPredictions(
    slots: SwarmSlotRow[],
    predRows: SwarmPredictionRow[],
): Map<string, SwarmPredictionRow[]> {
    const epochByOwner = new Map<string, number>();
    for (const slot of slots) {
        epochByOwner.set(slot.owner_id, slot.epoch_number);
    }
    const predsByOwner = new Map<string, SwarmPredictionRow[]>();
    for (const row of predRows) {
        const slotEpoch = epochByOwner.get(row.owner_id);
        if (slotEpoch !== undefined && row.epoch_number !== slotEpoch) {
            continue;
        }
        const list = predsByOwner.get(row.owner_id) ?? [];
        list.push(row);
        predsByOwner.set(row.owner_id, list);
    }
    return predsByOwner;
}

function assembleSwarmBooks(
    slots: SwarmSlotRow[],
    balanceRows: PortfolioBalanceRow[],
    trustRows: SwarmTrustAuditRow[],
    turnRows: SwarmTurnRow[],
    promptRows: SwarmPromptVariantRow[],
    predRows: SwarmPredictionRow[],
): { books: SwarmBookSummary[]; asOf: string | null } {
    const balanceById = new Map(balanceRows.map((row) => [row.id, row]));
    const trustByOwner = new Map(trustRows.map((row) => [row.owner_id, row]));
    let latestAsOf: string | null = null;
    for (const row of trustRows) {
        if (row.as_of_date && (!latestAsOf || row.as_of_date > latestAsOf)) {
            latestAsOf = row.as_of_date;
        }
    }

    const turnsByOwner = new Map<string, SwarmTurnRow[]>();
    for (const row of turnRows) {
        const list = turnsByOwner.get(row.owner_id) ?? [];
        if (list.length < 5) {
            list.push(row);
            turnsByOwner.set(row.owner_id, list);
        }
    }

    const predsByOwner = groupEpochPredictions(slots, predRows);
    const promptsByOwner = indexPromptsForSlots(slots, promptRows);

    const books: SwarmBookSummary[] = slots.map((slot) => {
        const bal = slot.portfolio_id ? balanceById.get(slot.portfolio_id) : undefined;
        const totalEquity = Number(bal?.total_equity ?? INITIAL_SWARM_EQUITY);
        const cashBalance = Number(bal?.cash_balance ?? INITIAL_SWARM_EQUITY);
        const trust = trustByOwner.get(slot.owner_id) ?? null;
        const returnPct =
            trust !== null
                ? Number(trust.portfolio_return_pct)
                : Number(
                      (((totalEquity - INITIAL_SWARM_EQUITY) / INITIAL_SWARM_EQUITY) * 100).toFixed(
                          2,
                      ),
                  );
        const slotPrompts = promptsByOwner.get(slot.owner_id) ?? { active: null, history: [] };
        const allEpochPreds = predsByOwner.get(slot.owner_id) ?? [];
        return {
            slot,
            totalEquity,
            cashBalance,
            returnPct,
            trust,
            recentTurns: turnsByOwner.get(slot.owner_id) ?? [],
            activePrompt: slotPrompts.active,
            promptHistory: slotPrompts.history,
            recentPredictions: allEpochPreds.slice(0, 10),
            predictionSummary: summarizePredictions(allEpochPreds),
        };
    });

    books.sort((a, b) => {
        const rankA = a.trust?.trust_rank ?? 9999;
        const rankB = b.trust?.trust_rank ?? 9999;
        if (rankA !== rankB) return rankA - rankB;
        if (b.returnPct !== a.returnPct) return b.returnPct - a.returnPct;
        return a.slot.owner_id.localeCompare(b.slot.owner_id);
    });

    return { books, asOf: latestAsOf };
}

function partitionSlotIds(slots: SwarmSlotRow[]) {
    return {
        portfolioIds: slots
            .map((s) => s.portfolio_id)
            .filter((id): id is string => typeof id === 'string' && id.length > 0),
        ownerIds: slots.map((s) => s.owner_id),
        liveOwnerIds: slots.filter((s) => LIVE_LANE_SET.has(s.lane)).map((s) => s.owner_id),
        nonLiveOwnerIds: slots.filter((s) => !LIVE_LANE_SET.has(s.lane)).map((s) => s.owner_id),
        predictorOwnerIds: slots
            .filter((s) => PREDICTOR_LANE_SET.has(s.lane))
            .map((s) => s.owner_id),
        exploratoryOwnerIds: slots.filter((s) => s.role === 'exploratory').map((s) => s.owner_id),
        mirrorTrackIds: Array.from(
            new Set(
                slots
                    .filter((s) => s.role === 'mirror')
                    .map((s) => s.mirrored_track_id)
                    .filter((id): id is string => typeof id === 'string' && id.length > 0),
            ),
        ),
    };
}

function queryOrEmpty<T>(
    ids: string[],
    build: (nonEmptyIds: string[]) => PromiseLike<{ data: T; error: unknown }>,
) {
    return ids.length > 0 ? build(ids) : Promise.resolve({ data: [] as unknown as T, error: null });
}

async function fetchSecondarySwarmTables(
    db: ReturnType<typeof getDbServerClient>,
    slots: SwarmSlotRow[],
) {
    const ids = partitionSlotIds(slots);
    const turnCols =
        'id, owner_id, epoch_number, session_date, prompt_variant_tag, status, decisions_count, trades_executed, tool_calls_count, tool_failures_count, summary, error_message, created_at';
    const promptCols =
        'variant_tag, prompt_name, track_id, status, experiment_type, prompt_content, change_description, parent_tag, metrics, research_output, created_at';

    const [
        portfoliosRes,
        trustRes,
        nonLiveTurnsRes,
        liveTurnsRes,
        swarmPromptsRes,
        mirrorPromptsRes,
        predsRes,
    ] = await Promise.all([
        queryOrEmpty(ids.portfolioIds, (pids) =>
            db.from('portfolios').select('id, owner_id, total_equity, cash_balance').in('id', pids),
        ),
        db
            .from('swarm_trust_audits')
            .select(
                'portfolio_id, owner_id, as_of_date, verdict, verdict_reason, live_days, days_needed, total_trades, last_trade_at, portfolio_return_pct, spy_return_pct, excess_return_pct, max_drawdown_pct, info_ratio, capm_alpha_annualized, capm_beta, p_seq, q_bh, p_holm, is_decaying, cohort_size, trust_rank',
            )
            .in('owner_id', ids.ownerIds)
            .limit(100),
        queryOrEmpty(ids.nonLiveOwnerIds, (owners) =>
            db
                .from('swarm_turns')
                .select(turnCols)
                .in('owner_id', owners)
                .order('created_at', { ascending: false })
                .limit(200),
        ),
        queryOrEmpty(ids.liveOwnerIds, (owners) =>
            db
                .from('swarm_turns')
                .select(turnCols)
                .in('owner_id', owners)
                .order('created_at', { ascending: false })
                .limit(40),
        ),
        queryOrEmpty(ids.exploratoryOwnerIds, (owners) =>
            db
                .from('prompt_experiments')
                .select(promptCols)
                .in('prompt_name', SWARM_EXPLORATORY_PROMPT_NAMES)
                .in('track_id', owners)
                .eq('is_backtest', false)
                .order('created_at', { ascending: false })
                .limit(300),
        ),
        queryOrEmpty(ids.mirrorTrackIds, (tracks) =>
            db
                .from('prompt_experiments')
                .select(promptCols)
                .eq('prompt_name', 'CORE_ANALYSIS_SYSTEM_PROMPT')
                .in('track_id', tracks)
                .eq('is_backtest', false)
                .order('created_at', { ascending: false })
                .limit(60),
        ),
        queryOrEmpty(ids.predictorOwnerIds, (owners) =>
            db
                .from('swarm_predictions')
                .select(
                    'id, owner_id, lane, epoch_number, target_date, ticker, direction, confidence, payload_json, prompt_variant_tag, entry_price, exit_price, actual_return_pct, is_correct, brier_score, status, settled_at',
                )
                .in('owner_id', owners)
                .order('target_date', { ascending: false })
                .limit(1000),
        ),
    ]);

    for (const subRes of [
        portfoliosRes,
        trustRes,
        nonLiveTurnsRes,
        liveTurnsRes,
        swarmPromptsRes,
        mirrorPromptsRes,
    ]) {
        if (subRes.error) {
            throw subRes.error;
        }
    }
    if (predsRes.error && !isMissingRelationError(predsRes.error)) {
        throw predsRes.error;
    }

    const turns = [
        ...((nonLiveTurnsRes.data ?? []) as unknown as SwarmTurnRow[]),
        ...((liveTurnsRes.data ?? []) as unknown as SwarmTurnRow[]),
    ];
    const rawPrompts = [
        ...((swarmPromptsRes.data ?? []) as unknown as RawPromptRow[]),
        ...((mirrorPromptsRes.data ?? []) as unknown as RawPromptRow[]),
    ];

    return {
        balances: (portfoliosRes.data ?? []) as unknown as PortfolioBalanceRow[],
        trust: (trustRes.data ?? []) as unknown as SwarmTrustAuditRow[],
        turns,
        prompts: rawPrompts.map(normalizePromptRow),
        preds: predsRes.error ? [] : ((predsRes.data ?? []) as unknown as SwarmPredictionRow[]),
    };
}

export async function fetchSwarmDashboard(): Promise<SwarmDashboardPayload> {
    const activeStaggerBatch = computeActiveStaggerBatch();
    const db = getDbServerClient();

    const slotsRes = await db
        .from('swarm_slots')
        .select(
            'owner_id, portfolio_id, lane, role, display_name, mirrored_target, mirrored_track_id, archetype, charter, stagger_batch, lifecycle_state, epoch_number, cycle_started_at, consecutive_neg_cycles, last_safety_check_at, last_monthly_review_at, active_variant_tag',
        )
        .order('role', { ascending: true })
        .order('stagger_batch', { ascending: true })
        .order('owner_id', { ascending: true })
        .limit(100);

    if (slotsRes.error) {
        if (isMissingRelationError(slotsRes.error)) {
            return { books: [], activeStaggerBatch, isSchemaReady: false, asOf: null };
        }
        throw slotsRes.error;
    }

    const slots = (slotsRes.data ?? []) as unknown as SwarmSlotRow[];
    if (slots.length === 0) {
        return { books: [], activeStaggerBatch, isSchemaReady: true, asOf: null };
    }

    const secondary = await fetchSecondarySwarmTables(db, slots);
    const { books, asOf } = assembleSwarmBooks(
        slots,
        secondary.balances,
        secondary.trust,
        secondary.turns,
        secondary.prompts,
        secondary.preds,
    );

    return {
        books,
        activeStaggerBatch,
        isSchemaReady: true,
        asOf,
    };
}
