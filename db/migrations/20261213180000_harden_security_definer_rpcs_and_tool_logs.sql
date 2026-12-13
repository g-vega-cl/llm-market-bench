-- Security lockdown: restrict mutating SECURITY DEFINER RPCs to service_role,
-- pin search_path on SECURITY DEFINER functions, bring tool_execution_logs under RLS,
-- and revoke direct anon/authenticated privileges on internal ingestion tables.

BEGIN;

-- 1. Revoke PUBLIC/anon/authenticated execute on mutating SECURITY DEFINER RPCs and pin search_path
REVOKE ALL ON FUNCTION public.open_daily_session_leg(UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, TIMESTAMPTZ, TEXT, DATE)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.open_daily_session_leg(UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, TIMESTAMPTZ, TEXT, DATE)
    TO service_role;
ALTER FUNCTION public.open_daily_session_leg(UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, TIMESTAMPTZ, TEXT, DATE)
    SET search_path = public;

REVOKE ALL ON FUNCTION public.close_daily_session_leg(UUID, UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, DATE, BOOLEAN)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.close_daily_session_leg(UUID, UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, DATE, BOOLEAN)
    TO service_role;
ALTER FUNCTION public.close_daily_session_leg(UUID, UUID, UUID, TEXT, TEXT, INTEGER, NUMERIC, NUMERIC, NUMERIC, TIMESTAMPTZ, TEXT, DATE, BOOLEAN)
    SET search_path = public;

REVOKE ALL ON FUNCTION public.pop_next_queue_item()
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.pop_next_queue_item()
    TO service_role;
ALTER FUNCTION public.pop_next_queue_item()
    SET search_path = public;

REVOKE ALL ON FUNCTION public.cleanup_old_market_feelings()
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.cleanup_old_market_feelings()
    TO service_role;
ALTER FUNCTION public.cleanup_old_market_feelings()
    SET search_path = public;

REVOKE ALL ON FUNCTION public.cleanup_old_correlation_runs()
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.cleanup_old_correlation_runs()
    TO service_role;
ALTER FUNCTION public.cleanup_old_correlation_runs()
    SET search_path = public;

ALTER FUNCTION public.get_referenced_newsletter_snapshots(TEXT[])
    SET search_path = public;

-- 2. Capture public.tool_execution_logs under migration management with RLS + service_role-only access
CREATE TABLE IF NOT EXISTS public.tool_execution_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tool_name TEXT NOT NULL,
    model_name TEXT,
    tool_args JSONB NOT NULL DEFAULT '{}'::jsonb,
    tool_result TEXT,
    duration_ms INTEGER,
    status TEXT DEFAULT 'success' CHECK (status IN ('success', 'error')),
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_tool_logs_tool_name ON public.tool_execution_logs(tool_name);
CREATE INDEX IF NOT EXISTS idx_tool_logs_created_at ON public.tool_execution_logs(created_at);
CREATE INDEX IF NOT EXISTS idx_tool_logs_model_name ON public.tool_execution_logs(model_name);

ALTER TABLE public.tool_execution_logs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Service role full access on tool_execution_logs" ON public.tool_execution_logs;
CREATE POLICY "Service role full access on tool_execution_logs"
    ON public.tool_execution_logs
    FOR ALL
    USING (auth.role() = 'service_role')
    WITH CHECK (auth.role() = 'service_role');

REVOKE ALL ON TABLE public.tool_execution_logs FROM PUBLIC, anon, authenticated;
GRANT ALL ON TABLE public.tool_execution_logs TO service_role;

-- 3. Tighten direct table privileges on service-role-only research ingest tables
REVOKE ALL ON TABLE public.research_runs FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.intraday_news_raw FROM PUBLIC, anon, authenticated;
GRANT ALL ON TABLE public.research_runs TO service_role;
GRANT ALL ON TABLE public.intraday_news_raw TO service_role;

NOTIFY pgrst, 'reload schema';

COMMIT;
