-- `recipe_desk_feed.id` is a serial column and `service_role` was granted ALL on the
-- TABLE only, so every insert died on the sequence:
--   42501 permission denied for sequence recipe_desk_feed_id_seq   (2026-12-02 17:31Z)
-- The writer deleted the tape before inserting, so the desk feed sat at 0 rows and was
-- re-wiped on every refresh.
--
-- Granting every sequence in the schema, not just this one: the same trap is one new
-- serial column away, and a table-level grant never implies it.

GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO service_role;

ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO service_role;

GRANT USAGE, SELECT ON SEQUENCE public.recipe_desk_feed_id_seq TO service_role;

NOTIFY pgrst, 'reload schema';
