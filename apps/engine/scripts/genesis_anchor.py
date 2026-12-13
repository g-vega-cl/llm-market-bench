"""One-time deploy CLI to anchor Benchify's historical Genesis Snapshot at Base nonce 0 + Bitcoin OTS."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

ENGINE_ROOT = Path(__file__).resolve().parents[1]
if str(ENGINE_ROOT) not in sys.path:
    sys.path.insert(0, str(ENGINE_ROOT))

from anchoring.base_client import DEFAULT_BASE_RPC, BaseAnchorClient  # noqa: E402
from anchoring.daily_seal import seal_session  # noqa: E402
from anchoring.ots_client import OpenTimestampsClient  # noqa: E402
from core.db import get_db_client  # noqa: E402


async def _run() -> int:
    priv_key = os.getenv("BASE_ANCHOR_PRIVATE_KEY", "").strip()
    if not priv_key:
        print("ERROR: BASE_ANCHOR_PRIVATE_KEY is required to publish the genesis snapshot.", file=sys.stderr)
        return 1
    rpc_url = os.getenv("BASE_RPC_URL", DEFAULT_BASE_RPC).strip()
    fallback_url = os.getenv("BASE_RPC_FALLBACK_URL", DEFAULT_BASE_RPC).strip()
    sb = get_db_client()

    existing = (
        sb.table("daily_ledger_seals")
        .select("session_date, base_tx_hash")
        .eq("session_date", "genesis")
        .limit(1)
        .execute()
    )
    if existing.data:
        print(f"Genesis snapshot already published: {json.dumps(existing.data[0])}")
        return 0

    base_client = BaseAnchorClient(private_key=priv_key, rpc_url=rpc_url, fallback_rpc_url=fallback_url)
    ots_client = OpenTimestampsClient()
    seal = await seal_session(sb, base_client, ots_client, session_date="genesis", seal_kind="genesis")
    print(
        json.dumps(
            {
                "session_date": seal["session_date"],
                "merkle_root": seal["merkle_root"],
                "base_tx_hash": seal["base_tx_hash"],
                "base_nonce": seal["base_nonce"],
                "trade_count": seal["trade_count"],
                "ots_status": seal["ots_status"],
            },
            indent=2,
        )
    )
    return 0


def main() -> int:
    return asyncio.run(_run())


if __name__ == "__main__":
    raise SystemExit(main())
