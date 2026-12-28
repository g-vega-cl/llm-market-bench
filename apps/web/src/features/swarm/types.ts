export type SwarmRoleFilter = 'all' | 'exploratory' | 'mirror';

export type SwarmLaneFilter = 'all' | 'daily_portfolio' | 'live' | 'predictors';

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

export interface SwarmPromptVariantRow {
    variant_tag: string;
    prompt_name: string;
    track_id: string;
    status: string;
    experiment_type: string;
    prompt_content: string;
    change_description: string | null;
    parent_tag: string | null;
    score_z: number | null;
    excess_return_pct: number | null;
    selected_prompt_blocks: string[];
    research_insight: string | null;
    created_at: string;
}

export interface SwarmPredictionPayload {
    expected_return_pct?: number;
    up_tickers?: string[];
    down_tickers?: string[];
    best_sector?: string;
    worst_sector?: string;
    reasoning?: string;
}

export interface SwarmPredictionRow {
    id: string;
    owner_id: string;
    lane: string;
    epoch_number: number;
    target_date: string;
    ticker: string;
    direction: string;
    confidence: number;
    payload_json: SwarmPredictionPayload;
    prompt_variant_tag: string | null;
    entry_price: number | null;
    exit_price: number | null;
    actual_return_pct: number | null;
    is_correct: boolean | null;
    brier_score: number | null;
    status: string;
    settled_at: string | null;
}

export interface SwarmPredictionSummary {
    totalCalls: number;
    settledCount: number;
    hitCount: number;
    hitRatePct: number | null;
    avgBrier: number | null;
}

export interface SwarmBookSummary {
    slot: SwarmSlotRow;
    totalEquity: number;
    cashBalance: number;
    returnPct: number;
    trust: SwarmTrustAuditRow | null;
    recentTurns: SwarmTurnRow[];
    activePrompt: SwarmPromptVariantRow | null;
    promptHistory: SwarmPromptVariantRow[];
    recentPredictions: SwarmPredictionRow[];
    predictionSummary: SwarmPredictionSummary | null;
}

export interface SwarmDashboardPayload {
    books: SwarmBookSummary[];
    activeStaggerBatch: number;
    isSchemaReady: boolean;
    asOf: string | null;
    errorMessage?: string | null;
}
