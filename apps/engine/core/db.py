import asyncio
import inspect
import re
import time
from collections.abc import Callable
from typing import Any, TypeVar

import httpx
from supabase import (
    AsyncClient as AsyncDbClient,
)
from supabase import (
    AsyncClientOptions,
    ClientOptions,
    create_async_client,
)
from supabase import (
    Client as DbClient,
)
from supabase import (
    create_client as create_db_client,
)

from .config import ARCHIVE_DB_SERVICE_ROLE_KEY, ARCHIVE_DB_URL, logger

T = TypeVar("T")

DB_RETRIES = 3

_db_client: DbClient | None = None
_db_async_client: AsyncDbClient | None = None


def _validate_config():
    """Raise if Archive DB configuration is missing."""
    if not ARCHIVE_DB_URL or not ARCHIVE_DB_SERVICE_ROLE_KEY:
        error_msg = "Archive DB configuration missing: ensure ARCHIVE_DB_URL and ARCHIVE_DB_SERVICE_ROLE_KEY are set."
        logger.error(error_msg)
        raise ValueError(error_msg)


def _build_client_options():
    """Build ClientOptions with a configured httpx client."""
    http_client = httpx.Client(
        timeout=httpx.Timeout(30.0, connect=15.0),
        verify=True,
    )
    return ClientOptions(
        httpx_client=http_client,
        postgrest_client_timeout=30.0,
        storage_client_timeout=30,
    )


def _build_async_client_options():
    """Build AsyncClientOptions with a configured httpx async client."""
    http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(30.0, connect=15.0),
        verify=True,
    )
    return AsyncClientOptions(
        httpx_client=http_client,
        postgrest_client_timeout=30.0,
        storage_client_timeout=30,
    )


def get_db_client() -> DbClient:
    """Return the shared sync Archive DB client (singleton).

    Creates the client on first call and caches it for all subsequent
    calls. If ``create_db_client()`` ever becomes async in a future
    SDK version, this function detects it and resolves the
    coroutine.

    Returns:
        A configured sync Archive DB client instance.

    Raises:
        ValueError: If Archive DB configuration is missing.
    """
    global _db_client
    if _db_client is not None:
        return _db_client

    _validate_config()
    options = _build_client_options()
    result = create_db_client(ARCHIVE_DB_URL, ARCHIVE_DB_SERVICE_ROLE_KEY, options=options)

    if inspect.iscoroutine(result):
        logger.warning(
            "create_db_client returned a coroutine — "
            "resolving synchronously. Consider migrating to "
            "``await get_async_db_client()``."
        )
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
        result = loop.run_until_complete(result)

    _db_client = result
    return _db_client


async def get_async_db_client() -> AsyncDbClient:
    """Return the shared async Archive DB client (singleton).

    Creates the async client on first call and caches it. Prefer this
    over ``get_db_client()`` in async code paths.

    Returns:
        A configured async Archive DB client instance.

    Raises:
        ValueError: If Archive DB configuration is missing.
    """
    global _db_async_client
    if _db_async_client is not None:
        return _db_async_client

    _validate_config()
    options = _build_async_client_options()
    _db_async_client = await create_async_client(ARCHIVE_DB_URL, ARCHIVE_DB_SERVICE_ROLE_KEY, options=options)
    return _db_async_client


_TRANSIENT_HTTP_STATUS_RE = re.compile(r"(?<![a-f0-9.$.-])(429|502|503|504)(?![a-f0-9.])")

# The MiniPC edge answers an unreachable upstream with this code. postgrest's APIError keeps
# `code` but not the body's `status`, so the text carries no 5xx token: without this check the
# retry that the old (unparseable) body took by accident is skipped by the new, parseable one.
_EDGE_UNREACHABLE_CODE = "PGRST_EDGE_UNREACHABLE"


def is_transient_db_error(exc: Exception) -> bool:
    """Check if an exception is a transient database/PostgREST error worth retrying."""
    # Deterministic PL/pgSQL RAISE EXCEPTION (SQLSTATE P0001) must fail fast
    if getattr(exc, "code", None) == "P0001":
        return False

    if getattr(exc, "code", None) == _EDGE_UNREACHABLE_CODE:
        return True

    status_code = getattr(exc, "status_code", None)
    if status_code in {429, 502, 503, 504}:
        return True

    error_str = str(exc).lower()
    if "p0001" in error_str:
        return False

    if _TRANSIENT_HTTP_STATUS_RE.search(error_str):
        return True

    transient_keywords = [
        "bad gateway",
        "service unavailable",
        "gateway timeout",
        "too many requests",
        "connection error",
        "connection reset",
        "network error",
        "timeout",
        "timed out",
        "could not connect",
        "connection refused",
    ]
    return any(kw in error_str for kw in transient_keywords)


def with_retry[T](operation: Callable[[], T], operation_name: str = "operation") -> T:
    """Execute a database operation with retry logic and exponential backoff.

    Retries on transient errors (502, 503, 504, timeouts, connection errors).

    Args:
        operation: A callable that performs the database operation.
        operation_name: Human-readable name for logging purposes.

    Returns:
        The result of the operation.

    Raises:
        The last exception if all retries are exhausted.
    """
    last_exception = None

    for attempt in range(1, DB_RETRIES + 1):
        try:
            return operation()
        except Exception as exc:
            last_exception = exc

            if not is_transient_db_error(exc):
                logger.exception(f"{operation_name} failed with non-transient error")
                raise

            if attempt < DB_RETRIES:
                wait_time = 2 ** (attempt - 1)
                logger.warning(
                    f"{operation_name} failed (attempt {attempt}/{DB_RETRIES}), retrying in {wait_time}s. Error: {exc}"
                )
                time.sleep(wait_time)
            else:
                logger.exception(f"{operation_name} failed after {DB_RETRIES} attempts")

    raise last_exception


async def async_with_retry[T](operation: Callable[[], T], operation_name: str = "operation") -> T:
    """Execute a synchronous database operation in a worker thread with async retry backoff."""
    last_exception: Exception | None = None

    for attempt in range(1, DB_RETRIES + 1):
        try:
            return await asyncio.to_thread(operation)
        except Exception as exc:
            last_exception = exc

            if not is_transient_db_error(exc):
                logger.exception(f"{operation_name} failed with non-transient error")
                raise

            if attempt < DB_RETRIES:
                wait_time = 2 ** (attempt - 1)
                logger.warning(
                    f"{operation_name} failed (attempt {attempt}/{DB_RETRIES}), retrying in {wait_time}s. Error: {exc}"
                )
                await asyncio.sleep(wait_time)
            else:
                logger.exception(f"{operation_name} failed after {DB_RETRIES} attempts")

    assert last_exception is not None
    raise last_exception


def bulk_upsert_newsletter_snapshots(
    client: DbClient, data: list[dict[str, Any]], batch_size: int = 5
) -> list[dict[str, Any]]:
    """Upsert multiple newsletter snapshots into the database in batched chunks.

    Uses the composite unique constraint (date, source_id) for idempotency,
    preventing duplicate entries if the job restarts.

    Args:
        client: The Supabase client instance.
        data: List of dictionaries containing newsletter snapshot fields.
        batch_size: Number of records per HTTP upsert request (default 5).

    Returns:
        The upserted rows data as a list of dictionaries.

    Raises:
        Exception: If any batch upsert operation fails.
    """
    if not data:
        return []

    payloads = [
        {
            "source_id": item["source_id"],
            "chunk_hash": item["chunk_hash"],
            "sender": item["sender"],
            "subject": item["subject"],
            "content": item["content"],
            "date": item["date"],
        }
        for item in data
    ]

    all_upserted = []
    for i in range(0, len(payloads), batch_size):
        chunk = payloads[i : i + batch_size]
        try:
            response = with_retry(
                lambda c=chunk: client.table("newsletter_snapshots").upsert(c, on_conflict="date,source_id").execute(),
                f"bulk_upsert_newsletter_snapshots_batch_{i // batch_size + 1}",
            )
            if response.data:
                all_upserted.extend(response.data)
        except Exception as e:
            logger.exception(f"Failed to bulk upsert batch starting at index {i}: {e}")
            raise

    return all_upserted


def upsert_newsletter_snapshot(client: DbClient, data: dict[str, Any]) -> dict[str, Any]:
    """Upsert a newsletter snapshot into the database.

    Uses the composite unique constraint (date, source_id) for idempotency,
    preventing duplicate entries if the job restarts.

    Args:
        client: The Supabase client instance.
        data: Dictionary containing newsletter snapshot fields:
            - source_id: Unique identifier for the newsletter chunk
            - chunk_hash: SHA-256 hash of the content
            - sender: Email sender address
            - subject: Email subject line
            - content: Processed email body text
            - date: ISO format datetime string

    Returns:
        The upserted row data as a dictionary.

    Raises:
        Exception: If the upsert operation fails.
    """
    payload = {
        "source_id": data["source_id"],
        "chunk_hash": data["chunk_hash"],
        "sender": data["sender"],
        "subject": data["subject"],
        "content": data["content"],
        "date": data["date"],
    }

    try:
        response = with_retry(
            lambda: client.table("newsletter_snapshots").upsert(payload, on_conflict="date,source_id").execute(),
            "upsert_newsletter_snapshot",
        )

        return response.data[0] if response.data else {}
    except Exception as e:
        logger.exception(f"Failed to upsert snapshot for {data.get('source_id')}: {e}")
        raise
