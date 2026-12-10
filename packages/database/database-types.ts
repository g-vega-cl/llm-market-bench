export type Json = string | number | boolean | null | { [key: string]: Json | undefined } | Json[];

export type Database = {
    // Allows to automatically instantiate createClient with right options
    // instead of createClient<Database, { PostgrestVersion: 'XX' }>(URL, KEY)
    __InternalSupabase: {
        PostgrestVersion: '14.5';
    };
    graphql_public: {
        Tables: {
            [_ in never]: never;
        };
        Views: {
            [_ in never]: never;
        };
        Functions: {
            graphql: {
                Args: {
                    extensions?: Json;
                    operationName?: string;
                    query?: string;
                    variables?: Json;
                };
                Returns: Json;
            };
        };
        Enums: {
            [_ in never]: never;
        };
        CompositeTypes: {
            [_ in never]: never;
        };
    };
    public: {
        Tables: {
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
                    tickers: Json;
                    window_days: number;
                };
                Insert: {
                    created_at?: string | null;
                    id?: string;
                    num_assets: number;
                    run_date: string;
                    tickers: Json;
                    window_days?: number;
                };
                Update: {
                    created_at?: string | null;
                    id?: string;
                    num_assets?: number;
                    run_date?: string;
                    tickers?: Json;
                    window_days?: number;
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
                    created_at: string;
                    expected_return_pct: number | null;
                    high_price: number | null;
                    id: string;
                    intraday_direction_hit: boolean | null;
                    intraday_hit: boolean | null;
                    is_correct: boolean | null;
                    low_price: number | null;
                    model_name: string;
                    open_price: number | null;
                    predicted_direction: string;
                    prediction_date: string;
                    prompt_variant_tag: string | null;
                    rationale: string | null;
                    status: string;
                    target_date: string;
                    ticker: string;
                    updated_at: string;
                };
                Insert: {
                    actual_direction?: string | null;
                    brier_score?: number | null;
                    catalysts?: Json | null;
                    close_price?: number | null;
                    confidence: number;
                    created_at?: string;
                    expected_return_pct?: number | null;
                    high_price?: number | null;
                    id?: string;
                    intraday_direction_hit?: boolean | null;
                    intraday_hit?: boolean | null;
                    is_correct?: boolean | null;
                    low_price?: number | null;
                    model_name: string;
                    open_price?: number | null;
                    predicted_direction: string;
                    prediction_date: string;
                    prompt_variant_tag?: string | null;
                    rationale?: string | null;
                    status?: string;
                    target_date: string;
                    ticker?: string;
                    updated_at?: string;
                };
                Update: {
                    actual_direction?: string | null;
                    brier_score?: number | null;
                    catalysts?: Json | null;
                    close_price?: number | null;
                    confidence?: number;
                    created_at?: string;
                    expected_return_pct?: number | null;
                    high_price?: number | null;
                    id?: string;
                    intraday_direction_hit?: boolean | null;
                    intraday_hit?: boolean | null;
                    is_correct?: boolean | null;
                    low_price?: number | null;
                    model_name?: string;
                    open_price?: number | null;
                    predicted_direction?: string;
                    prediction_date?: string;
                    prompt_variant_tag?: string | null;
                    rationale?: string | null;
                    status?: string;
                    target_date?: string;
                    ticker?: string;
                    updated_at?: string;
                };
                Relationships: [];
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
            fred_series_cache: {
                Row: {
                    fetched_at: string;
                    frequency: string;
                    latest_date: string;
                    latest_value: number | null;
                    observations: Json;
                    series_id: string;
                    title: string;
                    units: string;
                };
                Insert: {
                    fetched_at?: string;
                    frequency?: string;
                    latest_date?: string;
                    latest_value?: number | null;
                    observations?: Json;
                    series_id: string;
                    title?: string;
                    units?: string;
                };
                Update: {
                    fetched_at?: string;
                    frequency?: string;
                    latest_date?: string;
                    latest_value?: number | null;
                    observations?: Json;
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
                    tickers: Json;
                    updated_at: string | null;
                };
                Insert: {
                    catalysts: string;
                    created_at?: string | null;
                    id?: string;
                    portfolio_id: string;
                    rubric_score?: number;
                    status?: string;
                    theme_name: string;
                    thesis: string;
                    tickers?: Json;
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
                    tickers?: Json;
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
            ingestion_logs: {
                Row: {
                    created_at: string | null;
                    id: string;
                    log_blob: string;
                    run_date: string;
                    run_id: string;
                    run_number: number;
                };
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
                    created_at: string;
                    event_timestamp: string;
                    headline: string;
                    id: string;
                    jev_choice: string;
                    jev_confidence: number;
                    source: string;
                    source_id_hash: string;
                    summary: string | null;
                    tickers: Json | null;
                    url: string | null;
                };
                Insert: {
                    created_at?: string;
                    event_timestamp: string;
                    headline: string;
                    id?: string;
                    jev_choice?: string;
                    jev_confidence: number;
                    source: string;
                    source_id_hash: string;
                    summary?: string | null;
                    tickers?: Json | null;
                    url?: string | null;
                };
                Update: {
                    created_at?: string;
                    event_timestamp?: string;
                    headline?: string;
                    id?: string;
                    jev_choice?: string;
                    jev_confidence?: number;
                    source?: string;
                    source_id_hash?: string;
                    summary?: string | null;
                    tickers?: Json | null;
                    url?: string | null;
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
                    prompt: Json;
                    response: Json | null;
                    task_type: string;
                };
                Insert: {
                    created_at?: string | null;
                    id?: string;
                    metadata?: Json | null;
                    model_name: string;
                    model_provider: string;
                    prompt: Json;
                    response?: Json | null;
                    task_type: string;
                };
                Update: {
                    created_at?: string | null;
                    id?: string;
                    metadata?: Json | null;
                    model_name?: string;
                    model_provider?: string;
                    prompt?: Json;
                    response?: Json | null;
                    task_type?: string;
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
                    primary_concern: string | null;
                    processing_time_ms: number | null;
                    secondary_concern: string | null;
                    sentiment_emoji: string | null;
                    sentiment_label: string;
                    trades_summary: Json | null;
                    updated_at: string | null;
                    why_explanation: string | null;
                };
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
                    primary_concern?: string | null;
                    processing_time_ms?: number | null;
                    secondary_concern?: string | null;
                    sentiment_emoji?: string | null;
                    sentiment_label: string;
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
                    primary_concern?: string | null;
                    processing_time_ms?: number | null;
                    secondary_concern?: string | null;
                    sentiment_emoji?: string | null;
                    sentiment_label?: string;
                    trades_summary?: Json | null;
                    updated_at?: string | null;
                    why_explanation?: string | null;
                };
                Relationships: [];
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
                    contracts: Json;
                    fetched_at: string | null;
                    metrics: Json;
                    ticker: string;
                };
                Insert: {
                    contracts?: Json;
                    fetched_at?: string | null;
                    metrics?: Json;
                    ticker: string;
                };
                Update: {
                    contracts?: Json;
                    fetched_at?: string | null;
                    metrics?: Json;
                    ticker?: string;
                };
                Relationships: [];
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
                    portfolio_id: string;
                    realized: number | null;
                    sma: number;
                    total_equity: number;
                };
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
                };
                Insert: {
                    close?: number | null;
                    fetched_at?: string | null;
                    high?: number | null;
                    low?: number | null;
                    market_cap?: number | null;
                    open?: number | null;
                    price: number;
                    ticker: string;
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
                    created_at: string;
                    evaluation_audit_data: Json | null;
                    id: string;
                    model_name: string;
                    pair_percentile_score: number | null;
                    predicted_pair: Json;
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
                    worst_sector_percentile_score: number | null;
                };
                Insert: {
                    benchmark_spy_return?: number | null;
                    brier_score?: number | null;
                    confidence?: number | null;
                    created_at?: string;
                    evaluation_audit_data?: Json | null;
                    id?: string;
                    model_name: string;
                    pair_percentile_score?: number | null;
                    predicted_pair: Json;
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
                    worst_sector_percentile_score?: number | null;
                };
                Update: {
                    benchmark_spy_return?: number | null;
                    brier_score?: number | null;
                    confidence?: number | null;
                    created_at?: string;
                    evaluation_audit_data?: Json | null;
                    id?: string;
                    model_name?: string;
                    pair_percentile_score?: number | null;
                    predicted_pair?: Json;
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
                    worst_sector_percentile_score?: number | null;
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
            trades: {
                Row: {
                    alpaca_filled_at: string | null;
                    alpaca_order_id: string | null;
                    alpaca_status: string | null;
                    alpaca_submitted_at: string | null;
                    audit_flag: string | null;
                    audit_note: string | null;
                    decision_id: string | null;
                    executed_at: string | null;
                    id: string;
                    portfolio_id: string;
                    price: number;
                    quantity: number;
                    realized_pnl: number | null;
                    realized_pnl_pct: number | null;
                    reasoning: string | null;
                    signal: string;
                    ticker: string;
                    total_cost: number;
                };
                Insert: {
                    alpaca_filled_at?: string | null;
                    alpaca_order_id?: string | null;
                    alpaca_status?: string | null;
                    alpaca_submitted_at?: string | null;
                    audit_flag?: string | null;
                    audit_note?: string | null;
                    decision_id?: string | null;
                    executed_at?: string | null;
                    id?: string;
                    portfolio_id: string;
                    price: number;
                    quantity: number;
                    realized_pnl?: number | null;
                    realized_pnl_pct?: number | null;
                    reasoning?: string | null;
                    signal: string;
                    ticker: string;
                    total_cost: number;
                };
                Update: {
                    alpaca_filled_at?: string | null;
                    alpaca_order_id?: string | null;
                    alpaca_status?: string | null;
                    alpaca_submitted_at?: string | null;
                    audit_flag?: string | null;
                    audit_note?: string | null;
                    decision_id?: string | null;
                    executed_at?: string | null;
                    id?: string;
                    portfolio_id?: string;
                    price?: number;
                    quantity?: number;
                    realized_pnl?: number | null;
                    realized_pnl_pct?: number | null;
                    reasoning?: string | null;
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
        };
        Views: {
            position_pnl: {
                Row: {
                    average_cost_basis: number | null;
                    current_price: number | null;
                    owner_id: string | null;
                    portfolio_id: string | null;
                    position_id: string | null;
                    price_fetched_at: string | null;
                    quantity: number | null;
                    ticker: string | null;
                    unrealized_pnl_pct: number | null;
                    unrealized_pnl_usd: number | null;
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
        };
        Functions: {
            cleanup_old_correlation_runs: { Args: never; Returns: undefined };
            cleanup_old_market_feelings: { Args: never; Returns: undefined };
            exec_sql: {
                Args: { query: string };
                Returns: {
                    result: Json;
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
                    all_count: number;
                    api_success_rate: number;
                    active_days: number;
                    average_confidence: number | null;
                    composite_score: number;
                    consistency_score: number;
                    conviction_score: number | null;
                    display_name: string;
                    entity_type: string;
                    is_active: boolean;
                    is_live: boolean;
                    is_page_row: boolean;
                    is_podium: boolean;
                    llm_count: number;
                    model_name: string;
                    portfolio_id: string | null;
                    rank: number | null;
                    realized_pnl: number;
                    reasoning_quality_score: number | null;
                    recipe_id: string | null;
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
                    win_rate: number | null;
                }[];
            };
            get_llm_leaderboard_metrics: {
                Args: { time_window_days: number };
                Returns: {
                    api_success_rate: number;
                    average_confidence: number | null;
                    composite_score: number;
                    consistency_score: number;
                    conviction_score: number | null;
                    display_name: string;
                    entity_type: string;
                    is_live: boolean;
                    model_name: string;
                    portfolio_id: string | null;
                    realized_pnl: number;
                    reasoning_quality_score: number | null;
                    recipe_id: string | null;
                    return_pct: number;
                    total_equity: number;
                    total_trades: number;
                    trading_activity_rate: number;
                    trading_performance_score: number;
                    win_rate: number | null;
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
            match_concepts: {
                Args: {
                    match_count: number;
                    match_threshold: number;
                    query_embedding: string;
                };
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
> = DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals;
}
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
> = DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals;
}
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
> = DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals;
}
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
> = DefaultSchemaEnumNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals;
}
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
> = PublicCompositeTypeNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals;
}
    ? DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions['schema']]['CompositeTypes'][CompositeTypeName]
    : PublicCompositeTypeNameOrOptions extends keyof DefaultSchema['CompositeTypes']
      ? DefaultSchema['CompositeTypes'][PublicCompositeTypeNameOrOptions]
      : never;

export const Constants = {
    graphql_public: {
        Enums: {},
    },
    public: {
        Enums: {},
    },
} as const;
