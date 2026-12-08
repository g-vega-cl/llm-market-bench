"""Shared pytest fixtures for root-level tests."""

import os
import pytest

# Set dummy environment variables BEFORE imports happen during test collection
# This prevents get_db_client() from raising ValueError at import/init time
if not os.getenv("ARCHIVE_DB_URL"):
    os.environ["ARCHIVE_DB_URL"] = "https://mock.supabase.co"
if not os.getenv("ARCHIVE_DB_SERVICE_ROLE_KEY"):
    os.environ["ARCHIVE_DB_SERVICE_ROLE_KEY"] = "mock-key"

@pytest.fixture(autouse=True, scope="session")
def setup_test_env():
    """No-op fixture to ensure session env is ready (already set at module level)."""
    pass
