import type { Database } from './database-types';

export type { Database };

type CleanRow<T extends keyof Database['public']['Tables']> = Omit<
    Database['public']['Tables'][T]['Row'],
    'embedding' | 'metadata' | 'prompt' | 'response'
>;

export type Memory = CleanRow<'memories'> & {
    // biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
    metadata: Record<string, any> | null;
    similarity?: number;
};

export type MemoryInsert = Omit<
    Database['public']['Tables']['memories']['Insert'],
    'embedding' | 'metadata'
> & {
    // biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
    metadata?: Record<string, any> | null;
};

export type MemoryUpdate = Omit<
    Database['public']['Tables']['memories']['Update'],
    'embedding' | 'metadata'
> & {
    // biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
    metadata?: Record<string, any> | null;
};

export type Decision = Omit<
    Database['public']['Tables']['decisions']['Row'],
    'embedding' | 'metadata'
> & {
    // biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
    metadata: Record<string, any> | null;
};

export type DecisionInsert = Omit<
    Database['public']['Tables']['decisions']['Insert'],
    'embedding' | 'metadata'
> & {
    // biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
    metadata?: Record<string, any> | null;
};

export type DecisionUpdate = Omit<
    Database['public']['Tables']['decisions']['Update'],
    'embedding' | 'metadata'
> & {
    // biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
    metadata?: Record<string, any> | null;
};

export type Trade = Database['public']['Tables']['trades']['Row'];
export type TradeInsert = Database['public']['Tables']['trades']['Insert'];
export type TradeUpdate = Database['public']['Tables']['trades']['Update'];

export type Portfolio = Database['public']['Tables']['portfolios']['Row'];
export type PortfolioInsert = Database['public']['Tables']['portfolios']['Insert'];
export type PortfolioUpdate = Database['public']['Tables']['portfolios']['Update'];

export type PortfolioPerformance = Database['public']['Tables']['portfolio_performance']['Row'];

export type LLMReasoningLog = Omit<
    Database['public']['Tables']['llm_reasoning_logs']['Row'],
    'prompt' | 'response' | 'metadata'
> & {
    // biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
    prompt: Record<string, any>;
    // biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
    response: Record<string, any>;
    // biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
    metadata: Record<string, any> | null;
};

export type NewsletterSnapshot = Database['public']['Tables']['newsletter_snapshots']['Row'];
export type GeneratedNewsletter = Database['public']['Tables']['generated_newsletters']['Row'];
export type IntradayMarketNews = Database['public']['Tables']['intraday_market_news']['Row'];
export type MarketDataCache = Database['public']['Tables']['market_data_cache']['Row'];
export type MarketFeeling = Database['public']['Tables']['market_feeling']['Row'];
export type MarketBarometer = Database['public']['Tables']['market_barometer_history']['Row'];
export type CorrelationRun = Database['public']['Tables']['correlation_runs']['Row'];
export type CorrelationData = Database['public']['Tables']['correlation_data']['Row'];
export type ConceptMetric = Database['public']['Tables']['concept_metrics']['Row'];
export type SystemAudit = Omit<Database['public']['Tables']['system_audits']['Row'], 'metadata'> & {
    // biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
    metadata: Record<string, any> | null;
};

export type PromptExperiment = Omit<
    Database['public']['Tables']['prompt_experiments']['Row'],
    'metrics' | 'research_output'
> & {
    // biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
    metrics: Record<string, any> | null;
    // biome-ignore lint/suspicious/noExplicitAny: Intentional any for TanStack Start serialization
    research_output: Record<string, any> | null;
};

export type PositionPnl = Database['public']['Views']['position_pnl']['Row'];
export type PortfolioPosition = Database['public']['Tables']['portfolio_positions']['Row'];

// Combined / View Model Types
/**
 * `position_pnl.owner_id` is nullable in the database, and a position derived
 * from an open SHORT lot has no owning portfolio row at all, so the field is
 * widened rather than forced to a string the writer cannot supply.
 */
export type PositionWithReasoning = Omit<PositionPnl, 'owner_id'> & {
    owner_id: string | null;
    reasoning?: string;
    side?: 'LONG' | 'SHORT';
};

export interface OnchainAnchorProof {
    tx_hash: string;
    nonce: number;
    block_timestamp: string;
    anchor_lag_seconds: number;
    is_delayed: boolean;
    kind: 'trade' | 'void' | 'amend';
    item_hash: string;
    reasoning_sha256: string | null;
}

export interface DailyLedgerSeal {
    id: string;
    session_date: string;
    seal_kind: 'genesis' | 'daily';
    prev_seal_root: string | null;
    merkle_root: string;
    trade_count: number;
    attestation_count: number;
    portfolio_count: number;
    base_tx_hash: string | null;
    base_nonce: number | null;
    base_block_number: number | null;
    base_block_timestamp: string | null;
    anchor_address: string;
    ots_status: 'UNSTAMPED' | 'PENDING_BTC' | 'CONFIRMED';
    ots_proof_b64: string | null;
    btc_block_height: number | null;
    btc_block_time: string | null;
    github_commit_sha: string | null;
    sealed_at: string;
    upgraded_at: string | null;
}

export type TradeWithReasoning = Trade & {
    reasoning?: string;
    // biome-ignore lint/suspicious/noExplicitAny: Metadata is dynamic JSONB
    metadata?: Record<string, any> | null;
    onchain_proof?: OnchainAnchorProof | null;
};

export type LeaderboardEntityType = 'llm' | 'system';

export interface LLMLeaderboardRow {
    model_name: string;
    display_name?: string;
    entity_type?: LeaderboardEntityType;
    portfolio_id?: string | null;
    recipe_id?: string | null;
    is_live?: boolean;
    total_equity: number;
    return_pct: number;
    realized_pnl: number;
    win_rate: number | null;
    total_trades: number;
    average_confidence: number | null;
    conviction_score: number | null;
    api_success_rate: number;
    trading_activity_rate: number;
    trading_performance_score: number;
    reasoning_quality_score: number | null;
    consistency_score: number;
    up_days: number;
    active_days: number;
    composite_score: number;
    /** NULL/absent when the row is idle for the whole window. */
    rank?: number | null;
    /** Activity inside the selected window; idle rows carry no rank. */
    is_active?: boolean;
}

export interface LeaderboardCategoryCounts {
    all: number;
    llm: number;
    system: number;
}

export interface LeaderboardPagePayload {
    rows: LLMLeaderboardRow[];
    podium: LLMLeaderboardRow[];
    totalCount: number;
    counts: LeaderboardCategoryCounts;
}

/** One window of the homepage micro-bar (`get_homepage_header_stats`). */
export interface HomepageHeaderStat {
    windowDays: 1 | 7 | 30 | 90 | 0;
    anchorDate: string | null;
    asOf: string | null;
    cohortSize: number;
    bestExcessPct: number | null;
    avgExcessPct: number | null;
    medExcessPct: number | null;
    spyPct: number | null;
}

export type StrategyTrustVerdict = 'PROMOTED' | 'DECAYING' | 'COLLECTING DATA' | 'NO EDGE';

export interface PortfolioTrustAudit {
    portfolio_id: string;
    as_of_date: string;
    computed_at: string;
    verdict: StrategyTrustVerdict;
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
    p_hac: number;
    p_boot: number;
    p_seq: number;
    q_bh: number;
    p_holm: number;
    cohort_size: number;
    is_decaying: boolean;
    cusum_z: number;
    rolling_60d_excess_pct: number;
    up_day_excess_bps: number;
    down_day_excess_bps: number;
    alpaca_match_pct: number;
    alpaca_all_time_match_pct: number;
    auditor_passed: boolean;
    auditor_checked_at: string | null;
}

export interface PortfolioTrustHistoryRow {
    session_date: string;
    portfolio_id: string;
    trust_rank: number;
    verdict: StrategyTrustVerdict;
    live_days: number;
    days_needed: number | null;
    total_trades: number;
    excess_return_pct: number;
    p_seq: number;
    q_bh: number;
    alpaca_match_pct: number;
}

export interface ArenaTradeReceipt {
    id: string;
    portfolio_id: string;
    ticker: string;
    signal: string;
    quantity: number;
    price: number;
    executed_at: string;
    alpaca_status: string | null;
    alpaca_order_id: string | null;
    base_tx_hash: string | null;
    anchor_lag_seconds: number | null;
    reasoning_excerpt: string;
}

export interface ArenaPortfolioMeta {
    portfolio_id: string;
    owner_id: string;
    name: string;
    entity_type: LeaderboardEntityType;
    category_label: 'LLM' | 'System' | 'User Bot';
}

export interface ArenaPayload {
    sessions: string[];
    dailyTop5: Record<string, PortfolioTrustHistoryRow[]>;
    excessSeries: Record<string, Array<{ date: string; excessPct: number }>>;
    trades: ArenaTradeReceipt[];
    portfolios: Record<string, ArenaPortfolioMeta>;
}

export type CongressTrade = Database['public']['Tables']['congress_trades']['Row'];
export type CongressTradeInsert = Database['public']['Tables']['congress_trades']['Insert'];
export type CongressTradeUpdate = Database['public']['Tables']['congress_trades']['Update'];
