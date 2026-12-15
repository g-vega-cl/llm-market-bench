-- Assertions for the archived trust-history purge (run after
-- db/migrations/20261215120000_purge_archived_trust_history.sql; see
-- scripts/test_purge_archived_trust_history.sh for fixtures).

\set ON_ERROR_STOP on
SET client_min_messages = notice;

DO $$
BEGIN
    ASSERT (SELECT count(*) FROM public.portfolio_trust_audit_history) = 4,
        'only active history rows may remain';

    ASSERT (
        SELECT count(*)
          FROM public.portfolio_trust_audit_history h
          JOIN public.portfolios p ON p.id = h.portfolio_id
         WHERE p.owner_id IN ('sys-max-pain', 'sys-sector-uncorr-7d')
    ) = 4, 'active history rows must be untouched';

    ASSERT (
        SELECT count(*)
          FROM public.portfolio_trust_audit_history h
          JOIN public.portfolios p ON p.id = h.portfolio_id
         WHERE p.owner_id IN ('deepseek-v4-flash', 'sys-daily-spy-deepseek-v4-flash')
    ) = 0, 'archived history rows must be deleted';

    ASSERT (SELECT count(*) FROM public.portfolio_trust_audit_history WHERE portfolio_id = 'b0000000-0000-4000-8000-000000000003') = 0,
        'archived LLM book history row survived';

    ASSERT (SELECT count(*) FROM public.portfolio_trust_audits) = 4,
        'source audit rows must never be deleted';
    ASSERT (SELECT count(*) FROM public.portfolios) = 4,
        'portfolio rows must never be deleted';
    ASSERT (SELECT count(*) FROM public.trades) = 2,
        'trade rows must never be deleted';
    ASSERT (SELECT count(*) FROM public.portfolio_performance) = 2,
        'performance rows must never be deleted';

    ASSERT (
        SELECT count(*)
          FROM public.portfolio_trust_audits a
          JOIN public.portfolios p ON p.id = a.portfolio_id
         WHERE p.owner_id = 'deepseek-v4-flash'
    ) = 1, 'archived audit row must stay frozen for auditing';
END $$;
