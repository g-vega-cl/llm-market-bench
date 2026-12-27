import { getDbServerClient } from '~/lib/db';
import type {
    SwarmBookSummary,
    SwarmDashboardPayload,
    SwarmSlotRow,
    SwarmTrustAuditRow,
    SwarmTurnRow,
} from '../types';

const INITIAL_SWARM_EQUITY = 10000;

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

function assembleSwarmBooks(
    slots: SwarmSlotRow[],
    balanceRows: PortfolioBalanceRow[],
    trustRows: SwarmTrustAuditRow[],
    turnRows: SwarmTurnRow[],
): { books: SwarmBookSummary[]; asOf: string | null } {
    const balanceById = new Map<string, PortfolioBalanceRow>();
    for (const row of balanceRows) {
        balanceById.set(row.id, row);
    }

    const trustByOwner = new Map<string, SwarmTrustAuditRow>();
    let latestAsOf: string | null = null;
    for (const row of trustRows) {
        trustByOwner.set(row.owner_id, row);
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
        return {
            slot,
            totalEquity,
            cashBalance,
            returnPct,
            trust,
            recentTurns: turnsByOwner.get(slot.owner_id) ?? [],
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
            return {
                books: [],
                activeStaggerBatch,
                isSchemaReady: false,
                asOf: null,
            };
        }
        throw slotsRes.error;
    }

    const slots = (slotsRes.data ?? []) as unknown as SwarmSlotRow[];
    if (slots.length === 0) {
        return {
            books: [],
            activeStaggerBatch,
            isSchemaReady: true,
            asOf: null,
        };
    }

    const portfolioIds = slots
        .map((s) => s.portfolio_id)
        .filter((id): id is string => typeof id === 'string' && id.length > 0);
    const ownerIds = slots.map((s) => s.owner_id);

    const [portfoliosRes, trustRes, turnsRes] = await Promise.all([
        portfolioIds.length > 0
            ? db
                  .from('portfolios')
                  .select('id, owner_id, total_equity, cash_balance')
                  .in('id', portfolioIds)
            : Promise.resolve({ data: [], error: null }),
        db
            .from('swarm_trust_audits')
            .select(
                'portfolio_id, owner_id, as_of_date, verdict, verdict_reason, live_days, days_needed, total_trades, last_trade_at, portfolio_return_pct, spy_return_pct, excess_return_pct, max_drawdown_pct, info_ratio, capm_alpha_annualized, capm_beta, p_seq, q_bh, p_holm, is_decaying, cohort_size, trust_rank',
            )
            .in('owner_id', ownerIds)
            .limit(100),
        db
            .from('swarm_turns')
            .select(
                'id, owner_id, epoch_number, session_date, prompt_variant_tag, status, decisions_count, trades_executed, tool_calls_count, tool_failures_count, summary, error_message, created_at',
            )
            .in('owner_id', ownerIds)
            .order('created_at', { ascending: false })
            .limit(180),
    ]);

    for (const subRes of [portfoliosRes, trustRes, turnsRes]) {
        if (subRes.error) {
            throw subRes.error;
        }
    }

    const { books, asOf } = assembleSwarmBooks(
        slots,
        (portfoliosRes.data ?? []) as unknown as PortfolioBalanceRow[],
        (trustRes.data ?? []) as unknown as SwarmTrustAuditRow[],
        (turnsRes.data ?? []) as unknown as SwarmTurnRow[],
    );

    return {
        books,
        activeStaggerBatch,
        isSchemaReady: true,
        asOf,
    };
}
