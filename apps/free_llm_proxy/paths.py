"""Resolve the audit database location without importing the proxy's settings.

``config`` refuses to import without ``FREE_PROXY_MASTER_KEY``; the maintenance CLI
and ``AuditDB`` must still be able to locate the file, so the path logic lives here
with no key requirement and no import side effects.
"""

from __future__ import annotations

import os
from pathlib import Path

DATA_SUBDIR = Path("llm-market-bench") / "free-llm-proxy"
DB_FILENAME = "free_llm_proxy.db"


def data_dir() -> Path:
    """Host state directory: ``$XDG_DATA_HOME`` or ``~/.local/share``.

    Deliberately outside the repository: the database is live telemetry, and a
    checkout-level ``git clean -xdf`` must not be able to delete it.
    """
    base = os.environ.get("XDG_DATA_HOME", "").strip()
    root = Path(base) if base else Path.home() / ".local" / "share"
    return root / DATA_SUBDIR


def default_db_path() -> Path:
    return data_dir() / DB_FILENAME


def resolve_db_path() -> str:
    """``SQLITE_DB_PATH`` when set and non-empty, else the XDG default.

    An explicit empty value must fall through, not resolve to ``""``: the proxy's
    ``.env.example`` ships the key with no value. A *relative* override is refused
    outright — it resolves against whatever the current directory happens to be (the
    container's ``/app/apps/free_llm_proxy``, systemd's ``$REPO_ROOT``, an interactive
    shell), which silently writes telemetry into the checkout.
    """
    override = os.environ.get("SQLITE_DB_PATH", "").strip()
    if not override:
        return str(default_db_path())
    if override == ":memory:":
        return override
    resolved = Path(override).expanduser()
    if not resolved.is_absolute():
        raise RuntimeError(
            f"SQLITE_DB_PATH must be an absolute path, got {override!r}. "
            f"Relative values resolve differently per process; use "
            f"{default_db_path()} or an absolute path."
        )
    return str(resolved)
