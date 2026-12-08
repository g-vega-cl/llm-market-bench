-- Minimal schema for the atomic daily-session-legs contract tests.
-- Applied before the migration, because the functions use trades%ROWTYPE.

-- Supabase ships these roles; a bare Postgres does not, and the migration grants to them.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        CREATE ROLE service_role NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        CREATE ROLE authenticated NOLOGIN;
    END IF;
END;
$$;

CREATE TABLE IF NOT EXISTS public.portfolios (
    id UUID PRIMARY KEY,
    owner_id TEXT NOT NULL UNIQUE,
    cash_balance NUMERIC NOT NULL DEFAULT 10000.00,
    total_equity NUMERIC,
    buying_power NUMERIC,
    excess_liquidity NUMERIC,
    realized NUMERIC,
    last_updated_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.trades (
    id UUID PRIMARY KEY,
    portfolio_id UUID NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
    ticker TEXT NOT NULL,
    signal TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    price NUMERIC NOT NULL,
    total_cost NUMERIC,
    realized_pnl NUMERIC,
    realized_pnl_pct NUMERIC,
    alpaca_status TEXT,
    executed_at TIMESTAMPTZ NOT NULL,
    reasoning TEXT
);

CREATE TABLE IF NOT EXISTS public.portfolio_positions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    portfolio_id UUID NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
    ticker TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    average_cost_basis NUMERIC NOT NULL,
    last_updated_at TIMESTAMPTZ DEFAULT now(),
    UNIQUE (portfolio_id, ticker)
);

CREATE TABLE IF NOT EXISTS public.portfolio_performance (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    portfolio_id UUID NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
    date DATE NOT NULL,
    total_equity NUMERIC NOT NULL,
    cash_balance NUMERIC NOT NULL,
    buying_power NUMERIC NOT NULL,
    sma NUMERIC NOT NULL,
    realized NUMERIC NOT NULL,
    UNIQUE (portfolio_id, date)
);

