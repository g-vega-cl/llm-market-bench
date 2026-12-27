export type SwarmRoleFilter = 'all' | 'exploratory' | 'mirror';

export type SwarmLifecycleState = 'active' | 'frozen_survivor' | 'culled' | 'graduate_candidate';

export type SwarmTrustVerdict = 'GRADUATE CANDIDATE' | 'COLLECTING DATA' | 'NO EDGE' | 'DECAYING';

export interface SwarmSlotRow {
    owner_id: string;
    portfolio_id: string | null;
    lane: string;
    role: 'mirror' | 'exploratory';
    display_name: string;
    mirrored_target: string | null;
    mirrored_track_id: string | null;
    archetype: string;
    charter: string;
    stagger_batch: number;
    lifecycle_state: SwarmLifecycleState;
    epoch_number: number;
    cycle_started_at: string;
    consecutive_neg_cycles: number;
    last_safety_check_at: string | null;
    last_monthly_review_at: string | null;
    active_variant_tag: string | null;
}

export interface SwarmTrustAuditRow {
    portfolio_id: string;
    owner_id: string;
    as_of_date: string;
    verdict: SwarmTrustVerdict;
    verdict_reason: string;
    live_days: number;
    days_needed: number | null;
    total_trades: number;
    last_trade_at: string | null;
    portfolio_return_pct: number;
    spy_return_pct: number;
    excess_return_pct: number;
    max_drawdown_pct: number;
    info_ratio: number;
    capm_alpha_annualized: number;
    capm_beta: number;
    p_seq: number;
    q_bh: number;
    p_holm: number;
    is_decaying: boolean;
    cohort_size: number;
    trust_rank: number | null;
}

export interface SwarmTurnRow {
    id: string;
    owner_id: string;
    epoch_number: number;
    session_date: string;
    prompt_variant_tag: string | null;
    status: 'ok' | 'flat' | 'error' | 'tool_error';
    decisions_count: number;
    trades_executed: number;
    tool_calls_count: number;
    tool_failures_count: number;
    summary: string | null;
    error_message: string | null;
    created_at: string;
}

export interface SwarmBookSummary {
    slot: SwarmSlotRow;
    totalEquity: number;
    cashBalance: number;
    returnPct: number;
    trust: SwarmTrustAuditRow | null;
    recentTurns: SwarmTurnRow[];
}

export interface SwarmDashboardPayload {
    books: SwarmBookSummary[];
    activeStaggerBatch: number;
    isSchemaReady: boolean;
    asOf: string | null;
    errorMessage?: string | null;
}
