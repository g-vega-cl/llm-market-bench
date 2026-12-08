-- Revoke public/anon/authenticated EXECUTE on exec_sql.
-- exec_sql is SECURITY DEFINER + RETURN QUERY EXECUTE query (arbitrary SQL).
-- It was introduced (20260410000002) without a REVOKE, leaving PostgreSQL's
-- default EXECUTE TO PUBLIC in place, so any holder of the public anon key
-- could run arbitrary SQL as the owner (RLS bypass) via PostgREST.
-- The audit runner (core/audit/runner.py) uses the service-role key, so it
-- retains access after this change.
REVOKE ALL ON FUNCTION public.exec_sql(TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.exec_sql(TEXT) TO service_role;