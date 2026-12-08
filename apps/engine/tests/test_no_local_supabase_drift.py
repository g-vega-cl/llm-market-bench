"""Guardrail test ensuring local database code does not drift back to Supabase naming."""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

ALLOWED_PYTHON_SUPABASE_IMPORTS = {
    "apps/engine/core/db.py",
    "apps/engine/sync_knowledge_db.py",
    "apps/engine/sync_knowledge_documents.py",
}

ALLOWED_WEB_SUPABASE_IMPORTS = {
    "apps/web/src/lib/db.ts",
    "apps/web/src/lib/db.test.ts",
    "apps/web/src/lib/auth.ts",
    "apps/web/src/lib/auth.test.ts",
    "apps/web/src/lib/auth-client.ts",
}

ALLOWED_SUPABASE_PROJECT_URL_FILES = {
    "apps/engine/core/config.py",
    "apps/engine/notifications/relay.py",
    "apps/engine/tests/test_docker_archive_secrets.py",
}

FORBIDDEN_PYTHON_SYMBOL_RE = re.compile(
    r"\b(?:get_supabase_client|get_async_supabase_client|is_transient_supabase_error|SUPABASE_RETRIES)\b"
)
SUPABASE_PROJECT_URL_RE = re.compile(r"\bSUPABASE_PROJECT_URL\b")
PYTHON_SUPABASE_IMPORT_RE = re.compile(r"^\s*(?:from|import)\s+supabase\b", re.MULTILINE)
WEB_SUPABASE_IMPORT_RE = re.compile(r"""from\s+['"]@supabase/""")


def test_db_directory_replaces_supabase_directory():
    assert (REPO_ROOT / "db" / "migrations").is_dir()
    assert (REPO_ROOT / "db" / "tests").is_dir()
    assert not (REPO_ROOT / "supabase").exists()


def test_database_types_renamed():
    assert (REPO_ROOT / "packages" / "database" / "database-types.ts").is_file()
    assert not (REPO_ROOT / "packages" / "database" / "supabase-types.ts").exists()


SKIP_DIR_PARTS = {"__pycache__", ".venv", ".scratch", "site-packages", ".pytest_cache", ".ruff_cache"}


def test_no_supabase_client_drift_in_python():
    offenders: list[str] = []
    for root_dir in (REPO_ROOT / "apps" / "engine", REPO_ROOT / "tests"):
        for path in root_dir.rglob("*.py"):
            rel = path.relative_to(REPO_ROOT).as_posix()
            if rel == "apps/engine/tests/test_no_local_supabase_drift.py" or SKIP_DIR_PARTS.intersection(path.parts):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if rel not in ALLOWED_PYTHON_SUPABASE_IMPORTS and PYTHON_SUPABASE_IMPORT_RE.search(text):
                offenders.append(f"{rel}: direct `supabase` import")
            if FORBIDDEN_PYTHON_SYMBOL_RE.search(text):
                offenders.append(f"{rel}: legacy supabase client symbol")
            if rel not in ALLOWED_SUPABASE_PROJECT_URL_FILES and SUPABASE_PROJECT_URL_RE.search(text):
                offenders.append(f"{rel}: legacy SUPABASE_PROJECT_URL reference")
    assert not offenders, "\n".join(offenders)


def test_no_supabase_sdk_drift_in_web():
    offenders: list[str] = []
    for path in (REPO_ROOT / "apps" / "web" / "src").rglob("*.ts*"):
        rel = path.relative_to(REPO_ROOT).as_posix()
        if rel in ALLOWED_WEB_SUPABASE_IMPORTS:
            continue
        text = path.read_text(encoding="utf-8")
        if WEB_SUPABASE_IMPORT_RE.search(text):
            offenders.append(f"{rel}: direct `@supabase/` import")
    assert not offenders, "\n".join(offenders)
