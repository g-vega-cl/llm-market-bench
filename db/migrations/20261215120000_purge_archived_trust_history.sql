-- Purge derived trust-history snapshots for archived portfolio owners.
--
-- Archived books leave the trust cohort; `portfolio_trust_audit_history` rows
-- are recomputed snapshots (derived, not source data). Leaving archived rows
-- behind keeps retired books in the arena top-5 replay. Source rows in
-- portfolios, trades, portfolio_performance and portfolio_trust_audits are
-- never deleted.
--
-- Idempotent (plain DELETE, no schema change). The owner list duplicates
-- ARCHIVED_PORTFOLIO_OWNER_IDS in packages/config/models.json; the markers avoid
-- the `archived_owner_ids_begin` substring read by
-- apps/engine/tests/test_trade_broadcast_scope.py.

DELETE FROM public.portfolio_trust_audit_history h
USING public.portfolios p
WHERE h.portfolio_id = p.id
  AND p.owner_id IN (
    -- purge_list_begin
    'sys-daily-spy-MiniMax-M3',
    'sys-daily-spy-close-MiniMax-M3',
    'sys-daily-spy-deepseek-v4-flash',
    'sys-daily-spy-close-deepseek-v4-flash',
    'sys-daily-tlt-close-deepseek-v4-flash',
    'sys-daily-tlt-close-gpt-5.6-luna',
    'sys-daily-spy-close-jev-local-autoresearched',
    'sys-daily-spy-close-jev-four-regime-champion',
    'gpt-5.6-luna',
    'MiniMax-M3',
    'deepseek-v4-flash'
    -- purge_list_end
  );
