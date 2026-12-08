-- `order_attestations` is written by the engine, which connects as `service_role`
-- through PostgREST — not as the table owner. A fresh table grants that role nothing,
-- so the reconciler's first production run read 500 venue records and wrote zero rows
-- with `42501 permission denied for table order_attestations`.
--
-- Grant exactly what the receipt book needs: the engine inserts and refreshes rows,
-- and nothing else writes. Reads stay public (see the SELECT grants in the table's
-- own migration).

GRANT SELECT, INSERT, UPDATE ON public.order_attestations TO service_role;
GRANT SELECT ON public.attestation_feed TO service_role;
GRANT SELECT ON public.attestation_coverage_daily TO service_role;
