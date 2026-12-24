"""Live Demo verification of eToro close guard + managed equity isolation.

Uses real eToro Demo API and real public.etoro_orders table; cleans up all test rows.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

worktree_engine = Path.cwd() / "apps" / "engine"
sys.path.insert(0, str(worktree_engine))

from core.db import get_db_client
from execution.etoro_mirror import (
    _handle_close_trade,
    _live_position_map,
    _managed_open_value_usd,
    build_etoro_client,
)


def main() -> None:
    client = build_etoro_client(mode="demo")
    assert client is not None and client.mode == "demo"
    sb = get_db_client()
    portfolio = (
        sb.table("portfolios")
        .select("id,owner_id,total_equity,cash_balance")
        .eq("owner_id", "gemini-flash-lite")
        .execute()
        .data[0]
    )

    test_trade_ids: list[str] = []
    orig_close = client.close_position
    close_calls: list[dict] = []

    def _spy_close(*args, **kwargs):
        close_calls.append({"args": args, "kwargs": kwargs})
        return orig_close(*args, **kwargs)

    client.close_position = _spy_close  # type: ignore[method-assign]

    try:
        with client:
            snapshot = client.get_portfolio()
            live_positions = _live_position_map(snapshot)
            managed_val = _managed_open_value_usd(sb, "demo", live_positions)
            print(
                f"Live Demo credit=${snapshot['credit']}, total_positions={len(live_positions)}, "
                f"managed_open_value_usd=${managed_val} (personal positions excluded)"
            )
            assert managed_val == Decimal("0.00"), f"Expected $0 managed open, got {managed_val}"

            # 1. Pre-existing Benchify SELL with NO matching etoro_orders OPEN_LONG
            t1 = str(uuid4())
            test_trade_ids.append(t1)
            now = datetime.now(UTC)
            out1 = _handle_close_trade(
                sb,
                client,
                trade={
                    "id": t1,
                    "portfolio_id": portfolio["id"],
                    "ticker": "AVGO",
                    "signal": "SELL",
                    "quantity": 5,
                    "price": 400.0,
                    "executed_at": (now - timedelta(seconds=10)).isoformat(),
                },
                portfolio=portfolio,
                now=now,
                live_positions=live_positions,
            )
            assert out1 == "skipped", f"Expected skipped, got {out1}"
            assert close_calls == [], f"Unexpected Demo close calls: {close_calls}"
            row1 = sb.table("etoro_orders").select("status,error_message").eq("trade_id", t1).execute().data[0]
            print(f"Case 1 (unmatched SELL) -> outcome={out1}, db_status={row1['status']}, close_calls=0")

            # 2. FILLED OPEN_LONG row whose etoro_position_id is MISSING from live Demo portfolio
            open_tid = str(uuid4())
            close_tid = str(uuid4())
            test_trade_ids.extend([open_tid, close_tid])
            sb.table("etoro_orders").insert(
                {
                    "trade_id": open_tid,
                    "mode": "demo",
                    "owner_id": "gemini-flash-lite",
                    "source_ticker": "AAPL",
                    "source_signal": "BUY",
                    "execution_ticker": "AAPL",
                    "execution_action": "OPEN_LONG",
                    "instrument_id": 1001,
                    "x_request_id": str(uuid4()),
                    "amount_usd": 250.0,
                    "remaining_amount_usd": 250.0,
                    "units": 0.72,
                    "remaining_units": 0.72,
                    "etoro_position_id": 999999999,  # guaranteed not live on Demo
                    "status": "FILLED",
                    "closed_at": None,
                }
            ).execute()
            out2 = _handle_close_trade(
                sb,
                client,
                trade={
                    "id": close_tid,
                    "portfolio_id": portfolio["id"],
                    "ticker": "AAPL",
                    "signal": "SELL",
                    "quantity": 3,
                    "price": 344.0,
                    "executed_at": now.isoformat(),
                },
                portfolio=portfolio,
                now=now,
                live_positions=live_positions,
            )
            assert out2 == "skipped", f"Expected skipped, got {out2}"
            assert close_calls == [], f"Unexpected Demo close calls: {close_calls}"
            reconciled = (
                sb.table("etoro_orders")
                .select("closed_at,remaining_units,remaining_amount_usd")
                .eq("trade_id", open_tid)
                .execute()
                .data[0]
            )
            assert reconciled["closed_at"] is not None
            assert float(reconciled["remaining_units"]) == 0.0
            assert float(reconciled["remaining_amount_usd"]) == 0.0
            print(
                f"Case 2 (missing live positionID) -> outcome={out2}, reconciled_closed_at={reconciled['closed_at']}, "
                f"remaining_usd={reconciled['remaining_amount_usd']}, close_calls=0"
            )
    finally:
        if test_trade_ids:
            sb.table("etoro_orders").delete().in_("trade_id", test_trade_ids).execute()
            print(f"Cleaned up {len(test_trade_ids)} synthetic test rows from etoro_orders.")


if __name__ == "__main__":
    main()
