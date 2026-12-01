"""Verify domain-slice tests outside apps/engine/tests/ inherit root conftest hermetic guards."""

import socket
import time

import pytest

from execution.providers.massive import _MASSIVE_LIMITER


def test_domain_slice_blocks_external_sockets_without_tests_conftest():
    """Vertical-slice tests must raise RuntimeError on outbound TCP/DNS even when run alone."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError, match="External network connection blocked during test"):
            sock.connect(("8.8.8.8", 443))
    finally:
        sock.close()


@pytest.mark.asyncio
async def test_domain_slice_bypasses_massive_rate_limiter_when_run_alone():
    """_MASSIVE_LIMITER.acquire must be pre-mocked (<0.5s) by root conftest across domain slices."""
    start = time.perf_counter()
    for _ in range(10):
        await _MASSIVE_LIMITER.acquire()
    assert time.perf_counter() - start < 0.5
