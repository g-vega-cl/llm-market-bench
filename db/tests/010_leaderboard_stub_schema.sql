-- Minimal schema the leaderboard RPC expects, for the SQL contract harness.
-- Mirrors only the columns `get_llm_leaderboard_metrics` /
-- `get_leaderboard_page` touch, so the harness stays hermetic.

CREATE ROLE anon NOLOGIN;
CREATE ROLE authenticated NOLOGIN;
CREATE ROLE service_role NOLOGIN BYPASSRLS;

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS public.portfolios (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id TEXT NOT NULL,
    total_equity NUMERIC(14, 2) NOT NULL DEFAULT 10000.00
);

CREATE TABLE IF NOT EXISTS public.portfolio_performance (
    portfolio_id UUID NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
    date DATE NOT NULL,
    total_equity NUMERIC(14, 2) NOT NULL,
    open_equity NUMERIC(14, 4),
    PRIMARY KEY (portfolio_id, date)
);

CREATE TABLE IF NOT EXISTS public.price_history (
    ticker TEXT NOT NULL,
    fetched_at TIMESTAMPTZ NOT NULL,
    price NUMERIC(14, 4),
    open NUMERIC(14, 4),
    high NUMERIC(14, 4),
    low NUMERIC(14, 4),
    close NUMERIC(14, 4),
    volume BIGINT,
    PRIMARY KEY (ticker, fetched_at)
);

CREATE TABLE IF NOT EXISTS public.trades (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    portfolio_id UUID NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
    ticker TEXT NOT NULL,
    signal TEXT NOT NULL,
    price NUMERIC(14, 4),
    realized_pnl NUMERIC(14, 4),
    reasoning_source TEXT,
    executed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.position_pnl (
    portfolio_id UUID NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
    ticker TEXT NOT NULL,
    unrealized_pnl_usd NUMERIC(14, 4) NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS public.market_data_cache (
    ticker TEXT PRIMARY KEY,
    price NUMERIC(14, 4)
);

CREATE TABLE IF NOT EXISTS public.decisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    model_name TEXT NOT NULL,
    confidence NUMERIC(6, 2),
    status TEXT NOT NULL DEFAULT 'OK',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.daily_predictions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    model_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    target_date DATE NOT NULL,
    predicted_direction TEXT,
    is_correct BOOLEAN,
    confidence NUMERIC(6, 2)
);

CREATE TABLE IF NOT EXISTS public.strategy_recipes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL DEFAULT gen_random_uuid(),
    name TEXT NOT NULL DEFAULT 'stub',
    is_live BOOLEAN NOT NULL DEFAULT FALSE,
    is_public BOOLEAN NOT NULL DEFAULT TRUE CHECK (is_public),
    is_template BOOLEAN NOT NULL DEFAULT FALSE,
    archived_at TIMESTAMPTZ,
    graph_json JSONB NOT NULL DEFAULT '{"stages": []}'::JSONB,
    paper_cash NUMERIC(14, 2) NOT NULL DEFAULT 10000.00,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.user_bot_leaderboard_stats (
    recipe_id UUID NOT NULL REFERENCES public.strategy_recipes(id) ON DELETE CASCADE,
    time_window_days INTEGER NOT NULL CHECK (time_window_days IN (0, 7, 30, 90)),
    total_equity NUMERIC(14, 2) NOT NULL DEFAULT 10000.00,
    return_pct NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
    realized_pnl NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    win_rate NUMERIC(6, 2),
    total_trades BIGINT NOT NULL DEFAULT 0,
    consistency_score NUMERIC(6, 2) NOT NULL DEFAULT 50.00,
    trading_activity_rate NUMERIC(6, 2) NOT NULL DEFAULT 0.00,
    up_days BIGINT NOT NULL DEFAULT 0,
    active_days BIGINT NOT NULL DEFAULT 0,
    has_activity BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (recipe_id, time_window_days)
);

CREATE TABLE IF NOT EXISTS public.portfolio_trust_audits (
    portfolio_id UUID PRIMARY KEY REFERENCES public.portfolios(id) ON DELETE CASCADE,
    as_of_date DATE NOT NULL DEFAULT CURRENT_DATE,
    computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    verdict TEXT NOT NULL CHECK (verdict IN ('PROMOTED', 'DECAYING', 'COLLECTING DATA', 'NO EDGE')),
    verdict_reason TEXT NOT NULL DEFAULT '',
    live_days INTEGER NOT NULL DEFAULT 0,
    days_needed INTEGER,
    total_trades INTEGER NOT NULL DEFAULT 0,
    last_trade_at TIMESTAMPTZ,
    portfolio_return_pct NUMERIC NOT NULL DEFAULT 0,
    spy_return_pct NUMERIC NOT NULL DEFAULT 0,
    excess_return_pct NUMERIC NOT NULL DEFAULT 0,
    max_drawdown_pct NUMERIC NOT NULL DEFAULT 0,
    info_ratio NUMERIC NOT NULL DEFAULT 0,
    capm_alpha_annualized NUMERIC NOT NULL DEFAULT 0,
    capm_beta NUMERIC NOT NULL DEFAULT 1,
    p_hac NUMERIC NOT NULL DEFAULT 1,
    p_boot NUMERIC NOT NULL DEFAULT 1,
    p_seq NUMERIC NOT NULL DEFAULT 1,
    q_bh NUMERIC NOT NULL DEFAULT 1,
    p_holm NUMERIC NOT NULL DEFAULT 1,
    cohort_size INTEGER NOT NULL DEFAULT 0,
    is_decaying BOOLEAN NOT NULL DEFAULT FALSE,
    cusum_z NUMERIC NOT NULL DEFAULT 0,
    rolling_60d_excess_pct NUMERIC NOT NULL DEFAULT 0,
    up_day_excess_bps NUMERIC NOT NULL DEFAULT 0,
    down_day_excess_bps NUMERIC NOT NULL DEFAULT 0,
    alpaca_match_pct NUMERIC NOT NULL DEFAULT 0,
    auditor_passed BOOLEAN NOT NULL DEFAULT TRUE,
    auditor_checked_at TIMESTAMPTZ
);