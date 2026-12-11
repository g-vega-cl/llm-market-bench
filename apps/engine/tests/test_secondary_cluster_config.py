"""Tests for secondary edge server (MiniPC) cluster configuration, replication, and failover scripts."""

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
ARCHIVE_DIR = REPO_ROOT / "docker" / "archive"

COMPOSE_SECONDARY = ARCHIVE_DIR / "docker-compose.secondary.yml"
NGINX_SECONDARY = ARCHIVE_DIR / "nginx.secondary.conf"
SETUP_PRIMARY_SCRIPT = ARCHIVE_DIR / "setup_primary_replication.sh"
BOOTSTRAP_REPLICA_SCRIPT = ARCHIVE_DIR / "bootstrap_replica.sh"
PROMOTE_SCRIPT = ARCHIVE_DIR / "promote_to_primary.sh"
DEPLOY_SCRIPT = ARCHIVE_DIR / "deploy_secondary.sh"
ENSURE_PROXY_SCRIPT = ARCHIVE_DIR / "ensure_proxy_config.sh"
DEPLOY_WEB_SCRIPT = ARCHIVE_DIR / "deploy_web.sh"

# Every deployer must hold its own per-host lock; the token is part of the lock path.
DEPLOYER_LOCKS = (
    (DEPLOY_WEB_SCRIPT, "benchify-deploy-web"),
    (DEPLOY_SCRIPT, "benchify-deploy-secondary"),
    (PROMOTE_SCRIPT, "benchify-promote-primary"),
)


def _code(content: str) -> str:
    """Script text with comment lines removed.

    Ordering assertions run against this, never the raw file: a script header that documents
    `--check-only` or `pg_stat_wal_receiver` would otherwise satisfy "the gate comes first" while the
    gate itself sat after the mutation.
    """
    return "\n".join(line for line in content.splitlines() if not line.lstrip().startswith("#"))


def test_secondary_compose_exists_and_sanitized():
    """Verify docker-compose.secondary.yml exists, declares required edge services, and leaks no secrets."""
    assert COMPOSE_SECONDARY.exists(), f"Missing {COMPOSE_SECONDARY}"
    content = COMPOSE_SECONDARY.read_text(encoding="utf-8")

    # Services verification
    assert "archive-db-replica:" in content
    assert "archive-postgrest:" in content
    assert "archive-proxy:" in content
    assert "free-llm-proxy:" in content

    # Secret hygiene: environment variable interpolation must be used
    assert "${POSTGRES_PASSWORD}" in content
    assert "${PGRST_JWT_SECRET}" in content
    assert "password123" not in content.lower()
    assert "secret123" not in content.lower()

    # Port bindings verification
    assert "3001:80" in content
    assert "8086:8086" in content


def test_nginx_secondary_method_routing_and_error_handling():
    """Verify nginx.secondary.conf splits reads and writes, and answers only transport failures."""
    assert NGINX_SECONDARY.exists(), f"Missing {NGINX_SECONDARY}"
    content = NGINX_SECONDARY.read_text(encoding="utf-8")

    # Method-based upstream mapping
    assert "map $request_method $upstream_backend" in content
    assert "GET     local_read_backend;" in content or "GET     http://archive-postgrest:3000" in content
    assert "POST    primary_write_backend;" in content or "POST    http://" in content

    # Only gateway codes are intercepted: a 503 from PostgREST carries message/code/hint/details,
    # and swallowing it replaced a parseable body with one the SDK could not validate.
    assert "error_page 502 504 = @upstream_failure" in content
    assert "error_page 502 503 504" not in content

    # A transport failure and an upstream 5xx are separate verdicts, and the body has to be
    # PostgREST-shaped JSON either way or the SDK raises a validation error instead of the cause.
    block = content.split("location @upstream_failure {", 1)[1].split("\n        }", 1)[0]
    assert 'if ($upstream_header_time = "-") {' in block, "no headers received is the transport case"
    returns = [ln for ln in block.splitlines() if "return 503 '" in ln]
    assert len(returns) == 2, "one body for an unreachable node, one for an upstream error"
    body_at = len("return 503 '")
    payloads = [
        json.loads(ln[ln.index("return 503 '") + body_at : ln.rindex("'")].removesuffix("\\n")) for ln in returns
    ]
    assert payloads[0]["code"] == "PGRST_EDGE_UNREACHABLE"
    assert payloads[1]["code"] == "PGRST_EDGE_UPSTREAM_ERROR"
    assert block.index("if ($upstream_header_time") < block.index("PGRST_EDGE_UNREACHABLE"), (
        "the unreachable body must be the conditional branch"
    )
    for payload in payloads:
        assert set(payload) >= {"message", "code", "hint", "details"}
        assert all(payload[field].strip() for field in ("message", "code", "hint", "details"))

    # A WireGuard path renegotiation is not a three-second event; the engine's client allows 30s.
    assert content.count("proxy_connect_timeout 10s;") >= 2
    assert "proxy_connect_timeout 3s;" not in content


def test_setup_primary_replication_script():
    """Verify setup_primary_replication.sh creates replication user, slot, and hba rules."""
    assert SETUP_PRIMARY_SCRIPT.exists(), f"Missing {SETUP_PRIMARY_SCRIPT}"
    content = SETUP_PRIMARY_SCRIPT.read_text(encoding="utf-8")

    assert "REPLICATION LOGIN" in content
    assert "minipc_standby_slot" in content
    assert "pg_create_physical_replication_slot" in content
    assert "pg_hba.conf" in content


def test_bootstrap_replica_script():
    """Verify bootstrap_replica.sh runs pg_basebackup with standby signal flags."""
    assert BOOTSTRAP_REPLICA_SCRIPT.exists(), f"Missing {BOOTSTRAP_REPLICA_SCRIPT}"
    content = BOOTSTRAP_REPLICA_SCRIPT.read_text(encoding="utf-8")

    assert "pg_basebackup" in content
    assert "-R" in content  # Automatically creates standby.signal and primary_conninfo
    assert "-S" in content
    assert "minipc_standby_slot" in content
    assert "replicator" in content


def test_promote_to_primary_script():
    """Verify promote_to_primary.sh promotes PostgreSQL and switches Nginx routing locally."""
    assert PROMOTE_SCRIPT.exists(), f"Missing {PROMOTE_SCRIPT}"
    content = PROMOTE_SCRIPT.read_text(encoding="utf-8")

    assert "pg_ctl promote" in content or "pg_promote" in content
    assert "nginx" in content.lower()
    assert "reload" in content.lower()


def test_deploy_secondary_script():
    """Verify deploy_secondary.sh contains remote sync, env validation, and docker invocation."""
    assert DEPLOY_SCRIPT.exists(), f"Missing {DEPLOY_SCRIPT}"
    content = DEPLOY_SCRIPT.read_text(encoding="utf-8")

    assert "cv-minipc@minipc" in content or "$TARGET_HOST" in content
    assert "docker-compose.secondary.yml" in content
    assert "rsync" in content or "scp" in content
    assert "restart archive-postgrest" in content
    assert "http://localhost:3001/rest/v1/" in content


def test_promote_has_replication_lag_gate():
    """Promotion must inspect pg_stat_wal_receiver and refuse a stale standby."""
    content = PROMOTE_SCRIPT.read_text(encoding="utf-8")

    for needle in (
        "pg_stat_wal_receiver",
        "pg_last_wal_receive_lsn",
        "pg_last_wal_replay_lsn",
        "PROMOTE_MAX_LAG_MB",
        "--force-lag",
        "--force-lag given",
    ):
        assert needle in content, f"promote_to_primary.sh is missing {needle!r}"

    # Both refusals (not streaming, lag over threshold) must say why.
    assert content.count("refusing to promote") >= 2

    # A gate that runs after the promotion is not a gate.
    code = _code(content)
    assert code.index("pg_stat_wal_receiver") < code.index("pg_ctl promote")


def test_deployers_take_a_per_host_lock():
    """deploy_web, deploy_secondary and promote_to_primary must not overlap on one host."""
    mutations = ("docker ", "rsync", "git -C", 'bash "')

    for path, token in DEPLOYER_LOCKS:
        content = path.read_text(encoding="utf-8")
        # Prose mentions rsync and docker freely; only executed lines can race.
        code = _code(content)

        assert code.count("flock -n 9") == 1, f"{path.name}: expected exactly one 'flock -n 9'"
        assert token in content, f"{path.name}: lock path must carry {token!r}"
        assert "hostname -s" in content, f"{path.name}: lock must be per host"

        first_mutation = min(code.index(m) for m in mutations if m in code)
        assert code.index("flock -n 9") < first_mutation, (
            f"{path.name}: the lock must be taken before any deploy work starts"
        )


def test_ensure_proxy_config_asserts_mount_source():
    """Byte equality is not enough: the container must mount the validated path."""
    content = ENSURE_PROXY_SCRIPT.read_text(encoding="utf-8")

    for needle in (".Mounts", ".Source", "realpath", "unexpected source"):
        assert needle in content, f"ensure_proxy_config.sh is missing {needle!r}"

    assert content.index(".Mounts") > content.index("running_md5"), (
        "the source assertion belongs with the byte comparison, not before it"
    )


def test_promote_refuses_wrong_host():
    """promote_to_primary.sh only makes sense on the MiniPC edge node."""
    content = PROMOTE_SCRIPT.read_text(encoding="utf-8")

    assert "run promote_to_primary.sh on the MiniPC" in content
    assert content.index("run promote_to_primary.sh on the MiniPC") < content.index("pg_is_in_recovery"), (
        "the host guard must precede any database inspection"
    )


def test_promote_supports_check_only():
    """--check-only evaluates the gates and exits without promoting."""
    content = PROMOTE_SCRIPT.read_text(encoding="utf-8")

    assert "--check-only" in content
    code = _code(content)
    assert code.index("--check-only") < code.index("pg_ctl promote")
