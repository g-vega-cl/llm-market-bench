import os
import re
from pathlib import Path


def _get_migration_dir() -> str:
    candidate = Path(__file__).resolve().parents[3] / "db" / "migrations"
    if candidate.is_dir():
        return str(candidate)
    raise FileNotFoundError(f"Could not find db/migrations directory at {candidate}")


def _get_migration_sql_files() -> list[tuple[str, str]]:
    migration_dir = _get_migration_dir()
    sql_files = sorted([f for f in os.listdir(migration_dir) if f.endswith(".sql")])
    result = []
    for filename in sql_files:
        filepath = os.path.join(migration_dir, filename)
        with open(filepath, encoding="utf-8") as f:
            result.append((filename, f.read()))
    return result


def test_new_tables_have_grants():
    migration_files = _get_migration_sql_files()
    cutoff_date_str = "20260513"

    for filename, content in migration_files:
        date_prefix = filename[:8]
        if not date_prefix.isdigit() or date_prefix <= cutoff_date_str:
            continue

        tables = re.findall(
            r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?([a-zA-Z0-9_]+)",
            content,
            re.IGNORECASE,
        )
        if tables and "GRANT " not in content.upper():
            raise AssertionError(
                f"Migration {filename} creates table(s) {tables} without explicit GRANTs (required after {cutoff_date_str}). "
                "REMEDIATION: Add `ALTER TABLE public.<table> ENABLE ROW LEVEL SECURITY;` and PostgREST `GRANT` statements."
            )


def test_all_active_tables_have_rls():
    """Verify that every active table in the public schema has Row Level Security enabled."""
    migration_files = _get_migration_sql_files()

    created_tables: set[str] = set()
    dropped_tables: set[str] = set()
    rls_enabled_tables: set[str] = set()

    for _filename, content in migration_files:
        created = re.findall(
            r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?([a-zA-Z0-9_]+)",
            content,
            re.IGNORECASE,
        )
        for t in created:
            created_tables.add(t.lower())

        dropped = re.findall(
            r"DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:public\.)?([a-zA-Z0-9_]+)",
            content,
            re.IGNORECASE,
        )
        for t in dropped:
            dropped_tables.add(t.lower())

        enabled = re.findall(
            r"ALTER\s+TABLE\s+(?:ONLY\s+)?(?:public\.)?([a-zA-Z0-9_]+)\s+ENABLE\s+ROW\s+LEVEL\s+SECURITY",
            content,
            re.IGNORECASE,
        )
        for t in enabled:
            rls_enabled_tables.add(t.lower())

    active_tables = created_tables - dropped_tables
    missing_rls = active_tables - rls_enabled_tables

    assert not missing_rls, (
        f"Active public tables missing Row-Level Security (RLS): {sorted(missing_rls)}. "
        "REMEDIATION: Add `ALTER TABLE public.<table> ENABLE ROW LEVEL SECURITY;` plus policies and PostgREST GRANTs."
    )


def test_all_active_tables_have_policies():
    """Verify that every active table in the public schema with RLS has at least one policy defined."""
    migration_files = _get_migration_sql_files()

    created_tables: set[str] = set()
    dropped_tables: set[str] = set()
    tables_with_policies: set[str] = set()

    for _filename, content in migration_files:
        created = re.findall(
            r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?([a-zA-Z0-9_]+)",
            content,
            re.IGNORECASE,
        )
        for t in created:
            created_tables.add(t.lower())

        dropped = re.findall(
            r"DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:public\.)?([a-zA-Z0-9_]+)",
            content,
            re.IGNORECASE,
        )
        for t in dropped:
            dropped_tables.add(t.lower())

        policies = re.findall(
            r"CREATE\s+POLICY\s+[\"\']?[^\"\'\n]+[\"\']?\s+ON\s+(?:public\.)?([a-zA-Z0-9_]+)",
            content,
            re.IGNORECASE,
        )
        for t in policies:
            tables_with_policies.add(t.lower())

    active_tables = created_tables - dropped_tables
    missing_policies = active_tables - tables_with_policies

    assert not missing_policies, (
        f"Active public tables missing RLS policies: {sorted(missing_policies)}. "
        "Every table with RLS enabled must define explicit access policies."
    )


def test_new_tables_have_rls_enabled_in_file():
    """Verify that any migration creating a table also enables RLS within the migration file itself."""
    migration_files = _get_migration_sql_files()
    cutoff_date_str = "20260513"
    # Known historical migrations prior to the enforcement gate where RLS was backfilled in a subsequent migration:
    known_exceptions = {"20260901000000_create_options_data_cache.sql"}

    for filename, content in migration_files:
        date_prefix = filename[:8]
        if not date_prefix.isdigit() or date_prefix <= cutoff_date_str:
            continue
        if filename in known_exceptions:
            continue

        tables = re.findall(
            r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?([a-zA-Z0-9_]+)",
            content,
            re.IGNORECASE,
        )
        for t in tables:
            has_rls = bool(
                re.search(
                    rf"ALTER\s+TABLE\s+(?:ONLY\s+)?(?:public\.)?{t}\s+ENABLE\s+ROW\s+LEVEL\s+SECURITY",
                    content,
                    re.IGNORECASE,
                )
            )
            assert has_rls, (
                f"Migration {filename} creates table '{t}' but does not enable RLS in the same file. "
                f"Every new table migration MUST include: ALTER TABLE public.{t} ENABLE ROW LEVEL SECURITY;"
            )


def test_no_tables_reference_auth_users():
    """Verify that no active tables have a foreign key constraint referencing auth.users.

    Auth is managed by Supabase Cloud while data lives in the self-hosted PostgreSQL
    archive DB. Tables in the archive DB must not have foreign key constraints to auth.users,
    as cloud user UUIDs will fail FK validation. Any historical table referencing auth.users
    must have a subsequent migration dropping the foreign key constraint.
    """
    migration_files = _get_migration_sql_files()

    tables_with_auth_fk: set[str] = set()
    dropped_auth_fk: set[str] = set()

    for _filename, content in migration_files:
        created_tables = re.findall(
            r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?([a-zA-Z0-9_]+)\s*\([^;]+REFERENCES\s+auth\.users",
            content,
            re.IGNORECASE,
        )
        for t in created_tables:
            tables_with_auth_fk.add(t.lower())

        dropped_constraints = re.findall(
            r"ALTER\s+TABLE\s+(?:ONLY\s+)?(?:public\.)?([a-zA-Z0-9_]+)\s+DROP\s+CONSTRAINT\s+(?:IF\s+EXISTS\s+)?([a-zA-Z0-9_]+)",
            content,
            re.IGNORECASE,
        )
        for table_name, constraint_name in dropped_constraints:
            if "user_id_fkey" in constraint_name.lower() or "auth" in constraint_name.lower():
                dropped_auth_fk.add(table_name.lower())

    active_auth_fks = tables_with_auth_fk - dropped_auth_fk
    assert not active_auth_fks, (
        f"Active public tables still reference auth.users: {sorted(active_auth_fks)}. "
        "Supabase Cloud Auth and the PostgreSQL archive DB are decoupled. "
        "Store cloud user UUIDs directly and drop the foreign key constraint."
    )


def test_exec_sql_revoked_from_public_anon_authenticated():
    """exec_sql is SECURITY DEFINER arbitrary SQL; it must not be executable by
    PUBLIC/anon/authenticated.

    A SECURITY DEFINER function that RETURN QUERY EXECUTE runs arbitrary SQL as the
    owner. With PostgreSQL's default EXECUTE TO PUBLIC still in place, any holder of
    the public anon key could bypass RLS through PostgREST by calling exec_sql. A
    migration must REVOKE execute from PUBLIC, anon, authenticated (service_role keeps
    it for the audit runner), and no migration may GRANT execute back to those roles.
    """
    migration_files = _get_migration_sql_files()
    exec_sql_migrations = [
        (filename, content) for filename, content in migration_files if "exec_sql" in content.lower()
    ]
    assert exec_sql_migrations, "Expected migrations that create/manage the exec_sql function"

    revoked_from_public = False
    for filename, content in exec_sql_migrations:
        upper = content.upper()

        # No migration may GRANT EXECUTE on exec_sql to PUBLIC/anon/authenticated.
        for grant in re.finditer(
            r"GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+PUBLIC\.EXEC_SQL\s*\([^)]*\)\s+TO\s+([^;]+);",
            upper,
        ):
            grantees = grant.group(1)
            for role in ("PUBLIC", "ANON", "AUTHENTICATED"):
                assert role not in grantees, (
                    f"{filename}: must not GRANT EXECUTE on exec_sql to {role} "
                    "(SECURITY DEFINER arbitrary SQL = RLS bypass via PostgREST)"
                )

        # Track a REVOKE that covers all three roles.
        revoke = re.search(
            r"REVOKE\s+ALL\s+ON\s+FUNCTION\s+PUBLIC\.EXEC_SQL\s*\([^)]*\)\s+FROM\s+([^;]+);",
            upper,
        )
        if revoke and all(role in revoke.group(1) for role in ("PUBLIC", "ANON", "AUTHENTICATED")):
            revoked_from_public = True

    assert revoked_from_public, (
        "No migration REVOKEs EXECUTE on exec_sql from PUBLIC, anon, authenticated. "
        "exec_sql is SECURITY DEFINER arbitrary SQL; the default EXECUTE TO PUBLIC lets "
        "any anon-key holder bypass RLS via PostgREST."
    )


def test_execute_sector_rebalance_revoked_from_public_anon_authenticated():
    """execute_sector_rebalance is SECURITY DEFINER (writes trades/portfolios/performance
    as the owner). It must not be executable by PUBLIC/anon/authenticated; only
    service_role (the engine) may call it.
    """
    migration_files = _get_migration_sql_files()
    rpc_migrations = [
        (filename, content) for filename, content in migration_files if "execute_sector_rebalance" in content.lower()
    ]
    assert rpc_migrations, "Expected a migration that creates/manages execute_sector_rebalance"

    revoked_from_public = False
    for filename, content in rpc_migrations:
        upper = content.upper()

        for grant in re.finditer(
            r"GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+PUBLIC\.EXECUTE_SECTOR_REBALANCE\s*\([^)]*\)\s+TO\s+([^;]+);",
            upper,
        ):
            grantees = grant.group(1)
            for role in ("PUBLIC", "ANON", "AUTHENTICATED"):
                assert role not in grantees, f"{filename}: must not GRANT EXECUTE on execute_sector_rebalance to {role}"

        revoke = re.search(
            r"REVOKE\s+ALL\s+ON\s+FUNCTION\s+PUBLIC\.EXECUTE_SECTOR_REBALANCE\s*\([^)]*\)\s+FROM\s+([^;]+);",
            upper,
        )
        if revoke and all(role in revoke.group(1) for role in ("PUBLIC", "ANON", "AUTHENTICATED")):
            revoked_from_public = True

    assert revoked_from_public, (
        "No migration REVOKEs EXECUTE on execute_sector_rebalance from PUBLIC, anon, "
        "authenticated. SECURITY DEFINER writes must be service_role-only."
    )


def test_find_unconstrained_status_columns_parser():
    """Verify the migration status-column ratchet catches missing CHECKs and ignores RPC params."""
    from sql_state_scan import find_unconstrained_status_columns

    assert find_unconstrained_status_columns(
        "CREATE TABLE public.jobs (id uuid, status TEXT NOT NULL DEFAULT 'pending');"
    ) == ["jobs.status"]
    assert (
        find_unconstrained_status_columns(
            "CREATE TABLE public.jobs (id uuid, status TEXT NOT NULL CHECK (status IN ('pending', 'done')));"
        )
        == []
    )
    assert (
        find_unconstrained_status_columns(
            "CREATE TABLE public.jobs (id uuid, delivery_status TEXT NOT NULL, "
            "CONSTRAINT chk_delivery CHECK (delivery_status IN ('queued', 'sent')));"
        )
        == []
    )
    # Multi-table migration: table A's CHECK must not mask table B's missing CHECK
    assert find_unconstrained_status_columns(
        "CREATE TABLE public.a (status TEXT CHECK (status IN ('x')));\nCREATE TABLE public.b (status TEXT NOT NULL);"
    ) == ["b.status"]
    assert find_unconstrained_status_columns(
        "ALTER TABLE public.trades ADD COLUMN IF NOT EXISTS sync_status TEXT;"
    ) == ["trades.sync_status"]
    assert find_unconstrained_status_columns(
        "ALTER TABLE public.trades ADD COLUMN alpaca_order_id TEXT DEFAULT NULL, "
        "ADD COLUMN alpaca_status TEXT DEFAULT NULL;"
    ) == ["trades.alpaca_status"]
    assert find_unconstrained_status_columns("ALTER TABLE IF EXISTS public.trades ADD COLUMN sync_status TEXT") == [
        "trades.sync_status"
    ]
    assert (
        find_unconstrained_status_columns(
            "ALTER TABLE public.trades ADD COLUMN sync_status TEXT;\n"
            "ALTER TABLE public.trades ADD CONSTRAINT chk_sync CHECK (sync_status IN ('ok', 'err'));"
        )
        == []
    )
    assert (
        find_unconstrained_status_columns(
            "CREATE OR REPLACE FUNCTION public.foo(p_alpaca_status TEXT DEFAULT NULL) RETURNS void AS $$ BEGIN END; $$ LANGUAGE plpgsql;"
        )
        == []
    )


def test_new_status_text_columns_have_check_constraints():
    """Any migration after 20261210 adding a *status TEXT column must declare a CHECK constraint."""
    from sql_state_scan import find_unconstrained_status_columns

    cutoff_date_str = "20261210"
    for filename, content in _get_migration_sql_files():
        date_prefix = filename[:8]
        if not date_prefix.isdigit() or date_prefix <= cutoff_date_str:
            continue
        unconstrained = find_unconstrained_status_columns(content)
        assert not unconstrained, (
            f"Migration {filename} adds unconstrained *status TEXT column(s) {unconstrained}. "
            "Add an explicit CHECK constraint enumerating valid states (see wiki/concepts/state-machines.md)."
        )


def test_security_definer_mutating_rpcs_revoked_from_public_anon_authenticated():
    """Sensitive SECURITY DEFINER mutating RPCs must revoke PUBLIC/anon/authenticated and pin search_path."""
    migration_files = _get_migration_sql_files()
    protected_rpcs = (
        "open_daily_session_leg",
        "close_daily_session_leg",
        "open_system_short",
        "close_system_short",
        "pop_next_queue_item",
        "cleanup_old_market_feelings",
        "cleanup_old_correlation_runs",
    )
    for fn_name in protected_rpcs:
        revoked = False
        pinned_search_path = False
        re_grant = re.compile(
            rf"GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+(?:PUBLIC\.)?{fn_name.upper()}\s*\([^)]*\)\s+TO\s+([^;]+);",
            re.IGNORECASE,
        )
        re_revoke = re.compile(
            rf"REVOKE\s+ALL\s+ON\s+FUNCTION\s+(?:PUBLIC\.)?{fn_name.upper()}\s*\([^)]*\)\s+FROM\s+([^;]+);",
            re.IGNORECASE,
        )
        re_search_path = re.compile(
            rf"ALTER\s+FUNCTION\s+(?:PUBLIC\.)?{fn_name.upper()}\s*\([^)]*\)\s+SET\s+SEARCH_PATH\s*=",
            re.IGNORECASE,
        )
        for _filename, content in migration_files:
            if fn_name not in content.lower():
                continue
            upper = content.upper()
            if (rev := re_revoke.search(upper)) and all(r in rev.group(1) for r in ("PUBLIC", "ANON", "AUTHENTICATED")):
                revoked = True
            for g in re_grant.finditer(upper):
                if revoked and any(r in g.group(1) for r in ("PUBLIC", "ANON", "AUTHENTICATED")):
                    revoked = False
            if re_search_path.search(upper):
                pinned_search_path = True
        assert revoked, f"SECURITY DEFINER RPC {fn_name} must be revoked from PUBLIC, anon, authenticated"
        assert pinned_search_path, f"SECURITY DEFINER RPC {fn_name} must pin SET search_path = public"


def test_tool_execution_logs_managed_with_rls_in_migrations():
    """tool_execution_logs must be captured in db/migrations with RLS enabled and explicit policy."""
    combined = "\n".join(content for _, content in _get_migration_sql_files())
    assert re.search(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?tool_execution_logs", combined, re.I)
    assert re.search(
        r"ALTER\s+TABLE\s+(?:ONLY\s+)?(?:public\.)?tool_execution_logs\s+ENABLE\s+ROW\s+LEVEL\s+SECURITY",
        combined,
        re.I,
    )
    assert re.search(r"CREATE\s+POLICY\s+[^;]+ON\s+(?:public\.)?tool_execution_logs", combined, re.I)
