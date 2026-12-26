export type Json = string | number | boolean | null | { [key: string]: Json | undefined } | Json[];

export type Database = {
    public: {
        Tables: {
            agent_chat_queue: {
                Row: {
                    agent_response: string | null;
                    created_at: string | null;
                    display_name: string;
                    id: string;
                    injected_turn_at: string | null;
                    message: string;
                    status: string;
                    user_id: string | null;
                };
                ComputedFields: never;
                Insert: {
                    agent_response?: string | null;
                    created_at?: string | null;
                    display_name?: string;
                    id?: string;
                    injected_turn_at?: string | null;
                    message: string;
                    status?: string;
                    user_id?: string | null;
                };
                Update: {
                    agent_response?: string | null;
                    created_at?: string | null;
                    display_name?: string;
                    id?: string;
                    injected_turn_at?: string | null;
                    message?: string;
                    status?: string;
                    user_id?: string | null;
                };
                Relationships: [];
            };
            blocked_identities: {
                Row: {
                    created_at: string;
                    expires_at: string | null;
                    id: string;
                    identity_hash: string;
                    kind: string;
                    reason: string;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string;
                    expires_at?: string | null;
                    id?: string;
                    identity_hash: string;
                    kind: string;
                    reason?: string;
                };
                Update: {
                    created_at?: string;
                    expires_at?: string | null;
                    id?: string;
                    identity_hash?: string;
                    kind?: string;
                    reason?: string;
                };
                Relationships: [];
            };
            catalyst_radar: {
                Row: {
                    catalyst_id: string;
                    catalyst_title: string;
                    concept_id: string;
                    concept_name: string;
                    created_at: string | null;
                    id: string;
                    impact: string;
                    memory_content: string;
                    related_tickers: Json | null;
                    similarity: number;
                    target_date: string;
                    updated_at: string | null;
                    velocity_score: number;
                };
                ComputedFields: never;
                Insert: {
                    catalyst_id: string;
                    catalyst_title: string;
                    concept_id: string;
                    concept_name: string;
                    created_at?: string | null;
                    id?: string;
                    impact?: string;
                    memory_content: string;
                    related_tickers?: Json | null;
                    similarity: number;
                    target_date: string;
                    updated_at?: string | null;
                    velocity_score?: number;
                };
                Update: {
                    catalyst_id?: string;
                    catalyst_title?: string;
                    concept_id?: string;
                    concept_name?: string;
                    created_at?: string | null;
                    id?: string;
                    impact?: string;
                    memory_content?: string;
                    related_tickers?: Json | null;
                    similarity?: number;
                    target_date?: string;
                    updated_at?: string | null;
                    velocity_score?: number;
                };
                Relationships: [
                    {
                        foreignKeyName: 'catalyst_radar_catalyst_id_fkey';
                        columns: ['catalyst_id'];
                        isOneToOne: false;
                        referencedRelation: 'memories';
                        referencedColumns: ['id'];
                    },
                    {
                        foreignKeyName: 'catalyst_radar_concept_id_fkey';
                        columns: ['concept_id'];
                        isOneToOne: false;
                        referencedRelation: 'concept_metrics';
                        referencedColumns: ['id'];
                    },
                ];
            };
            cause_and_effect: {
                Row: {
                    analysis: string;
                    confidence: number | null;
                    created_at: string | null;
                    event_id: string;
                    id: string;
                    market_outcome: string | null;
                    tags: string[] | null;
                };
                ComputedFields: never;
                Insert: {
                    analysis: string;
                    confidence?: number | null;
                    created_at?: string | null;
                    event_id: string;
                    id?: string;
                    market_outcome?: string | null;
                    tags?: string[] | null;
                };
                Update: {
                    analysis?: string;
                    confidence?: number | null;
                    created_at?: string | null;
                    event_id?: string;
                    id?: string;
                    market_outcome?: string | null;
                    tags?: string[] | null;
                };
                Relationships: [
                    {
                        foreignKeyName: 'cause_and_effect_event_id_fkey';
                        columns: ['event_id'];
                        isOneToOne: false;
                        referencedRelation: 'memories';
                        referencedColumns: ['id'];
                    },
                ];
            };
            chat_memories: {
                Row: {
                    created_at: string | null;
                    id: string;
                    importance_score: number | null;
                    source_query: string | null;
                    tags: string[] | null;
                    thesis: string;
                    ticker: string | null;
                    user_id: string;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string | null;
                    id?: string;
                    importance_score?: number | null;
                    source_query?: string | null;
                    tags?: string[] | null;
                    thesis: string;
                    ticker?: string | null;
                    user_id: string;
                };
                Update: {
                    created_at?: string | null;
                    id?: string;
                    importance_score?: number | null;
                    source_query?: string | null;
                    tags?: string[] | null;
                    thesis?: string;
                    ticker?: string | null;
                    user_id?: string;
                };
                Relationships: [];
            };
            chat_threads: {
                Row: {
                    created_at: string;
                    id: string;
                    messages_json: NonNullable<Json>;
                    owner_id: string;
                    owner_tier: string;
                    title: string;
                    updated_at: string;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string;
                    id?: string;
                    messages_json?: NonNullable<Json>;
                    owner_id: string;
                    owner_tier: string;
                    title?: string;
                    updated_at?: string;
                };
                Update: {
                    created_at?: string;
                    id?: string;
                    messages_json?: NonNullable<Json>;
                    owner_id?: string;
                    owner_tier?: string;
                    title?: string;
                    updated_at?: string;
                };
                Relationships: [];
            };
            company_research_reports: {
                Row: {
                    buffett_moat_analysis: Json | null;
                    catalyst_context: string | null;
                    company_name: string;
                    conviction_score: number;
                    created_at: string;
                    date: string;
                    entity_type: string | null;
                    falsification_triggers: Json | null;
                    forward_20d_return: number | null;
                    forward_5d_return: number | null;
                    full_report_markdown: string;
                    id: string;
                    is_sector_etf: boolean | null;
                    options_sentiment_summary: string | null;
                    risk_reward_score: number | null;
                    sector: string | null;
                    session: string;
                    spot_price_at_report: number | null;
                    target_horizon: string;
                    ticker: string;
                    valuation_summary: string | null;
                    verdict: string;
                };
                ComputedFields: never;
                Insert: {
                    buffett_moat_analysis?: Json | null;
                    catalyst_context?: string | null;
                    company_name: string;
                    conviction_score: number;
                    created_at?: string;
                    date: string;
                    entity_type?: string | null;
                    falsification_triggers?: Json | null;
                    forward_20d_return?: number | null;
                    forward_5d_return?: number | null;
                    full_report_markdown: string;
                    id?: string;
                    is_sector_etf?: boolean | null;
                    options_sentiment_summary?: string | null;
                    risk_reward_score?: number | null;
                    sector?: string | null;
                    session: string;
                    spot_price_at_report?: number | null;
                    target_horizon: string;
                    ticker: string;
                    valuation_summary?: string | null;
                    verdict: string;
                };
                Update: {
                    buffett_moat_analysis?: Json | null;
                    catalyst_context?: string | null;
                    company_name?: string;
                    conviction_score?: number;
                    created_at?: string;
                    date?: string;
                    entity_type?: string | null;
                    falsification_triggers?: Json | null;
                    forward_20d_return?: number | null;
                    forward_5d_return?: number | null;
                    full_report_markdown?: string;
                    id?: string;
                    is_sector_etf?: boolean | null;
                    options_sentiment_summary?: string | null;
                    risk_reward_score?: number | null;
                    sector?: string | null;
                    session?: string;
                    spot_price_at_report?: number | null;
                    target_horizon?: string;
                    ticker?: string;
                    valuation_summary?: string | null;
                    verdict?: string;
                };
                Relationships: [];
            };
            concept_metrics: {
                Row: {
                    concept_name: string;
                    concept_vector: string;
                    created_at: string | null;
                    first_mention_at: string | null;
                    id: string;
                    last_mention_at: string | null;
                    mention_count: number | null;
                    pca_x: number | null;
                    pca_y: number | null;
                    updated_at: string | null;
                    velocity_score: number | null;
                };
                ComputedFields: never;
                Insert: {
                    concept_name: string;
                    concept_vector: string;
                    created_at?: string | null;
                    first_mention_at?: string | null;
                    id?: string;
                    last_mention_at?: string | null;
                    mention_count?: number | null;
                    pca_x?: number | null;
                    pca_y?: number | null;
                    updated_at?: string | null;
                    velocity_score?: number | null;
                };
                Update: {
                    concept_name?: string;
                    concept_vector?: string;
                    created_at?: string | null;
                    first_mention_at?: string | null;
                    id?: string;
                    last_mention_at?: string | null;
                    mention_count?: number | null;
                    pca_x?: number | null;
                    pca_y?: number | null;
                    updated_at?: string | null;
                    velocity_score?: number | null;
                };
                Relationships: [];
            };
            congress_trades: {
                Row: {
                    amount_est_midpoint: number;
                    amount_range: string;
                    asset_description: string | null;
                    chamber: string;
                    created_at: string;
                    disclosure_date: string;
                    district: string | null;
                    id: string;
                    owner: string | null;
                    representative_name: string;
                    source_url: string | null;
                    symbol: string;
                    transaction_date: string;
                    transaction_type: string;
                };
                ComputedFields: never;
                Insert: {
                    amount_est_midpoint?: number;
                    amount_range: string;
                    asset_description?: string | null;
                    chamber: string;
                    created_at?: string;
                    disclosure_date: string;
                    district?: string | null;
                    id?: string;
                    owner?: string | null;
                    representative_name: string;
                    source_url?: string | null;
                    symbol: string;
                    transaction_date: string;
                    transaction_type: string;
                };
                Update: {
                    amount_est_midpoint?: number;
                    amount_range?: string;
                    asset_description?: string | null;
                    chamber?: string;
                    created_at?: string;
                    disclosure_date?: string;
                    district?: string | null;
                    id?: string;
                    owner?: string | null;
                    representative_name?: string;
                    source_url?: string | null;
                    symbol?: string;
                    transaction_date?: string;
                    transaction_type?: string;
                };
                Relationships: [];
            };
            correlation_data: {
                Row: {
                    data_points: number | null;
                    id: string;
                    pearson_corr: number | null;
                    pearson_corr_30d: number | null;
                    pearson_corr_60d: number | null;
                    pearson_corr_7d: number | null;
                    returns_a_30d: number | null;
                    returns_a_60d: number | null;
                    returns_a_7d: number | null;
                    returns_a_90d: number | null;
                    returns_b_30d: number | null;
                    returns_b_60d: number | null;
                    returns_b_7d: number | null;
                    returns_b_90d: number | null;
                    run_id: string;
                    spearman_corr: number | null;
                    spearman_corr_30d: number | null;
                    spearman_corr_60d: number | null;
                    spearman_corr_7d: number | null;
                    ticker_a: string;
                    ticker_b: string;
                };
                ComputedFields: never;
                Insert: {
                    data_points?: number | null;
                    id?: string;
                    pearson_corr?: number | null;
                    pearson_corr_30d?: number | null;
                    pearson_corr_60d?: number | null;
                    pearson_corr_7d?: number | null;
                    returns_a_30d?: number | null;
                    returns_a_60d?: number | null;
                    returns_a_7d?: number | null;
                    returns_a_90d?: number | null;
                    returns_b_30d?: number | null;
                    returns_b_60d?: number | null;
                    returns_b_7d?: number | null;
                    returns_b_90d?: number | null;
                    run_id: string;
                    spearman_corr?: number | null;
                    spearman_corr_30d?: number | null;
                    spearman_corr_60d?: number | null;
                    spearman_corr_7d?: number | null;
                    ticker_a: string;
                    ticker_b: string;
                };
                Update: {
                    data_points?: number | null;
                    id?: string;
                    pearson_corr?: number | null;
                    pearson_corr_30d?: number | null;
                    pearson_corr_60d?: number | null;
                    pearson_corr_7d?: number | null;
                    returns_a_30d?: number | null;
                    returns_a_60d?: number | null;
                    returns_a_7d?: number | null;
                    returns_a_90d?: number | null;
                    returns_b_30d?: number | null;
                    returns_b_60d?: number | null;
                    returns_b_7d?: number | null;
                    returns_b_90d?: number | null;
                    run_id?: string;
                    spearman_corr?: number | null;
                    spearman_corr_30d?: number | null;
                    spearman_corr_60d?: number | null;
                    spearman_corr_7d?: number | null;
                    ticker_a?: string;
                    ticker_b?: string;
                };
                Relationships: [
                    {
                        foreignKeyName: 'correlation_data_run_id_fkey';
                        columns: ['run_id'];
                        isOneToOne: false;
                        referencedRelation: 'correlation_runs';
                        referencedColumns: ['id'];
                    },
                ];
            };
            correlation_runs: {
                Row: {
                    created_at: string | null;
                    id: string;
                    num_assets: number;
                    run_date: string;
                    tickers: NonNullable<Json>;
                    window_days: number;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string | null;
                    id?: string;
                    num_assets: number;
                    run_date: string;
                    tickers: NonNullable<Json>;
                    window_days?: number;
                };
                Update: {
                    created_at?: string | null;
                    id?: string;
                    num_assets?: number;
                    run_date?: string;
                    tickers?: NonNullable<Json>;
                    window_days?: number;
                };
                Relationships: [];
            };
            daily_ledger_seals: {
                Row: {
                    anchor_address: string;
                    attestation_count: number;
                    base_block_number: number | null;
                    base_block_timestamp: string | null;
                    base_nonce: number | null;
                    base_tx_hash: string | null;
                    btc_block_height: number | null;
                    btc_block_time: string | null;
                    github_commit_sha: string | null;
                    id: string;
                    manifest_json: NonNullable<Json>;
                    merkle_root: string;
                    ots_proof_b64: string | null;
                    ots_status: string;
                    portfolio_count: number;
                    prev_seal_root: string | null;
                    seal_kind: string;
                    sealed_at: string;
                    session_date: string;
                    trade_count: number;
                    upgraded_at: string | null;
                };
                ComputedFields: never;
                Insert: {
                    anchor_address: string;
                    attestation_count?: number;
                    base_block_number?: number | null;
                    base_block_timestamp?: string | null;
                    base_nonce?: number | null;
                    base_tx_hash?: string | null;
                    btc_block_height?: number | null;
                    btc_block_time?: string | null;
                    github_commit_sha?: string | null;
                    id?: string;
                    manifest_json: NonNullable<Json>;
                    merkle_root: string;
                    ots_proof_b64?: string | null;
                    ots_status?: string;
                    portfolio_count?: number;
                    prev_seal_root?: string | null;
                    seal_kind?: string;
                    sealed_at?: string;
                    session_date: string;
                    trade_count?: number;
                    upgraded_at?: string | null;
                };
                Update: {
                    anchor_address?: string;
                    attestation_count?: number;
                    base_block_number?: number | null;
                    base_block_timestamp?: string | null;
                    base_nonce?: number | null;
                    base_tx_hash?: string | null;
                    btc_block_height?: number | null;
                    btc_block_time?: string | null;
                    github_commit_sha?: string | null;
                    id?: string;
                    manifest_json?: NonNullable<Json>;
                    merkle_root?: string;
                    ots_proof_b64?: string | null;
                    ots_status?: string;
                    portfolio_count?: number;
                    prev_seal_root?: string | null;
                    seal_kind?: string;
                    sealed_at?: string;
                    session_date?: string;
                    trade_count?: number;
                    upgraded_at?: string | null;
                };
                Relationships: [];
            };
            daily_predictions: {
                Row: {
                    actual_direction: string | null;
                    brier_score: number | null;
                    catalysts: Json | null;
                    close_price: number | null;
                    confidence: number;
                    conviction_score: number | null;
                    created_at: string;
                    expected_return_pct: number | null;
                    high_price: number | null;
                    id: string;
                    intraday_direction_hit: boolean | null;
                    intraday_hit: boolean | null;
                    is_correct: boolean | null;
                    low_price: number | null;
                    market_context: string | null;
                    model_name: string;
                    open_price: number | null;
                    postmortem_category: string | null;
                    postmortem_evaluated_at: string | null;
                    postmortem_flawed_assumption: string | null;
                    postmortem_lesson: string | null;
                    predicted_direction: string;
                    prediction_date: string;
                    prompt_variant_tag: string | null;
                    rationale: string | null;
                    status: string;
                    target_date: string;
                    ticker: string;
                    updated_at: string;
                    was_predictable: boolean | null;
                };
                ComputedFields: never;
                Insert: {
                    actual_direction?: string | null;
                    brier_score?: number | null;
                    catalysts?: Json | null;
                    close_price?: number | null;
                    confidence: number;
                    conviction_score?: number | null;
                    created_at?: string;
                    expected_return_pct?: number | null;
                    high_price?: number | null;
                    id?: string;
                    intraday_direction_hit?: boolean | null;
                    intraday_hit?: boolean | null;
                    is_correct?: boolean | null;
                    low_price?: number | null;
                    market_context?: string | null;
                    model_name: string;
                    open_price?: number | null;
                    postmortem_category?: string | null;
                    postmortem_evaluated_at?: string | null;
                    postmortem_flawed_assumption?: string | null;
                    postmortem_lesson?: string | null;
                    predicted_direction: string;
                    prediction_date: string;
                    prompt_variant_tag?: string | null;
                    rationale?: string | null;
                    status?: string;
                    target_date: string;
                    ticker?: string;
                    updated_at?: string;
                    was_predictable?: boolean | null;
                };
                Update: {
                    actual_direction?: string | null;
                    brier_score?: number | null;
                    catalysts?: Json | null;
                    close_price?: number | null;
                    confidence?: number;
                    conviction_score?: number | null;
                    created_at?: string;
                    expected_return_pct?: number | null;
                    high_price?: number | null;
                    id?: string;
                    intraday_direction_hit?: boolean | null;
                    intraday_hit?: boolean | null;
                    is_correct?: boolean | null;
                    low_price?: number | null;
                    market_context?: string | null;
                    model_name?: string;
                    open_price?: number | null;
                    postmortem_category?: string | null;
                    postmortem_evaluated_at?: string | null;
                    postmortem_flawed_assumption?: string | null;
                    postmortem_lesson?: string | null;
                    predicted_direction?: string;
                    prediction_date?: string;
                    prompt_variant_tag?: string | null;
                    rationale?: string | null;
                    status?: string;
                    target_date?: string;
                    ticker?: string;
                    updated_at?: string;
                    was_predictable?: boolean | null;
                };
                Relationships: [];
            };
            daily_stock_baskets: {
                Row: {
                    benchmark_spy_return_pct: number | null;
                    created_at: string;
                    directional_hit_rate: number | null;
                    evaluated_at: string | null;
                    excess_alpha_vs_spy_pct: number | null;
                    id: string;
                    ls_spread_alpha_pct: number | null;
                    mean_long_return_pct: number | null;
                    mean_short_return_pct: number | null;
                    model_name: string;
                    status: string;
                    target_date: string;
                };
                ComputedFields: never;
                Insert: {
                    benchmark_spy_return_pct?: number | null;
                    created_at?: string;
                    directional_hit_rate?: number | null;
                    evaluated_at?: string | null;
                    excess_alpha_vs_spy_pct?: number | null;
                    id?: string;
                    ls_spread_alpha_pct?: number | null;
                    mean_long_return_pct?: number | null;
                    mean_short_return_pct?: number | null;
                    model_name: string;
                    status?: string;
                    target_date: string;
                };
                Update: {
                    benchmark_spy_return_pct?: number | null;
                    created_at?: string;
                    directional_hit_rate?: number | null;
                    evaluated_at?: string | null;
                    excess_alpha_vs_spy_pct?: number | null;
                    id?: string;
                    ls_spread_alpha_pct?: number | null;
                    mean_long_return_pct?: number | null;
                    mean_short_return_pct?: number | null;
                    model_name?: string;
                    status?: string;
                    target_date?: string;
                };
                Relationships: [];
            };
            daily_stock_picks: {
                Row: {
                    basket_id: string;
                    close_price: number | null;
                    confidence: number;
                    conviction_points: number | null;
                    created_at: string;
                    direction: string;
                    evaluated_at: string | null;
                    expected_return_pct: number | null;
                    id: string;
                    is_hit: boolean | null;
                    model_name: string;
                    open_price: number | null;
                    position_return_pct: number | null;
                    rank: number;
                    reasoning: string | null;
                    status: string;
                    stock_return_pct: number | null;
                    target_date: string;
                    ticker: string;
                };
                ComputedFields: never;
                Insert: {
                    basket_id: string;
                    close_price?: number | null;
                    confidence: number;
                    conviction_points?: number | null;
                    created_at?: string;
                    direction: string;
                    evaluated_at?: string | null;
                    expected_return_pct?: number | null;
                    id?: string;
                    is_hit?: boolean | null;
                    model_name: string;
                    open_price?: number | null;
                    position_return_pct?: number | null;
                    rank: number;
                    reasoning?: string | null;
                    status?: string;
                    stock_return_pct?: number | null;
                    target_date: string;
                    ticker: string;
                };
                Update: {
                    basket_id?: string;
                    close_price?: number | null;
                    confidence?: number;
                    conviction_points?: number | null;
                    created_at?: string;
                    direction?: string;
                    evaluated_at?: string | null;
                    expected_return_pct?: number | null;
                    id?: string;
                    is_hit?: boolean | null;
                    model_name?: string;
                    open_price?: number | null;
                    position_return_pct?: number | null;
                    rank?: number;
                    reasoning?: string | null;
                    status?: string;
                    stock_return_pct?: number | null;
                    target_date?: string;
                    ticker?: string;
                };
                Relationships: [
                    {
                        foreignKeyName: 'daily_stock_picks_basket_id_fkey';
                        columns: ['basket_id'];
                        isOneToOne: false;
                        referencedRelation: 'daily_stock_baskets';
                        referencedColumns: ['id'];
                    },
                ];
            };
            decisions: {
                Row: {
                    confidence: number;
                    created_at: string | null;
                    embedding: string | null;
                    id: string;
                    limit_price: number | null;
                    metadata: Json | null;
                    model_name: string;
                    model_provider: string;
                    price: number | null;
                    reasoning: string;
                    signal: string;
                    source_id: string;
                    status: string | null;
                    ticker: string;
                    trade_id: string | null;
                };
                ComputedFields: never;
                Insert: {
                    confidence: number;
                    created_at?: string | null;
                    embedding?: string | null;
                    id?: string;
                    limit_price?: number | null;
                    metadata?: Json | null;
                    model_name: string;
                    model_provider: string;
                    price?: number | null;
                    reasoning: string;
                    signal: string;
                    source_id: string;
                    status?: string | null;
                    ticker: string;
                    trade_id?: string | null;
                };
                Update: {
                    confidence?: number;
                    created_at?: string | null;
                    embedding?: string | null;
                    id?: string;
                    limit_price?: number | null;
                    metadata?: Json | null;
                    model_name?: string;
                    model_provider?: string;
                    price?: number | null;
                    reasoning?: string;
                    signal?: string;
                    source_id?: string;
                    status?: string | null;
                    ticker?: string;
                    trade_id?: string | null;
                };
                Relationships: [
                    {
                        foreignKeyName: 'decisions_trade_id_fkey';
                        columns: ['trade_id'];
                        isOneToOne: false;
                        referencedRelation: 'trades';
                        referencedColumns: ['id'];
                    },
                ];
            };
            earnings_alpha_snapshots: {
                Row: {
                    actual_eps: number | null;
                    analyst_buy_ratio_pct: number | null;
                    analyst_consensus: string | null;
                    analyst_coverage_count: number | null;
                    created_at: string | null;
                    days_since_earnings_report: number | null;
                    eps_surprise: number | null;
                    estimated_eps: number | null;
                    has_extreme_pre_earnings_runup: boolean | null;
                    has_sufficient_earnings_history: boolean | null;
                    id: string;
                    is_sloan_accrual_clean: boolean | null;
                    is_top_decile_sue: boolean | null;
                    post_earnings_alpha_vs_spy: number | null;
                    post_earnings_drift_pct: number | null;
                    pre_earnings_20d_return_pct: number | null;
                    quarters_analyzed_count: number | null;
                    report_date: string | null;
                    revenue_actual: number | null;
                    revenue_estimated: number | null;
                    revenue_surprise_pct: number | null;
                    sector: string;
                    sloan_accrual_ratio: number | null;
                    snapshot_date: string;
                    sue_score: number | null;
                    target_consensus_price: number | null;
                    target_consensus_upside_pct: number | null;
                    ticker: string;
                };
                ComputedFields: never;
                Insert: {
                    actual_eps?: number | null;
                    analyst_buy_ratio_pct?: number | null;
                    analyst_consensus?: string | null;
                    analyst_coverage_count?: number | null;
                    created_at?: string | null;
                    days_since_earnings_report?: number | null;
                    eps_surprise?: number | null;
                    estimated_eps?: number | null;
                    has_extreme_pre_earnings_runup?: boolean | null;
                    has_sufficient_earnings_history?: boolean | null;
                    id?: string;
                    is_sloan_accrual_clean?: boolean | null;
                    is_top_decile_sue?: boolean | null;
                    post_earnings_alpha_vs_spy?: number | null;
                    post_earnings_drift_pct?: number | null;
                    pre_earnings_20d_return_pct?: number | null;
                    quarters_analyzed_count?: number | null;
                    report_date?: string | null;
                    revenue_actual?: number | null;
                    revenue_estimated?: number | null;
                    revenue_surprise_pct?: number | null;
                    sector: string;
                    sloan_accrual_ratio?: number | null;
                    snapshot_date: string;
                    sue_score?: number | null;
                    target_consensus_price?: number | null;
                    target_consensus_upside_pct?: number | null;
                    ticker: string;
                };
                Update: {
                    actual_eps?: number | null;
                    analyst_buy_ratio_pct?: number | null;
                    analyst_consensus?: string | null;
                    analyst_coverage_count?: number | null;
                    created_at?: string | null;
                    days_since_earnings_report?: number | null;
                    eps_surprise?: number | null;
                    estimated_eps?: number | null;
                    has_extreme_pre_earnings_runup?: boolean | null;
                    has_sufficient_earnings_history?: boolean | null;
                    id?: string;
                    is_sloan_accrual_clean?: boolean | null;
                    is_top_decile_sue?: boolean | null;
                    post_earnings_alpha_vs_spy?: number | null;
                    post_earnings_drift_pct?: number | null;
                    pre_earnings_20d_return_pct?: number | null;
                    quarters_analyzed_count?: number | null;
                    report_date?: string | null;
                    revenue_actual?: number | null;
                    revenue_estimated?: number | null;
                    revenue_surprise_pct?: number | null;
                    sector?: string;
                    sloan_accrual_ratio?: number | null;
                    snapshot_date?: string;
                    sue_score?: number | null;
                    target_consensus_price?: number | null;
                    target_consensus_upside_pct?: number | null;
                    ticker?: string;
                };
                Relationships: [];
            };
            earnings_predictions: {
                Row: {
                    actual_direction: string | null;
                    actual_eps: number | null;
                    brier_score: number | null;
                    catalysts: Json | null;
                    close_price: number | null;
                    confidence: number;
                    conviction_score: number | null;
                    created_at: string;
                    eps_surprise: number | null;
                    estimated_eps: number | null;
                    expected_return_pct: number | null;
                    id: string;
                    is_correct: boolean | null;
                    model_name: string;
                    open_price: number | null;
                    predicted_direction: string;
                    prediction_date: string;
                    prompt_variant_tag: string | null;
                    rationale: string | null;
                    report_timing: string | null;
                    revenue_surprise_pct: number | null;
                    status: string;
                    sue_score: number | null;
                    target_date: string;
                    ticker: string;
                    updated_at: string;
                };
                ComputedFields: never;
                Insert: {
                    actual_direction?: string | null;
                    actual_eps?: number | null;
                    brier_score?: number | null;
                    catalysts?: Json | null;
                    close_price?: number | null;
                    confidence: number;
                    conviction_score?: number | null;
                    created_at?: string;
                    eps_surprise?: number | null;
                    estimated_eps?: number | null;
                    expected_return_pct?: number | null;
                    id?: string;
                    is_correct?: boolean | null;
                    model_name: string;
                    open_price?: number | null;
                    predicted_direction: string;
                    prediction_date: string;
                    prompt_variant_tag?: string | null;
                    rationale?: string | null;
                    report_timing?: string | null;
                    revenue_surprise_pct?: number | null;
                    status?: string;
                    sue_score?: number | null;
                    target_date: string;
                    ticker: string;
                    updated_at?: string;
                };
                Update: {
                    actual_direction?: string | null;
                    actual_eps?: number | null;
                    brier_score?: number | null;
                    catalysts?: Json | null;
                    close_price?: number | null;
                    confidence?: number;
                    conviction_score?: number | null;
                    created_at?: string;
                    eps_surprise?: number | null;
                    estimated_eps?: number | null;
                    expected_return_pct?: number | null;
                    id?: string;
                    is_correct?: boolean | null;
                    model_name?: string;
                    open_price?: number | null;
                    predicted_direction?: string;
                    prediction_date?: string;
                    prompt_variant_tag?: string | null;
                    rationale?: string | null;
                    report_timing?: string | null;
                    revenue_surprise_pct?: number | null;
                    status?: string;
                    sue_score?: number | null;
                    target_date?: string;
                    ticker?: string;
                    updated_at?: string;
                };
                Relationships: [];
            };
            feedback_requests: {
                Row: {
                    body: string;
                    created_at: string;
                    id: string;
                    ip_hash: string | null;
                    owner_key: string;
                };
                ComputedFields: never;
                Insert: {
                    body: string;
                    created_at?: string;
                    id?: string;
                    ip_hash?: string | null;
                    owner_key: string;
                };
                Update: {
                    body?: string;
                    created_at?: string;
                    id?: string;
                    ip_hash?: string | null;
                    owner_key?: string;
                };
                Relationships: [];
            };
            fred_series_cache: {
                Row: {
                    fetched_at: string;
                    frequency: string;
                    latest_date: string;
                    latest_value: number | null;
                    observations: NonNullable<Json>;
                    series_id: string;
                    title: string;
                    units: string;
                };
                ComputedFields: never;
                Insert: {
                    fetched_at?: string;
                    frequency?: string;
                    latest_date?: string;
                    latest_value?: number | null;
                    observations?: NonNullable<Json>;
                    series_id: string;
                    title?: string;
                    units?: string;
                };
                Update: {
                    fetched_at?: string;
                    frequency?: string;
                    latest_date?: string;
                    latest_value?: number | null;
                    observations?: NonNullable<Json>;
                    series_id?: string;
                    title?: string;
                    units?: string;
                };
                Relationships: [];
            };
            frontier_themes: {
                Row: {
                    catalysts: string;
                    created_at: string | null;
                    id: string;
                    portfolio_id: string;
                    rubric_score: number;
                    status: string;
                    theme_name: string;
                    thesis: string;
                    tickers: NonNullable<Json>;
                    updated_at: string | null;
                };
                ComputedFields: never;
                Insert: {
                    catalysts: string;
                    created_at?: string | null;
                    id?: string;
                    portfolio_id: string;
                    rubric_score?: number;
                    status?: string;
                    theme_name: string;
                    thesis: string;
                    tickers?: NonNullable<Json>;
                    updated_at?: string | null;
                };
                Update: {
                    catalysts?: string;
                    created_at?: string | null;
                    id?: string;
                    portfolio_id?: string;
                    rubric_score?: number;
                    status?: string;
                    theme_name?: string;
                    thesis?: string;
                    tickers?: NonNullable<Json>;
                    updated_at?: string | null;
                };
                Relationships: [
                    {
                        foreignKeyName: 'frontier_themes_portfolio_id_fkey';
                        columns: ['portfolio_id'];
                        isOneToOne: false;
                        referencedRelation: 'portfolios';
                        referencedColumns: ['id'];
                    },
                ];
            };
            future_forces: {
                Row: {
                    archetype: string;
                    audited_at: string | null;
                    catalyst_event: string;
                    conviction_score: number;
                    created_at: string | null;
                    force_title: string;
                    horizon_months: number;
                    id: string;
                    invalidation_reason: string | null;
                    invalidation_triggers: string;
                    portfolio_id: string | null;
                    status: string;
                    target_date: string | null;
                    thesis: string;
                    tickers: NonNullable<Json>;
                    transmission_mechanism: string | null;
                    updated_at: string | null;
                };
                ComputedFields: never;
                Insert: {
                    archetype: string;
                    audited_at?: string | null;
                    catalyst_event: string;
                    conviction_score?: number;
                    created_at?: string | null;
                    force_title: string;
                    horizon_months?: number;
                    id?: string;
                    invalidation_reason?: string | null;
                    invalidation_triggers: string;
                    portfolio_id?: string | null;
                    status?: string;
                    target_date?: string | null;
                    thesis: string;
                    tickers?: NonNullable<Json>;
                    transmission_mechanism?: string | null;
                    updated_at?: string | null;
                };
                Update: {
                    archetype?: string;
                    audited_at?: string | null;
                    catalyst_event?: string;
                    conviction_score?: number;
                    created_at?: string | null;
                    force_title?: string;
                    horizon_months?: number;
                    id?: string;
                    invalidation_reason?: string | null;
                    invalidation_triggers?: string;
                    portfolio_id?: string | null;
                    status?: string;
                    target_date?: string | null;
                    thesis?: string;
                    tickers?: NonNullable<Json>;
                    transmission_mechanism?: string | null;
                    updated_at?: string | null;
                };
                Relationships: [
                    {
                        foreignKeyName: 'future_forces_portfolio_id_fkey';
                        columns: ['portfolio_id'];
                        isOneToOne: false;
                        referencedRelation: 'portfolios';
                        referencedColumns: ['id'];
                    },
                ];
            };
            generated_newsletters: {
                Row: {
                    bullet_points: Json | null;
                    content: string;
                    created_at: string | null;
                    formatted_time: string | null;
                    id: string;
                    read_time_minutes: number | null;
                    session: string;
                    source_count: number | null;
                    summary: string;
                    title: string;
                };
                ComputedFields: never;
                Insert: {
                    bullet_points?: Json | null;
                    content: string;
                    created_at?: string | null;
                    formatted_time?: string | null;
                    id?: string;
                    read_time_minutes?: number | null;
                    session: string;
                    source_count?: number | null;
                    summary: string;
                    title: string;
                };
                Update: {
                    bullet_points?: Json | null;
                    content?: string;
                    created_at?: string | null;
                    formatted_time?: string | null;
                    id?: string;
                    read_time_minutes?: number | null;
                    session?: string;
                    source_count?: number | null;
                    summary?: string;
                    title?: string;
                };
                Relationships: [];
            };
            gov_contracts: {
                Row: {
                    agency_name: string | null;
                    award_amount: number;
                    award_date: string;
                    award_id: string;
                    contract_number: string | null;
                    country: string;
                    created_at: string;
                    currency: string;
                    description: string | null;
                    id: string;
                    raw_metadata: Json | null;
                    recipient_name: string;
                    source_url: string | null;
                };
                ComputedFields: never;
                Insert: {
                    agency_name?: string | null;
                    award_amount?: number;
                    award_date: string;
                    award_id: string;
                    contract_number?: string | null;
                    country: string;
                    created_at?: string;
                    currency?: string;
                    description?: string | null;
                    id?: string;
                    raw_metadata?: Json | null;
                    recipient_name: string;
                    source_url?: string | null;
                };
                Update: {
                    agency_name?: string | null;
                    award_amount?: number;
                    award_date?: string;
                    award_id?: string;
                    contract_number?: string | null;
                    country?: string;
                    created_at?: string;
                    currency?: string;
                    description?: string | null;
                    id?: string;
                    raw_metadata?: Json | null;
                    recipient_name?: string;
                    source_url?: string | null;
                };
                Relationships: [];
            };
            gov_macro_liquidity: {
                Row: {
                    created_at: string;
                    debt_held_public: number | null;
                    id: string;
                    intragov_holdings: number | null;
                    monthly_deficit_surplus: number | null;
                    raw_metadata: Json | null;
                    record_date: string;
                    tga_balance: number | null;
                    tot_pub_debt: number | null;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string;
                    debt_held_public?: number | null;
                    id?: string;
                    intragov_holdings?: number | null;
                    monthly_deficit_surplus?: number | null;
                    raw_metadata?: Json | null;
                    record_date: string;
                    tga_balance?: number | null;
                    tot_pub_debt?: number | null;
                };
                Update: {
                    created_at?: string;
                    debt_held_public?: number | null;
                    id?: string;
                    intragov_holdings?: number | null;
                    monthly_deficit_surplus?: number | null;
                    raw_metadata?: Json | null;
                    record_date?: string;
                    tga_balance?: number | null;
                    tot_pub_debt?: number | null;
                };
                Relationships: [];
            };
            guest_budget_daily: {
                Row: {
                    backtests: number;
                    day: string;
                    live_weeks: number;
                };
                ComputedFields: never;
                Insert: {
                    backtests?: number;
                    day: string;
                    live_weeks?: number;
                };
                Update: {
                    backtests?: number;
                    day?: string;
                    live_weeks?: number;
                };
                Relationships: [];
            };
            guest_daily_usage: {
                Row: {
                    chat_messages: number;
                    compiles: number;
                    guest_id: string;
                    updated_at: string;
                    usage_day: string;
                };
                ComputedFields: never;
                Insert: {
                    chat_messages?: number;
                    compiles?: number;
                    guest_id: string;
                    updated_at?: string;
                    usage_day: string;
                };
                Update: {
                    chat_messages?: number;
                    compiles?: number;
                    guest_id?: string;
                    updated_at?: string;
                    usage_day?: string;
                };
                Relationships: [
                    {
                        foreignKeyName: 'guest_daily_usage_guest_id_fkey';
                        columns: ['guest_id'];
                        isOneToOne: false;
                        referencedRelation: 'guest_sessions';
                        referencedColumns: ['id'];
                    },
                ];
            };
            guest_sessions: {
                Row: {
                    block_reason: string | null;
                    blocked_at: string | null;
                    created_at: string;
                    fp_hash: string | null;
                    id: string;
                    ip_hash: string | null;
                    is_blocked: boolean;
                    last_seen_at: string;
                    token_hash: string;
                };
                ComputedFields: never;
                Insert: {
                    block_reason?: string | null;
                    blocked_at?: string | null;
                    created_at?: string;
                    fp_hash?: string | null;
                    id: string;
                    ip_hash?: string | null;
                    is_blocked?: boolean;
                    last_seen_at?: string;
                    token_hash: string;
                };
                Update: {
                    block_reason?: string | null;
                    blocked_at?: string | null;
                    created_at?: string;
                    fp_hash?: string | null;
                    id?: string;
                    ip_hash?: string | null;
                    is_blocked?: boolean;
                    last_seen_at?: string;
                    token_hash?: string;
                };
                Relationships: [];
            };
            ingestion_logs: {
                Row: {
                    created_at: string | null;
                    id: string;
                    log_blob: string;
                    run_date: string;
                    run_id: string;
                    run_number: number;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string | null;
                    id?: string;
                    log_blob: string;
                    run_date: string;
                    run_id: string;
                    run_number: number;
                };
                Update: {
                    created_at?: string | null;
                    id?: string;
                    log_blob?: string;
                    run_date?: string;
                    run_id?: string;
                    run_number?: number;
                };
                Relationships: [];
            };
            insider_trades: {
                Row: {
                    created_at: string;
                    filing_date: string;
                    id: string;
                    price: number;
                    reporting_name: string;
                    securities_owned: number | null;
                    securities_transacted: number;
                    source_url: string | null;
                    symbol: string;
                    total_value: number;
                    transaction_date: string;
                    transaction_type: string;
                    type_of_owner: string | null;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string;
                    filing_date: string;
                    id?: string;
                    price?: number;
                    reporting_name: string;
                    securities_owned?: number | null;
                    securities_transacted?: number;
                    source_url?: string | null;
                    symbol: string;
                    total_value?: number;
                    transaction_date: string;
                    transaction_type: string;
                    type_of_owner?: string | null;
                };
                Update: {
                    created_at?: string;
                    filing_date?: string;
                    id?: string;
                    price?: number;
                    reporting_name?: string;
                    securities_owned?: number | null;
                    securities_transacted?: number;
                    source_url?: string | null;
                    symbol?: string;
                    total_value?: number;
                    transaction_date?: string;
                    transaction_type?: string;
                    type_of_owner?: string | null;
                };
                Relationships: [];
            };
            institutional_whale_stakes: {
                Row: {
                    accepted_date: string | null;
                    created_at: string;
                    filer_cik: string | null;
                    filer_name: string;
                    filing_date: string;
                    filing_type: string;
                    id: string;
                    is_exit: boolean;
                    percent_of_class: number;
                    raw_metadata: Json | null;
                    reporting_type: string | null;
                    shares_beneficially_owned: number;
                    source_url: string | null;
                    symbol: string;
                };
                ComputedFields: never;
                Insert: {
                    accepted_date?: string | null;
                    created_at?: string;
                    filer_cik?: string | null;
                    filer_name: string;
                    filing_date: string;
                    filing_type?: string;
                    id?: string;
                    is_exit?: boolean;
                    percent_of_class?: number;
                    raw_metadata?: Json | null;
                    reporting_type?: string | null;
                    shares_beneficially_owned?: number;
                    source_url?: string | null;
                    symbol: string;
                };
                Update: {
                    accepted_date?: string | null;
                    created_at?: string;
                    filer_cik?: string | null;
                    filer_name?: string;
                    filing_date?: string;
                    filing_type?: string;
                    id?: string;
                    is_exit?: boolean;
                    percent_of_class?: number;
                    raw_metadata?: Json | null;
                    reporting_type?: string | null;
                    shares_beneficially_owned?: number;
                    source_url?: string | null;
                    symbol?: string;
                };
                Relationships: [];
            };
            intraday_market_news: {
                Row: {
                    created_at: string | null;
                    event_timestamp: string;
                    headline: string;
                    id: string;
                    jev_choice: string;
                    jev_confidence: number;
                    metadata: NonNullable<Json>;
                    source: string;
                    source_id_hash: string;
                    summary: string | null;
                    tickers: Json | null;
                    url: string | null;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string | null;
                    event_timestamp: string;
                    headline: string;
                    id?: string;
                    jev_choice?: string;
                    jev_confidence: number;
                    metadata?: NonNullable<Json>;
                    source: string;
                    source_id_hash: string;
                    summary?: string | null;
                    tickers?: Json | null;
                    url?: string | null;
                };
                Update: {
                    created_at?: string | null;
                    event_timestamp?: string;
                    headline?: string;
                    id?: string;
                    jev_choice?: string;
                    jev_confidence?: number;
                    metadata?: NonNullable<Json>;
                    source?: string;
                    source_id_hash?: string;
                    summary?: string | null;
                    tickers?: Json | null;
                    url?: string | null;
                };
                Relationships: [];
            };
            intraday_news_raw: {
                Row: {
                    author: string | null;
                    body: string;
                    content_hash: string;
                    created_at: string;
                    fetched_at: string;
                    id: string;
                    metadata: NonNullable<Json>;
                    run_id: string | null;
                    source: string;
                    source_id_hash: string;
                    url: string | null;
                };
                ComputedFields: never;
                Insert: {
                    author?: string | null;
                    body: string;
                    content_hash: string;
                    created_at?: string;
                    fetched_at?: string;
                    id?: string;
                    metadata?: NonNullable<Json>;
                    run_id?: string | null;
                    source: string;
                    source_id_hash: string;
                    url?: string | null;
                };
                Update: {
                    author?: string | null;
                    body?: string;
                    content_hash?: string;
                    created_at?: string;
                    fetched_at?: string;
                    id?: string;
                    metadata?: NonNullable<Json>;
                    run_id?: string | null;
                    source?: string;
                    source_id_hash?: string;
                    url?: string | null;
                };
                Relationships: [
                    {
                        foreignKeyName: 'intraday_news_raw_run_id_fkey';
                        columns: ['run_id'];
                        isOneToOne: false;
                        referencedRelation: 'research_runs';
                        referencedColumns: ['run_id'];
                    },
                ];
            };
            ledger_anchor_batches: {
                Row: {
                    anchor_address: string;
                    anchored_at: string;
                    batch_root: string;
                    block_number: number | null;
                    block_timestamp: string | null;
                    chain_id: number;
                    id: string;
                    item_count: number;
                    nonce: number;
                    payload_json: NonNullable<Json>;
                    payload_kind: string;
                    prev_batch_root: string | null;
                    raw_tx_hex: string | null;
                    status: string;
                    tx_hash: string;
                };
                ComputedFields: never;
                Insert: {
                    anchor_address: string;
                    anchored_at?: string;
                    batch_root: string;
                    block_number?: number | null;
                    block_timestamp?: string | null;
                    chain_id?: number;
                    id?: string;
                    item_count?: number;
                    nonce: number;
                    payload_json: NonNullable<Json>;
                    payload_kind?: string;
                    prev_batch_root?: string | null;
                    raw_tx_hex?: string | null;
                    status?: string;
                    tx_hash: string;
                };
                Update: {
                    anchor_address?: string;
                    anchored_at?: string;
                    batch_root?: string;
                    block_number?: number | null;
                    block_timestamp?: string | null;
                    chain_id?: number;
                    id?: string;
                    item_count?: number;
                    nonce?: number;
                    payload_json?: NonNullable<Json>;
                    payload_kind?: string;
                    prev_batch_root?: string | null;
                    raw_tx_hex?: string | null;
                    status?: string;
                    tx_hash?: string;
                };
                Relationships: [];
            };
            ledger_anchor_items: {
                Row: {
                    anchor_lag_seconds: number;
                    batch_id: string;
                    block_timestamp: string;
                    content_key: string;
                    created_at: string;
                    executed_at: string;
                    id: string;
                    is_delayed: boolean;
                    item_hash: string;
                    kind: string;
                    nonce: number;
                    owner_id: string;
                    portfolio_id: string;
                    reasoning_sha256: string | null;
                    ref_item_hash: string | null;
                    trade_id: string | null;
                    tx_hash: string;
                };
                ComputedFields: never;
                Insert: {
                    anchor_lag_seconds: number;
                    batch_id: string;
                    block_timestamp: string;
                    content_key: string;
                    created_at?: string;
                    executed_at: string;
                    id?: string;
                    is_delayed?: boolean;
                    item_hash: string;
                    kind?: string;
                    nonce: number;
                    owner_id: string;
                    portfolio_id: string;
                    reasoning_sha256?: string | null;
                    ref_item_hash?: string | null;
                    trade_id?: string | null;
                    tx_hash: string;
                };
                Update: {
                    anchor_lag_seconds?: number;
                    batch_id?: string;
                    block_timestamp?: string;
                    content_key?: string;
                    created_at?: string;
                    executed_at?: string;
                    id?: string;
                    is_delayed?: boolean;
                    item_hash?: string;
                    kind?: string;
                    nonce?: number;
                    owner_id?: string;
                    portfolio_id?: string;
                    reasoning_sha256?: string | null;
                    ref_item_hash?: string | null;
                    trade_id?: string | null;
                    tx_hash?: string;
                };
                Relationships: [
                    {
                        foreignKeyName: 'ledger_anchor_items_batch_id_fkey';
                        columns: ['batch_id'];
                        isOneToOne: false;
                        referencedRelation: 'ledger_anchor_batches';
                        referencedColumns: ['id'];
                    },
                ];
            };
            ledger_anchor_outbox: {
                Row: {
                    attempts: number;
                    claimed_at: string | null;
                    content_key: string;
                    created_at: string;
                    executed_at: string;
                    id: string;
                    kind: string;
                    last_error: string | null;
                    owner_id: string;
                    portfolio_id: string;
                    price: number;
                    quantity: number;
                    realized_pnl: number | null;
                    reason: string | null;
                    reasoning_sha256: string | null;
                    ref_content_key: string | null;
                    signal: string;
                    status: string;
                    ticker: string;
                    trade_id: string | null;
                };
                ComputedFields: never;
                Insert: {
                    attempts?: number;
                    claimed_at?: string | null;
                    content_key: string;
                    created_at?: string;
                    executed_at: string;
                    id?: string;
                    kind?: string;
                    last_error?: string | null;
                    owner_id: string;
                    portfolio_id: string;
                    price: number;
                    quantity: number;
                    realized_pnl?: number | null;
                    reason?: string | null;
                    reasoning_sha256?: string | null;
                    ref_content_key?: string | null;
                    signal: string;
                    status?: string;
                    ticker: string;
                    trade_id?: string | null;
                };
                Update: {
                    attempts?: number;
                    claimed_at?: string | null;
                    content_key?: string;
                    created_at?: string;
                    executed_at?: string;
                    id?: string;
                    kind?: string;
                    last_error?: string | null;
                    owner_id?: string;
                    portfolio_id?: string;
                    price?: number;
                    quantity?: number;
                    realized_pnl?: number | null;
                    reason?: string | null;
                    reasoning_sha256?: string | null;
                    ref_content_key?: string | null;
                    signal?: string;
                    status?: string;
                    ticker?: string;
                    trade_id?: string | null;
                };
                Relationships: [];
            };
            ledger_reconciliation_receipts: {
                Row: {
                    audited_at: string;
                    dataset_source: string;
                    date_window: string;
                    hold_handling: string;
                    id: string;
                    metrics: NonNullable<Json>;
                    oracle_engine: string;
                    passed: boolean | null;
                    return_basis: string;
                    sample_size: number;
                    slippage_bps: number | null;
                    subject_key: string;
                    subject_label: string;
                };
                ComputedFields: never;
                Insert: {
                    audited_at?: string;
                    dataset_source: string;
                    date_window?: string;
                    hold_handling?: string;
                    id?: string;
                    metrics?: NonNullable<Json>;
                    oracle_engine: string;
                    passed?: boolean | null;
                    return_basis?: string;
                    sample_size?: number;
                    slippage_bps?: number | null;
                    subject_key: string;
                    subject_label?: string;
                };
                Update: {
                    audited_at?: string;
                    dataset_source?: string;
                    date_window?: string;
                    hold_handling?: string;
                    id?: string;
                    metrics?: NonNullable<Json>;
                    oracle_engine?: string;
                    passed?: boolean | null;
                    return_basis?: string;
                    sample_size?: number;
                    slippage_bps?: number | null;
                    subject_key?: string;
                    subject_label?: string;
                };
                Relationships: [];
            };
            llm_abuse_strikes: {
                Row: {
                    actor_key: string;
                    created_at: string;
                    fp_hash: string | null;
                    id: number;
                    ip_hash: string | null;
                    reason: string;
                    surface: string;
                };
                ComputedFields: never;
                Insert: {
                    actor_key: string;
                    created_at?: string;
                    fp_hash?: string | null;
                    id?: number;
                    ip_hash?: string | null;
                    reason?: string;
                    surface: string;
                };
                Update: {
                    actor_key?: string;
                    created_at?: string;
                    fp_hash?: string | null;
                    id?: number;
                    ip_hash?: string | null;
                    reason?: string;
                    surface?: string;
                };
                Relationships: [];
            };
            llm_reasoning_logs: {
                Row: {
                    created_at: string | null;
                    id: string;
                    metadata: Json | null;
                    model_name: string;
                    model_provider: string;
                    prompt: NonNullable<Json>;
                    response: Json | null;
                    task_type: string;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string | null;
                    id?: string;
                    metadata?: Json | null;
                    model_name: string;
                    model_provider: string;
                    prompt: NonNullable<Json>;
                    response?: Json | null;
                    task_type: string;
                };
                Update: {
                    created_at?: string | null;
                    id?: string;
                    metadata?: Json | null;
                    model_name?: string;
                    model_provider?: string;
                    prompt?: NonNullable<Json>;
                    response?: Json | null;
                    task_type?: string;
                };
                Relationships: [];
            };
            live_trader_bars: {
                Row: {
                    bar_time: string;
                    close: number;
                    created_at: string;
                    high: number;
                    low: number;
                    open: number;
                    ticker: string;
                    volume: number;
                };
                ComputedFields: never;
                Insert: {
                    bar_time: string;
                    close: number;
                    created_at?: string;
                    high: number;
                    low: number;
                    open: number;
                    ticker: string;
                    volume?: number;
                };
                Update: {
                    bar_time?: string;
                    close?: number;
                    created_at?: string;
                    high?: number;
                    low?: number;
                    open?: number;
                    ticker?: string;
                    volume?: number;
                };
                Relationships: [];
            };
            market_barometer_history: {
                Row: {
                    constituents_data: Json | null;
                    date: string;
                    earnings_surprise_momentum: number | null;
                    forward_pe: number | null;
                    pb_ratio: number | null;
                    pe_ratio: number | null;
                    pfcf_ratio: number | null;
                    ps_ratio: number | null;
                    updated_at: string | null;
                };
                ComputedFields: never;
                Insert: {
                    constituents_data?: Json | null;
                    date: string;
                    earnings_surprise_momentum?: number | null;
                    forward_pe?: number | null;
                    pb_ratio?: number | null;
                    pe_ratio?: number | null;
                    pfcf_ratio?: number | null;
                    ps_ratio?: number | null;
                    updated_at?: string | null;
                };
                Update: {
                    constituents_data?: Json | null;
                    date?: string;
                    earnings_surprise_momentum?: number | null;
                    forward_pe?: number | null;
                    pb_ratio?: number | null;
                    pe_ratio?: number | null;
                    pfcf_ratio?: number | null;
                    ps_ratio?: number | null;
                    updated_at?: string | null;
                };
                Relationships: [];
            };
            market_data_cache: {
                Row: {
                    fetched_at: string | null;
                    market_cap: number;
                    price: number;
                    regime_flag: string | null;
                    stdev_pct: number | null;
                    ticker: string;
                    today_pct_change: number | null;
                };
                ComputedFields: never;
                Insert: {
                    fetched_at?: string | null;
                    market_cap: number;
                    price: number;
                    regime_flag?: string | null;
                    stdev_pct?: number | null;
                    ticker: string;
                    today_pct_change?: number | null;
                };
                Update: {
                    fetched_at?: string | null;
                    market_cap?: number;
                    price?: number;
                    regime_flag?: string | null;
                    stdev_pct?: number | null;
                    ticker?: string;
                    today_pct_change?: number | null;
                };
                Relationships: [];
            };
            market_feeling: {
                Row: {
                    attempts_summary: Json | null;
                    confidence_score: number | null;
                    created_at: string | null;
                    id: string;
                    input_tokens: number | null;
                    lessons_incorporated: number | null;
                    market_direction: string | null;
                    memories_incorporated: number | null;
                    model_used: string | null;
                    news_summary: string | null;
                    output_tokens: number | null;
                    owner_id: string;
                    primary_concern: string | null;
                    processing_time_ms: number | null;
                    secondary_concern: string | null;
                    sentiment_emoji: string | null;
                    sentiment_label: string;
                    ticker: string;
                    trades_summary: Json | null;
                    updated_at: string | null;
                    why_explanation: string | null;
                };
                ComputedFields: never;
                Insert: {
                    attempts_summary?: Json | null;
                    confidence_score?: number | null;
                    created_at?: string | null;
                    id?: string;
                    input_tokens?: number | null;
                    lessons_incorporated?: number | null;
                    market_direction?: string | null;
                    memories_incorporated?: number | null;
                    model_used?: string | null;
                    news_summary?: string | null;
                    output_tokens?: number | null;
                    owner_id?: string;
                    primary_concern?: string | null;
                    processing_time_ms?: number | null;
                    secondary_concern?: string | null;
                    sentiment_emoji?: string | null;
                    sentiment_label: string;
                    ticker?: string;
                    trades_summary?: Json | null;
                    updated_at?: string | null;
                    why_explanation?: string | null;
                };
                Update: {
                    attempts_summary?: Json | null;
                    confidence_score?: number | null;
                    created_at?: string | null;
                    id?: string;
                    input_tokens?: number | null;
                    lessons_incorporated?: number | null;
                    market_direction?: string | null;
                    memories_incorporated?: number | null;
                    model_used?: string | null;
                    news_summary?: string | null;
                    output_tokens?: number | null;
                    owner_id?: string;
                    primary_concern?: string | null;
                    processing_time_ms?: number | null;
                    secondary_concern?: string | null;
                    sentiment_emoji?: string | null;
                    sentiment_label?: string;
                    ticker?: string;
                    trades_summary?: Json | null;
                    updated_at?: string | null;
                    why_explanation?: string | null;
                };
                Relationships: [];
            };
            max_pain_chains: {
                Row: {
                    captured_at: string;
                    expiration: string;
                    id: string;
                    n_contracts: number;
                    n_strikes: number;
                    oi_by_strike: NonNullable<Json>;
                    open_interest_date: string | null;
                    source: string;
                    strike: number;
                    ticker: string;
                };
                ComputedFields: never;
                Insert: {
                    captured_at?: string;
                    expiration: string;
                    id?: string;
                    n_contracts: number;
                    n_strikes: number;
                    oi_by_strike: NonNullable<Json>;
                    open_interest_date?: string | null;
                    source?: string;
                    strike: number;
                    ticker: string;
                };
                Update: {
                    captured_at?: string;
                    expiration?: string;
                    id?: string;
                    n_contracts?: number;
                    n_strikes?: number;
                    oi_by_strike?: NonNullable<Json>;
                    open_interest_date?: string | null;
                    source?: string;
                    strike?: number;
                    ticker?: string;
                };
                Relationships: [];
            };
            max_pain_snapshots: {
                Row: {
                    captured_at: string;
                    discount_pct: number | null;
                    entry_price: number | null;
                    exit_reason: string | null;
                    expiration: string | null;
                    id: string;
                    jev_choice: string | null;
                    jev_confidence: number | null;
                    n_contracts: number | null;
                    n_strikes: number | null;
                    oi_age_days: number | null;
                    oi_date: string | null;
                    outcome: string;
                    phase: string;
                    portfolio_id: string;
                    put_call_oi_ratio: number | null;
                    session_date: string;
                    should_exit: boolean | null;
                    skip_reason: string | null;
                    source: string | null;
                    spot: number | null;
                    strike: number | null;
                    tick_key: string;
                    ticker: string;
                    trade_id: string | null;
                };
                ComputedFields: never;
                Insert: {
                    captured_at?: string;
                    discount_pct?: number | null;
                    entry_price?: number | null;
                    exit_reason?: string | null;
                    expiration?: string | null;
                    id?: string;
                    jev_choice?: string | null;
                    jev_confidence?: number | null;
                    n_contracts?: number | null;
                    n_strikes?: number | null;
                    oi_age_days?: number | null;
                    oi_date?: string | null;
                    outcome: string;
                    phase: string;
                    portfolio_id: string;
                    put_call_oi_ratio?: number | null;
                    session_date: string;
                    should_exit?: boolean | null;
                    skip_reason?: string | null;
                    source?: string | null;
                    spot?: number | null;
                    strike?: number | null;
                    tick_key: string;
                    ticker: string;
                    trade_id?: string | null;
                };
                Update: {
                    captured_at?: string;
                    discount_pct?: number | null;
                    entry_price?: number | null;
                    exit_reason?: string | null;
                    expiration?: string | null;
                    id?: string;
                    jev_choice?: string | null;
                    jev_confidence?: number | null;
                    n_contracts?: number | null;
                    n_strikes?: number | null;
                    oi_age_days?: number | null;
                    oi_date?: string | null;
                    outcome?: string;
                    phase?: string;
                    portfolio_id?: string;
                    put_call_oi_ratio?: number | null;
                    session_date?: string;
                    should_exit?: boolean | null;
                    skip_reason?: string | null;
                    source?: string | null;
                    spot?: number | null;
                    strike?: number | null;
                    tick_key?: string;
                    ticker?: string;
                    trade_id?: string | null;
                };
                Relationships: [
                    {
                        foreignKeyName: 'max_pain_snapshots_portfolio_id_fkey';
                        columns: ['portfolio_id'];
                        isOneToOne: false;
                        referencedRelation: 'portfolios';
                        referencedColumns: ['id'];
                    },
                    {
                        foreignKeyName: 'max_pain_snapshots_trade_id_fkey';
                        columns: ['trade_id'];
                        isOneToOne: false;
                        referencedRelation: 'trades';
                        referencedColumns: ['id'];
                    },
                ];
            };
            memories: {
                Row: {
                    content: string;
                    created_at: string | null;
                    embedding: string | null;
                    id: string;
                    importance_score: number | null;
                    memory_type: string | null;
                    metadata: Json | null;
                    parent_id: string | null;
                    relationship_type: string | null;
                    relevance_score: number | null;
                    status: string | null;
                    target_date: string | null;
                };
                ComputedFields: never;
                Insert: {
                    content: string;
                    created_at?: string | null;
                    embedding?: string | null;
                    id?: string;
                    importance_score?: number | null;
                    memory_type?: string | null;
                    metadata?: Json | null;
                    parent_id?: string | null;
                    relationship_type?: string | null;
                    relevance_score?: number | null;
                    status?: string | null;
                    target_date?: string | null;
                };
                Update: {
                    content?: string;
                    created_at?: string | null;
                    embedding?: string | null;
                    id?: string;
                    importance_score?: number | null;
                    memory_type?: string | null;
                    metadata?: Json | null;
                    parent_id?: string | null;
                    relationship_type?: string | null;
                    relevance_score?: number | null;
                    status?: string | null;
                    target_date?: string | null;
                };
                Relationships: [
                    {
                        foreignKeyName: 'memories_parent_id_fkey';
                        columns: ['parent_id'];
                        isOneToOne: false;
                        referencedRelation: 'memories';
                        referencedColumns: ['id'];
                    },
                ];
            };
            monid_fetch_ledger: {
                Row: {
                    canonical_url: string;
                    first_seen: string;
                    lane: string;
                    last_seen: string;
                    reserved_at: string | null;
                    spent_at: string | null;
                    state: string;
                };
                ComputedFields: never;
                Insert: {
                    canonical_url: string;
                    first_seen?: string;
                    lane: string;
                    last_seen?: string;
                    reserved_at?: string | null;
                    spent_at?: string | null;
                    state: string;
                };
                Update: {
                    canonical_url?: string;
                    first_seen?: string;
                    lane?: string;
                    last_seen?: string;
                    reserved_at?: string | null;
                    spent_at?: string | null;
                    state?: string;
                };
                Relationships: [];
            };
            monid_lane_state: {
                Row: {
                    halt_reason: string | null;
                    halted_at: string | null;
                    lane: string;
                    last_attempt_at: string | null;
                    last_papers_at: string | null;
                    last_prune_at: string | null;
                    last_store_at: string | null;
                    pause_streak: number;
                    paused_until: string | null;
                    updated_at: string;
                    zero_insert_streak: number;
                };
                ComputedFields: never;
                Insert: {
                    halt_reason?: string | null;
                    halted_at?: string | null;
                    lane: string;
                    last_attempt_at?: string | null;
                    last_papers_at?: string | null;
                    last_prune_at?: string | null;
                    last_store_at?: string | null;
                    pause_streak?: number;
                    paused_until?: string | null;
                    updated_at?: string;
                    zero_insert_streak?: number;
                };
                Update: {
                    halt_reason?: string | null;
                    halted_at?: string | null;
                    lane?: string;
                    last_attempt_at?: string | null;
                    last_papers_at?: string | null;
                    last_prune_at?: string | null;
                    last_store_at?: string | null;
                    pause_streak?: number;
                    paused_until?: string | null;
                    updated_at?: string;
                    zero_insert_streak?: number;
                };
                Relationships: [];
            };
            newsletter_company_mentions: {
                Row: {
                    created_at: string;
                    id: string;
                    newsletter_id: string;
                    research_report_id: string | null;
                    ticker: string;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string;
                    id?: string;
                    newsletter_id: string;
                    research_report_id?: string | null;
                    ticker: string;
                };
                Update: {
                    created_at?: string;
                    id?: string;
                    newsletter_id?: string;
                    research_report_id?: string | null;
                    ticker?: string;
                };
                Relationships: [
                    {
                        foreignKeyName: 'newsletter_company_mentions_newsletter_id_fkey';
                        columns: ['newsletter_id'];
                        isOneToOne: false;
                        referencedRelation: 'generated_newsletters';
                        referencedColumns: ['id'];
                    },
                    {
                        foreignKeyName: 'newsletter_company_mentions_research_report_id_fkey';
                        columns: ['research_report_id'];
                        isOneToOne: false;
                        referencedRelation: 'company_research_reports';
                        referencedColumns: ['id'];
                    },
                ];
            };
            newsletter_snapshots: {
                Row: {
                    chunk_hash: string;
                    content: string;
                    date: string;
                    id: string;
                    ingested_at: string | null;
                    sender: string;
                    source_id: string;
                    subject: string;
                };
                ComputedFields: never;
                Insert: {
                    chunk_hash: string;
                    content: string;
                    date: string;
                    id?: string;
                    ingested_at?: string | null;
                    sender: string;
                    source_id: string;
                    subject: string;
                };
                Update: {
                    chunk_hash?: string;
                    content?: string;
                    date?: string;
                    id?: string;
                    ingested_at?: string | null;
                    sender?: string;
                    source_id?: string;
                    subject?: string;
                };
                Relationships: [];
            };
            options_data_cache: {
                Row: {
                    contracts: NonNullable<Json>;
                    fetched_at: string | null;
                    metrics: NonNullable<Json>;
                    ticker: string;
                };
                ComputedFields: never;
                Insert: {
                    contracts?: NonNullable<Json>;
                    fetched_at?: string | null;
                    metrics?: NonNullable<Json>;
                    ticker: string;
                };
                Update: {
                    contracts?: NonNullable<Json>;
                    fetched_at?: string | null;
                    metrics?: NonNullable<Json>;
                    ticker?: string;
                };
                Relationships: [];
            };
            order_attestations: {
                Row: {
                    activity_id: string | null;
                    attempts: number;
                    attest_qty: number;
                    client_order_id: string;
                    duplicate_of: string | null;
                    filled_at: string | null;
                    filled_price: number | null;
                    filled_qty: number | null;
                    id: string;
                    kind: string;
                    ledger_signal: string | null;
                    order_id: string | null;
                    raw: Json | null;
                    refreshed_at: string;
                    side: string;
                    status: string;
                    submitted_at: string | null;
                    symbol: string;
                    trade_id: string | null;
                    venue: string;
                    venue_account: string | null;
                };
                ComputedFields: never;
                Insert: {
                    activity_id?: string | null;
                    attempts?: number;
                    attest_qty?: number;
                    client_order_id: string;
                    duplicate_of?: string | null;
                    filled_at?: string | null;
                    filled_price?: number | null;
                    filled_qty?: number | null;
                    id?: string;
                    kind?: string;
                    ledger_signal?: string | null;
                    order_id?: string | null;
                    raw?: Json | null;
                    refreshed_at?: string;
                    side: string;
                    status: string;
                    submitted_at?: string | null;
                    symbol: string;
                    trade_id?: string | null;
                    venue?: string;
                    venue_account?: string | null;
                };
                Update: {
                    activity_id?: string | null;
                    attempts?: number;
                    attest_qty?: number;
                    client_order_id?: string;
                    duplicate_of?: string | null;
                    filled_at?: string | null;
                    filled_price?: number | null;
                    filled_qty?: number | null;
                    id?: string;
                    kind?: string;
                    ledger_signal?: string | null;
                    order_id?: string | null;
                    raw?: Json | null;
                    refreshed_at?: string;
                    side?: string;
                    status?: string;
                    submitted_at?: string | null;
                    symbol?: string;
                    trade_id?: string | null;
                    venue?: string;
                    venue_account?: string | null;
                };
                Relationships: [
                    {
                        foreignKeyName: 'order_attestations_trade_id_fkey';
                        columns: ['trade_id'];
                        isOneToOne: false;
                        referencedRelation: 'trades';
                        referencedColumns: ['id'];
                    },
                ];
            };
            portfolio_model_epochs: {
                Row: {
                    created_at: string;
                    ended_at: string | null;
                    id: string;
                    model_id: string;
                    portfolio_id: string;
                    provider_revision: string | null;
                    started_at: string;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string;
                    ended_at?: string | null;
                    id?: string;
                    model_id: string;
                    portfolio_id: string;
                    provider_revision?: string | null;
                    started_at: string;
                };
                Update: {
                    created_at?: string;
                    ended_at?: string | null;
                    id?: string;
                    model_id?: string;
                    portfolio_id?: string;
                    provider_revision?: string | null;
                    started_at?: string;
                };
                Relationships: [
                    {
                        foreignKeyName: 'portfolio_model_epochs_portfolio_id_fkey';
                        columns: ['portfolio_id'];
                        isOneToOne: false;
                        referencedRelation: 'portfolios';
                        referencedColumns: ['id'];
                    },
                ];
            };
            portfolio_performance: {
                Row: {
                    available_funds: number | null;
                    buying_power: number;
                    cash_balance: number;
                    created_at: string;
                    date: string;
                    excess_liquidity: number | null;
                    id: string;
                    initial_margin_req: number | null;
                    maintenance_margin_req: number | null;
                    open_equity: number | null;
                    portfolio_id: string;
                    realized: number | null;
                    sma: number;
                    total_equity: number;
                };
                ComputedFields: never;
                Insert: {
                    available_funds?: number | null;
                    buying_power: number;
                    cash_balance: number;
                    created_at?: string;
                    date?: string;
                    excess_liquidity?: number | null;
                    id?: string;
                    initial_margin_req?: number | null;
                    maintenance_margin_req?: number | null;
                    open_equity?: number | null;
                    portfolio_id: string;
                    realized?: number | null;
                    sma: number;
                    total_equity: number;
                };
                Update: {
                    available_funds?: number | null;
                    buying_power?: number;
                    cash_balance?: number;
                    created_at?: string;
                    date?: string;
                    excess_liquidity?: number | null;
                    id?: string;
                    initial_margin_req?: number | null;
                    maintenance_margin_req?: number | null;
                    open_equity?: number | null;
                    portfolio_id?: string;
                    realized?: number | null;
                    sma?: number;
                    total_equity?: number;
                };
                Relationships: [
                    {
                        foreignKeyName: 'portfolio_performance_portfolio_id_fkey';
                        columns: ['portfolio_id'];
                        isOneToOne: false;
                        referencedRelation: 'portfolios';
                        referencedColumns: ['id'];
                    },
                ];
            };
            portfolio_positions: {
                Row: {
                    average_cost_basis: number;
                    id: string;
                    last_updated_at: string;
                    portfolio_id: string;
                    quantity: number;
                    ticker: string;
                };
                ComputedFields: never;
                Insert: {
                    average_cost_basis: number;
                    id?: string;
                    last_updated_at?: string;
                    portfolio_id: string;
                    quantity: number;
                    ticker: string;
                };
                Update: {
                    average_cost_basis?: number;
                    id?: string;
                    last_updated_at?: string;
                    portfolio_id?: string;
                    quantity?: number;
                    ticker?: string;
                };
                Relationships: [
                    {
                        foreignKeyName: 'portfolio_positions_portfolio_id_fkey';
                        columns: ['portfolio_id'];
                        isOneToOne: false;
                        referencedRelation: 'portfolios';
                        referencedColumns: ['id'];
                    },
                ];
            };
            portfolio_trust_audit_history: {
                Row: {
                    alpaca_match_pct: number;
                    computed_at: string;
                    days_needed: number | null;
                    excess_return_pct: number;
                    live_days: number;
                    p_seq: number;
                    portfolio_id: string;
                    q_bh: number;
                    session_date: string;
                    total_trades: number;
                    trust_rank: number;
                    verdict: string;
                };
                ComputedFields: never;
                Insert: {
                    alpaca_match_pct?: number;
                    computed_at?: string;
                    days_needed?: number | null;
                    excess_return_pct?: number;
                    live_days?: number;
                    p_seq?: number;
                    portfolio_id: string;
                    q_bh?: number;
                    session_date: string;
                    total_trades?: number;
                    trust_rank: number;
                    verdict: string;
                };
                Update: {
                    alpaca_match_pct?: number;
                    computed_at?: string;
                    days_needed?: number | null;
                    excess_return_pct?: number;
                    live_days?: number;
                    p_seq?: number;
                    portfolio_id?: string;
                    q_bh?: number;
                    session_date?: string;
                    total_trades?: number;
                    trust_rank?: number;
                    verdict?: string;
                };
                Relationships: [
                    {
                        foreignKeyName: 'portfolio_trust_audit_history_portfolio_id_fkey';
                        columns: ['portfolio_id'];
                        isOneToOne: false;
                        referencedRelation: 'portfolios';
                        referencedColumns: ['id'];
                    },
                ];
            };
            portfolio_trust_audits: {
                Row: {
                    alpaca_all_time_match_pct: number;
                    alpaca_match_pct: number;
                    as_of_date: string;
                    auditor_checked_at: string | null;
                    auditor_passed: boolean;
                    capm_alpha_annualized: number;
                    capm_beta: number;
                    cohort_size: number;
                    computed_at: string;
                    cusum_z: number;
                    days_needed: number | null;
                    down_day_excess_bps: number;
                    excess_return_pct: number;
                    info_ratio: number;
                    is_decaying: boolean;
                    last_trade_at: string | null;
                    live_days: number;
                    max_drawdown_pct: number;
                    p_boot: number;
                    p_hac: number;
                    p_holm: number;
                    p_seq: number;
                    portfolio_id: string;
                    portfolio_return_pct: number;
                    q_bh: number;
                    rolling_60d_excess_pct: number;
                    spy_return_pct: number;
                    total_trades: number;
                    up_day_excess_bps: number;
                    verdict: string;
                    verdict_reason: string;
                };
                ComputedFields: never;
                Insert: {
                    alpaca_all_time_match_pct?: number;
                    alpaca_match_pct?: number;
                    as_of_date: string;
                    auditor_checked_at?: string | null;
                    auditor_passed?: boolean;
                    capm_alpha_annualized?: number;
                    capm_beta?: number;
                    cohort_size?: number;
                    computed_at?: string;
                    cusum_z?: number;
                    days_needed?: number | null;
                    down_day_excess_bps?: number;
                    excess_return_pct?: number;
                    info_ratio?: number;
                    is_decaying?: boolean;
                    last_trade_at?: string | null;
                    live_days?: number;
                    max_drawdown_pct?: number;
                    p_boot?: number;
                    p_hac?: number;
                    p_holm?: number;
                    p_seq?: number;
                    portfolio_id: string;
                    portfolio_return_pct?: number;
                    q_bh?: number;
                    rolling_60d_excess_pct?: number;
                    spy_return_pct?: number;
                    total_trades?: number;
                    up_day_excess_bps?: number;
                    verdict: string;
                    verdict_reason?: string;
                };
                Update: {
                    alpaca_all_time_match_pct?: number;
                    alpaca_match_pct?: number;
                    as_of_date?: string;
                    auditor_checked_at?: string | null;
                    auditor_passed?: boolean;
                    capm_alpha_annualized?: number;
                    capm_beta?: number;
                    cohort_size?: number;
                    computed_at?: string;
                    cusum_z?: number;
                    days_needed?: number | null;
                    down_day_excess_bps?: number;
                    excess_return_pct?: number;
                    info_ratio?: number;
                    is_decaying?: boolean;
                    last_trade_at?: string | null;
                    live_days?: number;
                    max_drawdown_pct?: number;
                    p_boot?: number;
                    p_hac?: number;
                    p_holm?: number;
                    p_seq?: number;
                    portfolio_id?: string;
                    portfolio_return_pct?: number;
                    q_bh?: number;
                    rolling_60d_excess_pct?: number;
                    spy_return_pct?: number;
                    total_trades?: number;
                    up_day_excess_bps?: number;
                    verdict?: string;
                    verdict_reason?: string;
                };
                Relationships: [
                    {
                        foreignKeyName: 'portfolio_trust_audits_portfolio_id_fkey';
                        columns: ['portfolio_id'];
                        isOneToOne: true;
                        referencedRelation: 'portfolios';
                        referencedColumns: ['id'];
                    },
                ];
            };
            portfolios: {
                Row: {
                    buying_power: number | null;
                    cash_balance: number;
                    excess_liquidity: number | null;
                    id: string;
                    last_updated_at: string;
                    maintenance_margin: number | null;
                    owner_id: string;
                    realized: number | null;
                    sma: number | null;
                    total_equity: number | null;
                };
                ComputedFields: never;
                Insert: {
                    buying_power?: number | null;
                    cash_balance?: number;
                    excess_liquidity?: number | null;
                    id?: string;
                    last_updated_at?: string;
                    maintenance_margin?: number | null;
                    owner_id: string;
                    realized?: number | null;
                    sma?: number | null;
                    total_equity?: number | null;
                };
                Update: {
                    buying_power?: number | null;
                    cash_balance?: number;
                    excess_liquidity?: number | null;
                    id?: string;
                    last_updated_at?: string;
                    maintenance_margin?: number | null;
                    owner_id?: string;
                    realized?: number | null;
                    sma?: number | null;
                    total_equity?: number | null;
                };
                Relationships: [];
            };
            prediction_market_snapshots: {
                Row: {
                    category: string;
                    description: string | null;
                    ends_at: string | null;
                    id: string;
                    ingested_at: string | null;
                    is_active: boolean | null;
                    last_updated_at: string | null;
                    market_id: string;
                    no_odds: number;
                    platform: string;
                    question: string;
                    slug: string | null;
                    volume_usd: number;
                    yes_odds: number;
                };
                ComputedFields: never;
                Insert: {
                    category: string;
                    description?: string | null;
                    ends_at?: string | null;
                    id?: string;
                    ingested_at?: string | null;
                    is_active?: boolean | null;
                    last_updated_at?: string | null;
                    market_id: string;
                    no_odds: number;
                    platform: string;
                    question: string;
                    slug?: string | null;
                    volume_usd?: number;
                    yes_odds: number;
                };
                Update: {
                    category?: string;
                    description?: string | null;
                    ends_at?: string | null;
                    id?: string;
                    ingested_at?: string | null;
                    is_active?: boolean | null;
                    last_updated_at?: string | null;
                    market_id?: string;
                    no_odds?: number;
                    platform?: string;
                    question?: string;
                    slug?: string | null;
                    volume_usd?: number;
                    yes_odds?: number;
                };
                Relationships: [];
            };
            price_history: {
                Row: {
                    close: number | null;
                    fetched_at: string | null;
                    high: number | null;
                    low: number | null;
                    market_cap: number | null;
                    open: number | null;
                    price: number;
                    ticker: string;
                    volume: number | null;
                };
                ComputedFields: never;
                Insert: {
                    close?: number | null;
                    fetched_at?: string | null;
                    high?: number | null;
                    low?: number | null;
                    market_cap?: number | null;
                    open?: number | null;
                    price: number;
                    ticker: string;
                    volume?: number | null;
                };
                Update: {
                    close?: number | null;
                    fetched_at?: string | null;
                    high?: number | null;
                    low?: number | null;
                    market_cap?: number | null;
                    open?: number | null;
                    price?: number;
                    ticker?: string;
                    volume?: number | null;
                };
                Relationships: [];
            };
            prompt_experiments: {
                Row: {
                    change_description: string | null;
                    created_at: string;
                    experiment_type: string;
                    id: string;
                    is_backtest: boolean;
                    metrics: Json | null;
                    parent_tag: string | null;
                    prompt_content: string;
                    prompt_name: string;
                    research_output: Json | null;
                    status: string;
                    track_id: string;
                    variant_tag: string;
                    week_end: string;
                    week_start: string;
                };
                ComputedFields: never;
                Insert: {
                    change_description?: string | null;
                    created_at?: string;
                    experiment_type?: string;
                    id?: string;
                    is_backtest?: boolean;
                    metrics?: Json | null;
                    parent_tag?: string | null;
                    prompt_content: string;
                    prompt_name?: string;
                    research_output?: Json | null;
                    status?: string;
                    track_id?: string;
                    variant_tag: string;
                    week_end: string;
                    week_start: string;
                };
                Update: {
                    change_description?: string | null;
                    created_at?: string;
                    experiment_type?: string;
                    id?: string;
                    is_backtest?: boolean;
                    metrics?: Json | null;
                    parent_tag?: string | null;
                    prompt_content?: string;
                    prompt_name?: string;
                    research_output?: Json | null;
                    status?: string;
                    track_id?: string;
                    variant_tag?: string;
                    week_end?: string;
                    week_start?: string;
                };
                Relationships: [
                    {
                        foreignKeyName: 'prompt_experiments_parent_tag_fkey';
                        columns: ['parent_tag'];
                        isOneToOne: false;
                        referencedRelation: 'prompt_experiments';
                        referencedColumns: ['variant_tag'];
                    },
                ];
            };
            recipe_alerts_inbox: {
                Row: {
                    action: string;
                    context: Json | null;
                    created_at: string;
                    entry_price: number;
                    id: string;
                    is_read: boolean;
                    reason: string;
                    recipe_id: string | null;
                    recipe_name: string;
                    stop_loss: number | null;
                    target_price: number | null;
                    ticker: string;
                    timeframe: string;
                    user_id: string;
                };
                ComputedFields: never;
                Insert: {
                    action: string;
                    context?: Json | null;
                    created_at?: string;
                    entry_price: number;
                    id?: string;
                    is_read?: boolean;
                    reason: string;
                    recipe_id?: string | null;
                    recipe_name: string;
                    stop_loss?: number | null;
                    target_price?: number | null;
                    ticker: string;
                    timeframe: string;
                    user_id: string;
                };
                Update: {
                    action?: string;
                    context?: Json | null;
                    created_at?: string;
                    entry_price?: number;
                    id?: string;
                    is_read?: boolean;
                    reason?: string;
                    recipe_id?: string | null;
                    recipe_name?: string;
                    stop_loss?: number | null;
                    target_price?: number | null;
                    ticker?: string;
                    timeframe?: string;
                    user_id?: string;
                };
                Relationships: [
                    {
                        foreignKeyName: 'recipe_alerts_inbox_recipe_id_fkey';
                        columns: ['recipe_id'];
                        isOneToOne: false;
                        referencedRelation: 'strategy_recipes';
                        referencedColumns: ['id'];
                    },
                ];
            };
            recipe_builder_usage: {
                Row: {
                    compiles: number;
                    updated_at: string;
                    usage_day: string;
                    user_id: string;
                };
                ComputedFields: never;
                Insert: {
                    compiles?: number;
                    updated_at?: string;
                    usage_day?: string;
                    user_id: string;
                };
                Update: {
                    compiles?: number;
                    updated_at?: string;
                    usage_day?: string;
                    user_id?: string;
                };
                Relationships: [];
            };
            recipe_desk_feed: {
                Row: {
                    action: string;
                    at: string;
                    created_at: string;
                    id: number;
                    recipe_id: string;
                    recipe_name: string;
                    ticker: string;
                };
                ComputedFields: never;
                Insert: {
                    action: string;
                    at: string;
                    created_at?: string;
                    id?: number;
                    recipe_id: string;
                    recipe_name: string;
                    ticker: string;
                };
                Update: {
                    action?: string;
                    at?: string;
                    created_at?: string;
                    id?: number;
                    recipe_id?: string;
                    recipe_name?: string;
                    ticker?: string;
                };
                Relationships: [];
            };
            recipe_desk_summary: {
                Row: {
                    beat_spy_count: number;
                    id: number;
                    live_count: number;
                    median_return_pct: number | null;
                    updated_at: string;
                };
                ComputedFields: never;
                Insert: {
                    beat_spy_count?: number;
                    id?: number;
                    live_count?: number;
                    median_return_pct?: number | null;
                    updated_at?: string;
                };
                Update: {
                    beat_spy_count?: number;
                    id?: number;
                    live_count?: number;
                    median_return_pct?: number | null;
                    updated_at?: string;
                };
                Relationships: [];
            };
            recipe_execution_queue: {
                Row: {
                    attempt: number;
                    cancelled_at: string | null;
                    completed_at: string | null;
                    created_at: string;
                    error_message: string | null;
                    heartbeat_at: string | null;
                    id: string;
                    mode: string;
                    model: string;
                    payload_json: Json | null;
                    priority: number;
                    progress_pct: number;
                    provider: string;
                    recipe_id: string | null;
                    result_json: Json | null;
                    slot_key: string | null;
                    started_at: string | null;
                    status: string;
                    user_id: string;
                    weeks_requested: NonNullable<Json>;
                };
                ComputedFields: never;
                Insert: {
                    attempt?: number;
                    cancelled_at?: string | null;
                    completed_at?: string | null;
                    created_at?: string;
                    error_message?: string | null;
                    heartbeat_at?: string | null;
                    id?: string;
                    mode: string;
                    model?: string;
                    payload_json?: Json | null;
                    priority?: number;
                    progress_pct?: number;
                    provider?: string;
                    recipe_id?: string | null;
                    result_json?: Json | null;
                    slot_key?: string | null;
                    started_at?: string | null;
                    status?: string;
                    user_id: string;
                    weeks_requested?: NonNullable<Json>;
                };
                Update: {
                    attempt?: number;
                    cancelled_at?: string | null;
                    completed_at?: string | null;
                    created_at?: string;
                    error_message?: string | null;
                    heartbeat_at?: string | null;
                    id?: string;
                    mode?: string;
                    model?: string;
                    payload_json?: Json | null;
                    priority?: number;
                    progress_pct?: number;
                    provider?: string;
                    recipe_id?: string | null;
                    result_json?: Json | null;
                    slot_key?: string | null;
                    started_at?: string | null;
                    status?: string;
                    user_id?: string;
                    weeks_requested?: NonNullable<Json>;
                };
                Relationships: [
                    {
                        foreignKeyName: 'recipe_execution_queue_recipe_id_fkey';
                        columns: ['recipe_id'];
                        isOneToOne: false;
                        referencedRelation: 'strategy_recipes';
                        referencedColumns: ['id'];
                    },
                ];
            };
            recipe_intraday_bars: {
                Row: {
                    bar_time_utc: string;
                    close: number;
                    created_at: string;
                    high: number;
                    low: number;
                    open: number;
                    source: string;
                    ticker: string;
                    volume: number;
                };
                ComputedFields: never;
                Insert: {
                    bar_time_utc: string;
                    close: number;
                    created_at?: string;
                    high: number;
                    low: number;
                    open: number;
                    source?: string;
                    ticker: string;
                    volume?: number;
                };
                Update: {
                    bar_time_utc?: string;
                    close?: number;
                    created_at?: string;
                    high?: number;
                    low?: number;
                    open?: number;
                    source?: string;
                    ticker?: string;
                    volume?: number;
                };
                Relationships: [];
            };
            recipe_news_corpus: {
                Row: {
                    article_id: string;
                    buckets: string[];
                    companies: string[];
                    company: string;
                    company_in_headline: boolean;
                    created_at: string;
                    date_precision: string;
                    date_published: string;
                    full_text: string;
                    search_tsv: unknown;
                    source: string;
                    source_family: string;
                    tickers: string[];
                    title: string;
                    url: string;
                    word_count: number;
                };
                ComputedFields: never;
                Insert: {
                    article_id: string;
                    buckets?: string[];
                    companies?: string[];
                    company: string;
                    company_in_headline?: boolean;
                    created_at?: string;
                    date_precision?: string;
                    date_published: string;
                    full_text: string;
                    search_tsv?: never;
                    source: string;
                    source_family: string;
                    tickers?: string[];
                    title: string;
                    url: string;
                    word_count?: number;
                };
                Update: {
                    article_id?: string;
                    buckets?: string[];
                    companies?: string[];
                    company?: string;
                    company_in_headline?: boolean;
                    created_at?: string;
                    date_precision?: string;
                    date_published?: string;
                    full_text?: string;
                    search_tsv?: never;
                    source?: string;
                    source_family?: string;
                    tickers?: string[];
                    title?: string;
                    url?: string;
                    word_count?: number;
                };
                Relationships: [];
            };
            recipe_ops_events: {
                Row: {
                    created_at: string;
                    detail: NonNullable<Json>;
                    event: string;
                    id: string;
                    severity: string;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string;
                    detail?: NonNullable<Json>;
                    event: string;
                    id?: string;
                    severity?: string;
                };
                Update: {
                    created_at?: string;
                    detail?: NonNullable<Json>;
                    event?: string;
                    id?: string;
                    severity?: string;
                };
                Relationships: [];
            };
            recipe_public_stats: {
                Row: {
                    first_equity_date: string | null;
                    is_live: boolean;
                    last_action: NonNullable<Json>;
                    last_equity_date: string | null;
                    last_run_at: string | null;
                    name: string;
                    open_positions: number;
                    recipe_id: string;
                    resolved_model: string | null;
                    return_pct: number | null;
                    runs_today: number;
                    spy_return_pct: number | null;
                    trade_count: number;
                    updated_at: string;
                };
                ComputedFields: never;
                Insert: {
                    first_equity_date?: string | null;
                    is_live?: boolean;
                    last_action?: NonNullable<Json>;
                    last_equity_date?: string | null;
                    last_run_at?: string | null;
                    name: string;
                    open_positions?: number;
                    recipe_id: string;
                    resolved_model?: string | null;
                    return_pct?: number | null;
                    runs_today?: number;
                    spy_return_pct?: number | null;
                    trade_count?: number;
                    updated_at?: string;
                };
                Update: {
                    first_equity_date?: string | null;
                    is_live?: boolean;
                    last_action?: NonNullable<Json>;
                    last_equity_date?: string | null;
                    last_run_at?: string | null;
                    name?: string;
                    open_positions?: number;
                    recipe_id?: string;
                    resolved_model?: string | null;
                    return_pct?: number | null;
                    runs_today?: number;
                    spy_return_pct?: number | null;
                    trade_count?: number;
                    updated_at?: string;
                };
                Relationships: [
                    {
                        foreignKeyName: 'recipe_public_stats_recipe_id_fkey';
                        columns: ['recipe_id'];
                        isOneToOne: true;
                        referencedRelation: 'strategy_recipes';
                        referencedColumns: ['id'];
                    },
                ];
            };
            recipe_showcase: {
                Row: {
                    headline: string;
                    id: number;
                    job_id: string | null;
                    published_at: string;
                    recipe_id: string;
                    recipe_name: string;
                };
                ComputedFields: never;
                Insert: {
                    headline?: string;
                    id: number;
                    job_id?: string | null;
                    published_at?: string;
                    recipe_id: string;
                    recipe_name?: string;
                };
                Update: {
                    headline?: string;
                    id?: number;
                    job_id?: string | null;
                    published_at?: string;
                    recipe_id?: string;
                    recipe_name?: string;
                };
                Relationships: [
                    {
                        foreignKeyName: 'recipe_showcase_job_id_fkey';
                        columns: ['job_id'];
                        isOneToOne: false;
                        referencedRelation: 'recipe_execution_queue';
                        referencedColumns: ['id'];
                    },
                    {
                        foreignKeyName: 'recipe_showcase_recipe_id_fkey';
                        columns: ['recipe_id'];
                        isOneToOne: false;
                        referencedRelation: 'strategy_recipes';
                        referencedColumns: ['id'];
                    },
                ];
            };
            recipe_user_quotas: {
                Row: {
                    created_at: string;
                    daily_backtest_limit: number;
                    daily_live_turn_limit: number;
                    last_turbo_et_date: string | null;
                    max_concurrent_backtests: number;
                    max_live_recipes: number;
                    notes: string;
                    tier: string;
                    updated_at: string;
                    user_id: string;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string;
                    daily_backtest_limit?: number;
                    daily_live_turn_limit?: number;
                    last_turbo_et_date?: string | null;
                    max_concurrent_backtests?: number;
                    max_live_recipes?: number;
                    notes?: string;
                    tier?: string;
                    updated_at?: string;
                    user_id: string;
                };
                Update: {
                    created_at?: string;
                    daily_backtest_limit?: number;
                    daily_live_turn_limit?: number;
                    last_turbo_et_date?: string | null;
                    max_concurrent_backtests?: number;
                    max_live_recipes?: number;
                    notes?: string;
                    tier?: string;
                    updated_at?: string;
                    user_id?: string;
                };
                Relationships: [];
            };
            recipe_waitlist_pledges: {
                Row: {
                    created_at: string;
                    email: string;
                    feedback: string;
                    id: string;
                    intended_tier: string;
                    user_id: string;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string;
                    email: string;
                    feedback?: string;
                    id?: string;
                    intended_tier?: string;
                    user_id: string;
                };
                Update: {
                    created_at?: string;
                    email?: string;
                    feedback?: string;
                    id?: string;
                    intended_tier?: string;
                    user_id?: string;
                };
                Relationships: [];
            };
            research_runs: {
                Row: {
                    claim_count: number;
                    created_at: string;
                    duplicate_suppressed: number;
                    error: string | null;
                    finished_at: string | null;
                    plan: NonNullable<Json>;
                    raw_count: number;
                    run_id: string;
                    slot: string;
                    source_status: NonNullable<Json>;
                    started_at: string;
                    status: string;
                    topic: string;
                };
                ComputedFields: never;
                Insert: {
                    claim_count?: number;
                    created_at?: string;
                    duplicate_suppressed?: number;
                    error?: string | null;
                    finished_at?: string | null;
                    plan?: NonNullable<Json>;
                    raw_count?: number;
                    run_id: string;
                    slot: string;
                    source_status?: NonNullable<Json>;
                    started_at: string;
                    status: string;
                    topic: string;
                };
                Update: {
                    claim_count?: number;
                    created_at?: string;
                    duplicate_suppressed?: number;
                    error?: string | null;
                    finished_at?: string | null;
                    plan?: NonNullable<Json>;
                    raw_count?: number;
                    run_id?: string;
                    slot?: string;
                    source_status?: NonNullable<Json>;
                    started_at?: string;
                    status?: string;
                    topic?: string;
                };
                Relationships: [];
            };
            sector_bellwether_signals: {
                Row: {
                    classification: string;
                    created_at: string | null;
                    cycle_report_day: number | null;
                    id: string;
                    is_active_bellwether_signal: boolean | null;
                    is_reported: boolean | null;
                    market_cap: number | null;
                    market_cap_rank: number | null;
                    operating_margin_surprise_delta: number | null;
                    report_date: string | null;
                    revenue_surprise_pct: number | null;
                    sector: string;
                    snapshot_date: string;
                    sue_score: number | null;
                    ticker: string;
                };
                ComputedFields: never;
                Insert: {
                    classification: string;
                    created_at?: string | null;
                    cycle_report_day?: number | null;
                    id?: string;
                    is_active_bellwether_signal?: boolean | null;
                    is_reported?: boolean | null;
                    market_cap?: number | null;
                    market_cap_rank?: number | null;
                    operating_margin_surprise_delta?: number | null;
                    report_date?: string | null;
                    revenue_surprise_pct?: number | null;
                    sector: string;
                    snapshot_date: string;
                    sue_score?: number | null;
                    ticker: string;
                };
                Update: {
                    classification?: string;
                    created_at?: string | null;
                    cycle_report_day?: number | null;
                    id?: string;
                    is_active_bellwether_signal?: boolean | null;
                    is_reported?: boolean | null;
                    market_cap?: number | null;
                    market_cap_rank?: number | null;
                    operating_margin_surprise_delta?: number | null;
                    report_date?: string | null;
                    revenue_surprise_pct?: number | null;
                    sector?: string;
                    snapshot_date?: string;
                    sue_score?: number | null;
                    ticker?: string;
                };
                Relationships: [];
            };
            sector_predictions: {
                Row: {
                    benchmark_spy_return: number | null;
                    brier_score: number | null;
                    confidence: number | null;
                    conviction_score: number | null;
                    created_at: string;
                    evaluation_audit_data: Json | null;
                    id: string;
                    model_name: string;
                    pair_percentile_score: number | null;
                    predicted_pair: NonNullable<Json>;
                    predicted_pair_return: number | null;
                    predicted_sector: string;
                    predicted_sector_return: number | null;
                    predicted_worst_sector: string | null;
                    predicted_worst_sector_return: number | null;
                    prediction_date: string;
                    prompt_tag: string | null;
                    reasoning: string | null;
                    sector_percentile_score: number | null;
                    sector_sp_diff: number | null;
                    status: string;
                    target_date: string;
                    timeframe: string;
                    worst_confidence: number | null;
                    worst_sector_percentile_score: number | null;
                };
                ComputedFields: never;
                Insert: {
                    benchmark_spy_return?: number | null;
                    brier_score?: number | null;
                    confidence?: number | null;
                    conviction_score?: number | null;
                    created_at?: string;
                    evaluation_audit_data?: Json | null;
                    id?: string;
                    model_name: string;
                    pair_percentile_score?: number | null;
                    predicted_pair: NonNullable<Json>;
                    predicted_pair_return?: number | null;
                    predicted_sector: string;
                    predicted_sector_return?: number | null;
                    predicted_worst_sector?: string | null;
                    predicted_worst_sector_return?: number | null;
                    prediction_date: string;
                    prompt_tag?: string | null;
                    reasoning?: string | null;
                    sector_percentile_score?: number | null;
                    sector_sp_diff?: number | null;
                    status?: string;
                    target_date: string;
                    timeframe: string;
                    worst_confidence?: number | null;
                    worst_sector_percentile_score?: number | null;
                };
                Update: {
                    benchmark_spy_return?: number | null;
                    brier_score?: number | null;
                    confidence?: number | null;
                    conviction_score?: number | null;
                    created_at?: string;
                    evaluation_audit_data?: Json | null;
                    id?: string;
                    model_name?: string;
                    pair_percentile_score?: number | null;
                    predicted_pair?: NonNullable<Json>;
                    predicted_pair_return?: number | null;
                    predicted_sector?: string;
                    predicted_sector_return?: number | null;
                    predicted_worst_sector?: string | null;
                    predicted_worst_sector_return?: number | null;
                    prediction_date?: string;
                    prompt_tag?: string | null;
                    reasoning?: string | null;
                    sector_percentile_score?: number | null;
                    sector_sp_diff?: number | null;
                    status?: string;
                    target_date?: string;
                    timeframe?: string;
                    worst_confidence?: number | null;
                    worst_sector_percentile_score?: number | null;
                };
                Relationships: [];
            };
            strategy_recipes: {
                Row: {
                    archived_at: string | null;
                    cadence: string;
                    concurrency_config: NonNullable<Json>;
                    created_at: string;
                    description: string;
                    graph_json: NonNullable<Json>;
                    id: string;
                    is_live: boolean;
                    is_public: boolean;
                    is_template: boolean;
                    live_expires_at: string | null;
                    name: string;
                    paper_cash: number;
                    paper_equity_curve: NonNullable<Json>;
                    paper_positions: NonNullable<Json>;
                    paper_trades: NonNullable<Json>;
                    trial_count: number;
                    turbo_expires_at: string | null;
                    updated_at: string;
                    user_id: string;
                };
                ComputedFields: never;
                Insert: {
                    archived_at?: string | null;
                    cadence?: string;
                    concurrency_config?: NonNullable<Json>;
                    created_at?: string;
                    description?: string;
                    graph_json?: NonNullable<Json>;
                    id?: string;
                    is_live?: boolean;
                    is_public?: boolean;
                    is_template?: boolean;
                    live_expires_at?: string | null;
                    name: string;
                    paper_cash?: number;
                    paper_equity_curve?: NonNullable<Json>;
                    paper_positions?: NonNullable<Json>;
                    paper_trades?: NonNullable<Json>;
                    trial_count?: number;
                    turbo_expires_at?: string | null;
                    updated_at?: string;
                    user_id: string;
                };
                Update: {
                    archived_at?: string | null;
                    cadence?: string;
                    concurrency_config?: NonNullable<Json>;
                    created_at?: string;
                    description?: string;
                    graph_json?: NonNullable<Json>;
                    id?: string;
                    is_live?: boolean;
                    is_public?: boolean;
                    is_template?: boolean;
                    live_expires_at?: string | null;
                    name?: string;
                    paper_cash?: number;
                    paper_equity_curve?: NonNullable<Json>;
                    paper_positions?: NonNullable<Json>;
                    paper_trades?: NonNullable<Json>;
                    trial_count?: number;
                    turbo_expires_at?: string | null;
                    updated_at?: string;
                    user_id?: string;
                };
                Relationships: [];
            };
            system_audits: {
                Row: {
                    analysis_method: string | null;
                    audit_run_id: string | null;
                    audit_type: string;
                    created_at: string | null;
                    created_by: string | null;
                    description: string;
                    id: string;
                    metadata: Json | null;
                    resolved_at: string | null;
                    resolved_by: string | null;
                    severity: string;
                    source_id: string | null;
                    source_table: string | null;
                    status: string | null;
                    suggestion: string | null;
                    title: string;
                };
                ComputedFields: never;
                Insert: {
                    analysis_method?: string | null;
                    audit_run_id?: string | null;
                    audit_type: string;
                    created_at?: string | null;
                    created_by?: string | null;
                    description: string;
                    id?: string;
                    metadata?: Json | null;
                    resolved_at?: string | null;
                    resolved_by?: string | null;
                    severity: string;
                    source_id?: string | null;
                    source_table?: string | null;
                    status?: string | null;
                    suggestion?: string | null;
                    title: string;
                };
                Update: {
                    analysis_method?: string | null;
                    audit_run_id?: string | null;
                    audit_type?: string;
                    created_at?: string | null;
                    created_by?: string | null;
                    description?: string;
                    id?: string;
                    metadata?: Json | null;
                    resolved_at?: string | null;
                    resolved_by?: string | null;
                    severity?: string;
                    source_id?: string | null;
                    source_table?: string | null;
                    status?: string | null;
                    suggestion?: string | null;
                    title?: string;
                };
                Relationships: [];
            };
            token_balances: {
                Row: {
                    balance: number;
                    owner_key: string;
                    period_start: string;
                    tier: string;
                    updated_at: string;
                };
                ComputedFields: never;
                Insert: {
                    balance?: number;
                    owner_key: string;
                    period_start: string;
                    tier: string;
                    updated_at?: string;
                };
                Update: {
                    balance?: number;
                    owner_key?: string;
                    period_start?: string;
                    tier?: string;
                    updated_at?: string;
                };
                Relationships: [];
            };
            token_ledger: {
                Row: {
                    created_at: string;
                    delta: number;
                    id: number;
                    kind: string;
                    owner_key: string;
                    reason: string;
                    ref_id: string | null;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string;
                    delta: number;
                    id?: number;
                    kind: string;
                    owner_key: string;
                    reason?: string;
                    ref_id?: string | null;
                };
                Update: {
                    created_at?: string;
                    delta?: number;
                    id?: number;
                    kind?: string;
                    owner_key?: string;
                    reason?: string;
                    ref_id?: string | null;
                };
                Relationships: [];
            };
            tool_execution_logs: {
                Row: {
                    created_at: string | null;
                    duration_ms: number | null;
                    id: string;
                    metadata: Json | null;
                    model_name: string | null;
                    status: string | null;
                    tool_args: NonNullable<Json>;
                    tool_name: string;
                    tool_result: string | null;
                };
                ComputedFields: never;
                Insert: {
                    created_at?: string | null;
                    duration_ms?: number | null;
                    id?: string;
                    metadata?: Json | null;
                    model_name?: string | null;
                    status?: string | null;
                    tool_args?: NonNullable<Json>;
                    tool_name: string;
                    tool_result?: string | null;
                };
                Update: {
                    created_at?: string | null;
                    duration_ms?: number | null;
                    id?: string;
                    metadata?: Json | null;
                    model_name?: string | null;
                    status?: string | null;
                    tool_args?: NonNullable<Json>;
                    tool_name?: string;
                    tool_result?: string | null;
                };
                Relationships: [];
            };
            trade_broadcast_pacer: {
                Row: {
                    discord_next_at: string | null;
                    id: number;
                    telegram_next_at: string | null;
                };
                ComputedFields: never;
                Insert: {
                    discord_next_at?: string | null;
                    id?: number;
                    telegram_next_at?: string | null;
                };
                Update: {
                    discord_next_at?: string | null;
                    id?: number;
                    telegram_next_at?: string | null;
                };
                Relationships: [];
            };
            trade_broadcasts: {
                Row: {
                    body: string | null;
                    channel: string;
                    claim_count: number;
                    claimed_at: string | null;
                    created_at: string;
                    deliver_by: string;
                    error: string | null;
                    executed_at: string;
                    id: string;
                    kind: string;
                    meta: Json | null;
                    next_attempt_at: string | null;
                    owner_id: string;
                    portfolio_id: string;
                    price: number | null;
                    provider_message_id: string | null;
                    quantity: number | null;
                    realized_pnl: number | null;
                    reason: string | null;
                    send_attempts: number;
                    send_started_at: string | null;
                    sent_at: string | null;
                    signal: string | null;
                    status: string;
                    ticker: string | null;
                    trade_id: string;
                };
                ComputedFields: never;
                Insert: {
                    body?: string | null;
                    channel: string;
                    claim_count?: number;
                    claimed_at?: string | null;
                    created_at?: string;
                    deliver_by?: string;
                    error?: string | null;
                    executed_at: string;
                    id?: string;
                    kind?: string;
                    meta?: Json | null;
                    next_attempt_at?: string | null;
                    owner_id: string;
                    portfolio_id: string;
                    price?: number | null;
                    provider_message_id?: string | null;
                    quantity?: number | null;
                    realized_pnl?: number | null;
                    reason?: string | null;
                    send_attempts?: number;
                    send_started_at?: string | null;
                    sent_at?: string | null;
                    signal?: string | null;
                    status?: string;
                    ticker?: string | null;
                    trade_id: string;
                };
                Update: {
                    body?: string | null;
                    channel?: string;
                    claim_count?: number;
                    claimed_at?: string | null;
                    created_at?: string;
                    deliver_by?: string;
                    error?: string | null;
                    executed_at?: string;
                    id?: string;
                    kind?: string;
                    meta?: Json | null;
                    next_attempt_at?: string | null;
                    owner_id?: string;
                    portfolio_id?: string;
                    price?: number | null;
                    provider_message_id?: string | null;
                    quantity?: number | null;
                    realized_pnl?: number | null;
                    reason?: string | null;
                    send_attempts?: number;
                    send_started_at?: string | null;
                    sent_at?: string | null;
                    signal?: string | null;
                    status?: string;
                    ticker?: string | null;
                    trade_id?: string;
                };
                Relationships: [];
            };
            trades: {
                Row: {
                    alpaca_filled_at: string | null;
                    alpaca_note: string | null;
                    alpaca_order_id: string | null;
                    alpaca_status: string | null;
                    alpaca_submitted_at: string | null;
                    audit_flag: string | null;
                    audit_note: string | null;
                    decision_id: string | null;
                    executed_at: string | null;
                    id: string;
                    idempotency_key: string | null;
                    model_version: string | null;
                    portfolio_id: string;
                    price: number;
                    quantity: number;
                    realized_pnl: number | null;
                    realized_pnl_pct: number | null;
                    reasoning: string | null;
                    reasoning_trace: string | null;
                    signal: string;
                    ticker: string;
                    total_cost: number;
                };
                ComputedFields: never;
                Insert: {
                    alpaca_filled_at?: string | null;
                    alpaca_note?: string | null;
                    alpaca_order_id?: string | null;
                    alpaca_status?: string | null;
                    alpaca_submitted_at?: string | null;
                    audit_flag?: string | null;
                    audit_note?: string | null;
                    decision_id?: string | null;
                    executed_at?: string | null;
                    id?: string;
                    idempotency_key?: string | null;
                    model_version?: string | null;
                    portfolio_id: string;
                    price: number;
                    quantity: number;
                    realized_pnl?: number | null;
                    realized_pnl_pct?: number | null;
                    reasoning?: string | null;
                    reasoning_trace?: string | null;
                    signal: string;
                    ticker: string;
                    total_cost: number;
                };
                Update: {
                    alpaca_filled_at?: string | null;
                    alpaca_note?: string | null;
                    alpaca_order_id?: string | null;
                    alpaca_status?: string | null;
                    alpaca_submitted_at?: string | null;
                    audit_flag?: string | null;
                    audit_note?: string | null;
                    decision_id?: string | null;
                    executed_at?: string | null;
                    id?: string;
                    idempotency_key?: string | null;
                    model_version?: string | null;
                    portfolio_id?: string;
                    price?: number;
                    quantity?: number;
                    realized_pnl?: number | null;
                    realized_pnl_pct?: number | null;
                    reasoning?: string | null;
                    reasoning_trace?: string | null;
                    signal?: string;
                    ticker?: string;
                    total_cost?: number;
                };
                Relationships: [
                    {
                        foreignKeyName: 'trades_portfolio_id_fkey';
                        columns: ['portfolio_id'];
                        isOneToOne: false;
                        referencedRelation: 'portfolios';
                        referencedColumns: ['id'];
                    },
                ];
            };
            user_bot_leaderboard_stats: {
                Row: {
                    active_days: number;
                    consistency_score: number;
                    has_activity: boolean;
                    realized_pnl: number;
                    recipe_id: string;
                    return_pct: number;
                    time_window_days: number;
                    total_equity: number;
                    total_trades: number;
                    trading_activity_rate: number;
                    up_days: number;
                    updated_at: string;
                    win_rate: number | null;
                };
                ComputedFields: never;
                Insert: {
                    active_days?: number;
                    consistency_score?: number;
                    has_activity?: boolean;
                    realized_pnl?: number;
                    recipe_id: string;
                    return_pct?: number;
                    time_window_days: number;
                    total_equity?: number;
                    total_trades?: number;
                    trading_activity_rate?: number;
                    up_days?: number;
                    updated_at?: string;
                    win_rate?: number | null;
                };
                Update: {
                    active_days?: number;
                    consistency_score?: number;
                    has_activity?: boolean;
                    realized_pnl?: number;
                    recipe_id?: string;
                    return_pct?: number;
                    time_window_days?: number;
                    total_equity?: number;
                    total_trades?: number;
                    trading_activity_rate?: number;
                    up_days?: number;
                    updated_at?: string;
                    win_rate?: number | null;
                };
                Relationships: [
                    {
                        foreignKeyName: 'user_bot_leaderboard_stats_recipe_id_fkey';
                        columns: ['recipe_id'];
                        isOneToOne: false;
                        referencedRelation: 'strategy_recipes';
                        referencedColumns: ['id'];
                    },
                ];
            };
        };
        Views: {
            attestation_coverage_daily: {
                Row: {
                    day: string | null;
                    not_sent: number | null;
                    pending_venue: number | null;
                    trades: number | null;
                    unattested: number | null;
                    verified: number | null;
                    verified_pct: number | null;
                };
                ComputedFields: never;
                Relationships: [];
            };
            attestation_feed: {
                Row: {
                    activity_id: string | null;
                    attest_qty: number;
                    client_order_id: string;
                    day: string | null;
                    duplicate_of: string | null;
                    filled_at: string | null;
                    filled_price: number | null;
                    filled_qty: number | null;
                    kind: string;
                    order_id: string | null;
                    refreshed_at: string;
                    side: string;
                    status: string;
                    submitted_at: string | null;
                    symbol: string;
                    trade_id: string | null;
                };
                ComputedFields: never;
                Insert: {
                    activity_id?: string | null;
                    attest_qty?: number | null;
                    client_order_id?: string | null;
                    day?: never;
                    duplicate_of?: string | null;
                    filled_at?: string | null;
                    filled_price?: number | null;
                    filled_qty?: number | null;
                    kind?: string | null;
                    order_id?: string | null;
                    refreshed_at?: string | null;
                    side?: string | null;
                    status?: string | null;
                    submitted_at?: string | null;
                    symbol?: string | null;
                    trade_id?: string | null;
                };
                Update: {
                    activity_id?: string | null;
                    attest_qty?: number | null;
                    client_order_id?: string | null;
                    day?: never;
                    duplicate_of?: string | null;
                    filled_at?: string | null;
                    filled_price?: number | null;
                    filled_qty?: number | null;
                    kind?: string | null;
                    order_id?: string | null;
                    refreshed_at?: string | null;
                    side?: string | null;
                    status?: string | null;
                    submitted_at?: string | null;
                    symbol?: string | null;
                    trade_id?: string | null;
                };
                Relationships: [
                    {
                        foreignKeyName: 'order_attestations_trade_id_fkey';
                        columns: ['trade_id'];
                        isOneToOne: false;
                        referencedRelation: 'trades';
                        referencedColumns: ['id'];
                    },
                ];
            };
            portfolio_leaderboard: {
                Row: {
                    anchor_date: string | null;
                    anchor_equity: number | null;
                    first_date: string | null;
                    last_date: string | null;
                    last_equity: number | null;
                    median_return_pct: number | null;
                    observations: number | null;
                    owner_id: string;
                    portfolio_id: string;
                    rank: number | null;
                    return_pct: number | null;
                    window_days: number | null;
                    window_start: string | null;
                };
                ComputedFields: never;
                Relationships: [
                    {
                        foreignKeyName: 'portfolio_performance_portfolio_id_fkey';
                        columns: ['portfolio_id'];
                        isOneToOne: false;
                        referencedRelation: 'portfolios';
                        referencedColumns: ['id'];
                    },
                ];
            };
            portfolio_leaderboard_series: {
                Row: {
                    date: string;
                    portfolio_id: string;
                    return_pct: number | null;
                };
                ComputedFields: never;
                Relationships: [
                    {
                        foreignKeyName: 'portfolio_performance_portfolio_id_fkey';
                        columns: ['portfolio_id'];
                        isOneToOne: false;
                        referencedRelation: 'portfolios';
                        referencedColumns: ['id'];
                    },
                ];
            };
            position_pnl: {
                Row: {
                    average_cost_basis: number;
                    current_price: number | null;
                    owner_id: string;
                    portfolio_id: string;
                    position_id: string;
                    price_fetched_at: string | null;
                    quantity: number;
                    ticker: string;
                    unrealized_pnl_pct: number | null;
                    unrealized_pnl_usd: number | null;
                };
                ComputedFields: never;
                Relationships: [
                    {
                        foreignKeyName: 'portfolio_positions_portfolio_id_fkey';
                        columns: ['portfolio_id'];
                        isOneToOne: false;
                        referencedRelation: 'portfolios';
                        referencedColumns: ['id'];
                    },
                ];
            };
            spy_benchmark_series: {
                Row: {
                    date: string | null;
                    price: number;
                    return_pct: number | null;
                };
                ComputedFields: never;
                Relationships: [];
            };
        };
        Functions: {
            _safe_iso_date: { Args: { val: string }; Returns: string };
            activate_recipe_turbo: {
                Args: { p_recipe_id: string; p_user_id: string };
                Returns: {
                    enqueued_job_id: string;
                    recipe_id: string;
                    turbo_expires_at: string;
                }[];
            };
            claim_guest_workspace: {
                Args: { p_guest_id: string; p_user_id: string };
                Returns: {
                    claimed_jobs: number;
                    claimed_memories: number;
                    claimed_recipes: number;
                    claimed_threads: number;
                    skipped_blocked: boolean;
                }[];
            };
            claim_ledger_anchor_outbox: {
                Args: { p_limit?: number };
                Returns: {
                    attempts: number;
                    claimed_at: string | null;
                    content_key: string;
                    created_at: string;
                    executed_at: string;
                    id: string;
                    kind: string;
                    last_error: string | null;
                    owner_id: string;
                    portfolio_id: string;
                    price: number;
                    quantity: number;
                    realized_pnl: number | null;
                    reason: string | null;
                    reasoning_sha256: string | null;
                    ref_content_key: string | null;
                    signal: string;
                    status: string;
                    ticker: string;
                    trade_id: string | null;
                }[];
                SetofOptions: {
                    from: '*';
                    to: 'ledger_anchor_outbox';
                    isOneToOne: false;
                    isSetofReturn: true;
                };
            };
            claim_trade_broadcasts: {
                Args: { p_channel: string; p_limit?: number; p_stale_seconds?: number };
                Returns: {
                    body: string | null;
                    channel: string;
                    claim_count: number;
                    claimed_at: string | null;
                    created_at: string;
                    deliver_by: string;
                    error: string | null;
                    executed_at: string;
                    id: string;
                    kind: string;
                    meta: Json | null;
                    next_attempt_at: string | null;
                    owner_id: string;
                    portfolio_id: string;
                    price: number | null;
                    provider_message_id: string | null;
                    quantity: number | null;
                    realized_pnl: number | null;
                    reason: string | null;
                    send_attempts: number;
                    send_started_at: string | null;
                    sent_at: string | null;
                    signal: string | null;
                    status: string;
                    ticker: string | null;
                    trade_id: string;
                }[];
                SetofOptions: {
                    from: '*';
                    to: 'trade_broadcasts';
                    isOneToOne: false;
                    isSetofReturn: true;
                };
            };
            cleanup_expired_guest_data: { Args: { p_idle_days?: number }; Returns: number };
            cleanup_old_correlation_runs: { Args: Record<PropertyKey, never>; Returns: undefined };
            cleanup_old_market_feelings: { Args: Record<PropertyKey, never>; Returns: undefined };
            close_daily_session_leg: {
                Args: {
                    p_alpaca_status: string;
                    p_clear_position: boolean;
                    p_credit: number;
                    p_entry_id: string;
                    p_executed_at: string;
                    p_perf_date: string;
                    p_portfolio_id: string;
                    p_price: number;
                    p_quantity: number;
                    p_realized: number;
                    p_signal: string;
                    p_ticker: string;
                    p_trade_id: string;
                };
                Returns: Json;
            };
            consume_builder_compile: { Args: { p_user: string }; Returns: number };
            dearmor: { Args: { '': string }; Returns: string };
            enqueue_builder_compile: {
                Args: {
                    p_burst_limit: number;
                    p_burst_window_ms: number;
                    p_guest_limit: number;
                    p_is_guest: boolean;
                    p_model: string;
                    p_payload: Json;
                    p_provider: string;
                    p_user_id: string;
                };
                Returns: string;
            };
            exec_sql: {
                Args: { query: string };
                Returns: {
                    result: Json;
                }[];
            };
            execute_portfolio_trade: {
                Args: {
                    p_alpaca_status?: string;
                    p_decision_id?: string;
                    p_idempotency_key?: string;
                    p_mark_prices?: Json;
                    p_portfolio_id: string;
                    p_price: number;
                    p_quantity: number;
                    p_reason?: string;
                    p_reasoning_trace?: string;
                    p_signal: string;
                    p_ticker: string;
                };
                Returns: Json;
            };
            execute_sector_rebalance: {
                Args: {
                    p_decision_id?: string;
                    p_long_sectors?: string[];
                    p_mode?: string;
                    p_portfolio_id: string;
                    p_price_map?: Json;
                    p_sectors?: string[];
                    p_short_sectors?: string[];
                    p_slippage_bps?: number;
                    p_week_end_date?: string;
                    p_week_start_date?: string;
                };
                Returns: Json;
            };
            expire_live_bots: { Args: Record<PropertyKey, never>; Returns: number };
            expire_trade_broadcasts: { Args: Record<PropertyKey, never>; Returns: number };
            gen_random_uuid: { Args: Record<PropertyKey, never>; Returns: string };
            gen_salt: { Args: { '': string }; Returns: string };
            get_homepage_header_stats: {
                Args: Record<PropertyKey, never>;
                Returns: {
                    anchor_date: string;
                    as_of: string;
                    avg_excess_pct: number;
                    best_excess_pct: number;
                    cohort_size: number;
                    med_excess_pct: number;
                    spy_pct: number;
                    window_days: number;
                }[];
            };
            get_leaderboard_page: {
                Args: {
                    p_category?: string;
                    p_limit?: number;
                    p_offset?: number;
                    p_sort_by?: string;
                    p_sort_dir?: string;
                    p_time_window_days?: number;
                };
                Returns: {
                    active_days: number;
                    all_count: number;
                    api_success_rate: number;
                    average_confidence: number;
                    composite_score: number;
                    consistency_score: number;
                    conviction_score: number;
                    display_name: string;
                    entity_type: string;
                    is_active: boolean;
                    is_live: boolean;
                    is_page_row: boolean;
                    is_podium: boolean;
                    llm_count: number;
                    model_name: string;
                    portfolio_id: string;
                    rank: number;
                    realized_pnl: number;
                    reasoning_quality_score: number;
                    recipe_id: string;
                    return_pct: number;
                    score_rank: number;
                    system_count: number;
                    total_count: number;
                    total_equity: number;
                    total_trades: number;
                    trading_activity_rate: number;
                    trading_performance_score: number;
                    up_days: number;
                    user_bot_count: number;
                    win_rate: number;
                }[];
            };
            get_llm_leaderboard_metrics: {
                Args: { time_window_days: number };
                Returns: {
                    active_days: number;
                    api_success_rate: number;
                    average_confidence: number;
                    composite_score: number;
                    consistency_score: number;
                    conviction_score: number;
                    display_name: string;
                    entity_type: string;
                    is_live: boolean;
                    model_name: string;
                    portfolio_id: string;
                    realized_pnl: number;
                    reasoning_quality_score: number;
                    recipe_id: string;
                    return_pct: number;
                    total_equity: number;
                    total_trades: number;
                    trading_activity_rate: number;
                    trading_performance_score: number;
                    up_days: number;
                    win_rate: number;
                }[];
            };
            get_memory_chain: {
                Args: { target_id: string };
                Returns: {
                    content: string;
                    created_at: string | null;
                    embedding: string | null;
                    id: string;
                    importance_score: number | null;
                    memory_type: string | null;
                    metadata: Json | null;
                    parent_id: string | null;
                    relationship_type: string | null;
                    relevance_score: number | null;
                    status: string | null;
                    target_date: string | null;
                }[];
                SetofOptions: {
                    from: '*';
                    to: 'memories';
                    isOneToOne: false;
                    isSetofReturn: true;
                };
            };
            get_referenced_newsletter_snapshots: {
                Args: { target_source_ids: string[] };
                Returns: {
                    content: string;
                    date: string;
                    sender: string;
                    source_id: string;
                    subject: string;
                }[];
            };
            is_anchored_benchmark_owner: { Args: { p_owner: string }; Returns: boolean };
            ledger_trade_content_key: {
                Args: {
                    p_executed_at: string;
                    p_portfolio_id: string;
                    p_price: number;
                    p_quantity: number;
                    p_realized_pnl: number;
                    p_signal: string;
                    p_ticker: string;
                };
                Returns: string;
            };
            mark_trade_broadcast_attempt: {
                Args: {
                    p_channel: string;
                    p_charge?: boolean;
                    p_delay_ms?: number;
                    p_error?: string;
                    p_ids: string[];
                };
                Returns: number;
            };
            mark_trade_broadcast_failed: {
                Args: { p_channel: string; p_error: string; p_ids: string[] };
                Returns: number;
            };
            mark_trade_broadcast_sending: {
                Args: { p_channel: string; p_ids: string[] };
                Returns: number;
            };
            mark_trade_broadcast_sent: {
                Args: { p_channel: string; p_ids: string[]; p_message_id: string };
                Returns: number;
            };
            match_concepts: {
                Args: { match_count: number; match_threshold: number; query_embedding: string };
                Returns: {
                    concept_name: string;
                    id: string;
                    mention_count: number;
                    similarity: number;
                }[];
            };
            match_decisions: {
                Args: {
                    filter_model_name?: string;
                    match_count: number;
                    match_threshold: number;
                    query_embedding: string;
                };
                Returns: {
                    id: string;
                    model_name: string;
                    reasoning: string;
                    signal: string;
                    similarity: number;
                    ticker: string;
                }[];
            };
            match_memories: {
                Args: {
                    filter_memory_types?: string[];
                    match_count: number;
                    match_threshold: number;
                    query_embedding: string;
                };
                Returns: {
                    content: string;
                    id: string;
                    importance_score: number;
                    memory_type: string;
                    metadata: Json;
                    similarity: number;
                }[];
            };
            match_memories_with_time: {
                Args: {
                    match_count: number;
                    match_threshold: number;
                    min_time: string;
                    query_embedding: string;
                };
                Returns: {
                    content: string;
                    created_at: string;
                    id: string;
                    metadata: Json;
                    similarity: number;
                }[];
            };
            mint_guest_tokens: {
                Args: { p_fp_hash?: string; p_ip_hash?: string; p_token_hash: string };
                Returns: {
                    balance: number;
                    block_reason: string;
                    blocked: boolean;
                    created: boolean;
                    guest_id: string;
                }[];
            };
            monid_reserve: {
                Args: { p_lane: string; p_quota: number; p_urls: string[] };
                Returns: string[];
            };
            open_daily_session_leg: {
                Args: {
                    p_alpaca_status: string;
                    p_executed_at: string;
                    p_perf_date: string;
                    p_portfolio_id: string;
                    p_price: number;
                    p_quantity: number;
                    p_signal: string;
                    p_ticker: string;
                    p_trade_id: string;
                };
                Returns: Json;
            };
            pgp_armor_headers: { Args: { '': string }; Returns: Record<string, unknown>[] };
            pop_next_queue_item: {
                Args: Record<PropertyKey, never>;
                Returns: {
                    agent_response: string | null;
                    created_at: string | null;
                    display_name: string;
                    id: string;
                    injected_turn_at: string | null;
                    message: string;
                    status: string;
                    user_id: string | null;
                }[];
                SetofOptions: {
                    from: '*';
                    to: 'agent_chat_queue';
                    isOneToOne: false;
                    isSetofReturn: true;
                };
            };
            pop_next_recipe_job: {
                Args: { target_mode?: string };
                Returns: {
                    job_id: string;
                    job_mode: string;
                    job_model: string;
                    job_priority: number;
                    job_provider: string;
                    job_recipe_id: string;
                    job_user_id: string;
                    job_weeks_requested: Json;
                }[];
            };
            record_llm_abuse_strike: {
                Args: {
                    p_actor_key: string;
                    p_fp_hash?: string;
                    p_ip_hash?: string;
                    p_reason: string;
                    p_surface: string;
                };
                Returns: {
                    blocked: boolean;
                    strikes_24h: number;
                }[];
            };
            refill_all_accounts: { Args: { p_amount?: number }; Returns: number };
            refill_this_week: {
                Args: { p_amount?: number; p_owner: string };
                Returns: {
                    applied: boolean;
                    balance: number;
                }[];
            };
            refill_tokens: {
                Args: { p_amount: number; p_owner: string; p_period: string };
                Returns: {
                    applied: boolean;
                    balance: number;
                }[];
            };
            release_trade_broadcasts: {
                Args: { p_channel: string; p_ids: string[] };
                Returns: number;
            };
            replace_daily_stock_picks: {
                Args: { p_basket_id: string; p_picks: Json };
                Returns: undefined;
            };
            reserve_token: {
                Args: { p_kind: string; p_owner: string; p_ref: string };
                Returns: {
                    balance: number;
                    code: string;
                    ok: boolean;
                }[];
            };
            reserve_trade_broadcast_slot: {
                Args: { p_channel: string; p_min_interval_ms?: number };
                Returns: string;
            };
            settle_token: {
                Args: { p_outcome: string; p_ref: string };
                Returns: {
                    refunded: boolean;
                }[];
            };
            start_live_week: {
                Args: { p_recipe_id: string; p_user_id: string };
                Returns: {
                    is_live: boolean;
                    live_expires_at: string;
                    token_balance: number;
                }[];
            };
            switch_live_schedule: {
                Args: { p_enable_recipe_id: string; p_pause_recipe_id: string; p_user_id: string };
                Returns: {
                    enabled_id: string;
                    is_live: boolean;
                    live_expires_at: string;
                    paused_id: string;
                    token_balance: number;
                }[];
            };
            token_day: { Args: Record<PropertyKey, never>; Returns: string };
            token_week: { Args: Record<PropertyKey, never>; Returns: string };
            uuid_generate_v1: { Args: Record<PropertyKey, never>; Returns: string };
            uuid_generate_v1mc: { Args: Record<PropertyKey, never>; Returns: string };
            uuid_generate_v3: { Args: { name: string; namespace: string }; Returns: string };
            uuid_generate_v4: { Args: Record<PropertyKey, never>; Returns: string };
            uuid_generate_v5: { Args: { name: string; namespace: string }; Returns: string };
            uuid_nil: { Args: Record<PropertyKey, never>; Returns: string };
            uuid_ns_dns: { Args: Record<PropertyKey, never>; Returns: string };
            uuid_ns_oid: { Args: Record<PropertyKey, never>; Returns: string };
            uuid_ns_url: { Args: Record<PropertyKey, never>; Returns: string };
            uuid_ns_x500: { Args: Record<PropertyKey, never>; Returns: string };
        };
        Enums: {
            [_ in never]: never;
        };
        CompositeTypes: {
            [_ in never]: never;
        };
    };
};

type DatabaseWithoutInternals = Omit<Database, '__InternalSupabase'>;

type DefaultSchema = DatabaseWithoutInternals[Extract<keyof Database, 'public'>];

export type Tables<
    DefaultSchemaTableNameOrOptions extends
        | keyof (DefaultSchema['Tables'] & DefaultSchema['Views'])
        | { schema: keyof DatabaseWithoutInternals },
    TableName extends DefaultSchemaTableNameOrOptions extends {
        schema: keyof DatabaseWithoutInternals;
    }
        ? keyof (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions['schema']]['Tables'] &
              DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions['schema']]['Views'])
        : never = never,
> = DefaultSchemaTableNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
    ? (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions['schema']]['Tables'] &
          DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions['schema']]['Views'])[TableName] extends {
          Row: infer R;
      }
        ? R
        : never
    : DefaultSchemaTableNameOrOptions extends keyof (DefaultSchema['Tables'] &
            DefaultSchema['Views'])
      ? (DefaultSchema['Tables'] &
            DefaultSchema['Views'])[DefaultSchemaTableNameOrOptions] extends {
            Row: infer R;
        }
          ? R
          : never
      : never;

export type TablesInsert<
    DefaultSchemaTableNameOrOptions extends
        | keyof DefaultSchema['Tables']
        | { schema: keyof DatabaseWithoutInternals },
    TableName extends DefaultSchemaTableNameOrOptions extends {
        schema: keyof DatabaseWithoutInternals;
    }
        ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions['schema']]['Tables']
        : never = never,
> = DefaultSchemaTableNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
    ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions['schema']]['Tables'][TableName] extends {
          Insert: infer I;
      }
        ? I
        : never
    : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema['Tables']
      ? DefaultSchema['Tables'][DefaultSchemaTableNameOrOptions] extends {
            Insert: infer I;
        }
          ? I
          : never
      : never;

export type TablesUpdate<
    DefaultSchemaTableNameOrOptions extends
        | keyof DefaultSchema['Tables']
        | { schema: keyof DatabaseWithoutInternals },
    TableName extends DefaultSchemaTableNameOrOptions extends {
        schema: keyof DatabaseWithoutInternals;
    }
        ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions['schema']]['Tables']
        : never = never,
> = DefaultSchemaTableNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
    ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions['schema']]['Tables'][TableName] extends {
          Update: infer U;
      }
        ? U
        : never
    : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema['Tables']
      ? DefaultSchema['Tables'][DefaultSchemaTableNameOrOptions] extends {
            Update: infer U;
        }
          ? U
          : never
      : never;

export type Enums<
    DefaultSchemaEnumNameOrOptions extends
        | keyof DefaultSchema['Enums']
        | { schema: keyof DatabaseWithoutInternals },
    EnumName extends DefaultSchemaEnumNameOrOptions extends {
        schema: keyof DatabaseWithoutInternals;
    }
        ? keyof DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions['schema']]['Enums']
        : never = never,
> = DefaultSchemaEnumNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
    ? DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions['schema']]['Enums'][EnumName]
    : DefaultSchemaEnumNameOrOptions extends keyof DefaultSchema['Enums']
      ? DefaultSchema['Enums'][DefaultSchemaEnumNameOrOptions]
      : never;

export type CompositeTypes<
    PublicCompositeTypeNameOrOptions extends
        | keyof DefaultSchema['CompositeTypes']
        | { schema: keyof DatabaseWithoutInternals },
    CompositeTypeName extends PublicCompositeTypeNameOrOptions extends {
        schema: keyof DatabaseWithoutInternals;
    }
        ? keyof DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions['schema']]['CompositeTypes']
        : never = never,
> = PublicCompositeTypeNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
    ? DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions['schema']]['CompositeTypes'][CompositeTypeName]
    : PublicCompositeTypeNameOrOptions extends keyof DefaultSchema['CompositeTypes']
      ? DefaultSchema['CompositeTypes'][PublicCompositeTypeNameOrOptions]
      : never;

export const Constants = {
    public: {
        Enums: {},
    },
} as const;
