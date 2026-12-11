"""Max Pain audit-trail writer.

Persists what the nightly/intraday strategy actually computed: one append-only snapshot
per ticker per tick (`max_pain_snapshots`) and the immutable open-interest chain behind
each strike (`max_pain_chains`). Every write is best-effort — a history failure is logged
and swallowed, because the audit trail must never block or roll back a trade.
"""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from core.config import logger

ET = ZoneInfo("America/New_York")

SNAPSHOT_TABLE = "max_pain_snapshots"
CHAIN_TABLE = "max_pain_chains"
SNAPSHOT_CONFLICT = "portfolio_id,ticker,phase,tick_key"
CHAIN_CONFLICT = "ticker,expiration"

# Columns of max_pain_snapshots the attempt dict supplies (identity fields are added later).
_SNAPSHOT_FIELDS: tuple[str, ...] = (
    "ticker",
    "phase",
    "outcome",
    "skip_reason",
    "expiration",
    "strike",
    "spot",
    "discount_pct",
    "oi_date",
    "oi_age_days",
    "n_strikes",
    "n_contracts",
    "put_call_oi_ratio",
    "source",
    "jev_choice",
    "jev_confidence",
    "should_exit",
    "exit_reason",
    "entry_price",
    "trade_id",
)


def tick_key(now_et: datetime) -> str:
    """ET second bucket: an immediate retry of the same tick cannot duplicate a row,
    while two genuine runs inside the same minute both survive."""
    return now_et.astimezone(ET).strftime("%Y-%m-%dT%H:%M:%S")


def build_attempt(
    ticker: str,
    phase: str,
    outcome: str,
    metrics: dict[str, Any] | None = None,
    *,
    skip_reason: str | None = None,
    spot: float | None = None,
    discount_pct: float | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """One audit row for a ticker the task examined, plus the chain it was derived from."""
    m = metrics or {}
    row: dict[str, Any] = {
        "ticker": ticker.upper().strip(),
        "phase": phase,
        "outcome": outcome,
        "skip_reason": skip_reason,
        "expiration": m.get("expiration"),
        "strike": m.get("max_pain"),
        "spot": spot,
        "discount_pct": discount_pct,
        "oi_date": m.get("oi_date"),
        "oi_age_days": m.get("oi_age_days"),
        "n_strikes": m.get("n_strikes"),
        "n_contracts": m.get("n_contracts"),
        "put_call_oi_ratio": m.get("put_call_oi_ratio"),
        "source": m.get("source"),
        "trade_id": None,
        # Consumed by _chain_rows; never sent to the snapshot table.
        "_chain": m.get("oi_by_strike"),
    }
    row.update(extra)
    return row


def _snapshot_rows(
    portfolio_id: Any, session_date: str, captured_at: datetime, attempts: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    rows = []
    for attempt in attempts:
        row = {field: attempt.get(field) for field in _SNAPSHOT_FIELDS}
        row["portfolio_id"] = str(portfolio_id)
        row["session_date"] = session_date
        row["tick_key"] = tick_key(captured_at)
        # Stamp the tick start explicitly: the insert runs after every HTTP call and trade,
        # so the column default would disagree with tick_key across a minute boundary.
        row["captured_at"] = captured_at.isoformat()
        rows.append(row)
    return rows


def _chain_rows(attempts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One chain row per (ticker, expiration) in this tick — the first complete one wins.

    The chain columns are NOT NULL and the rows ship as one bulk upsert, so a partial
    attempt is skipped rather than allowed to reject every ticker's chain.
    """
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for attempt in attempts:
        chain = attempt.get("_chain")
        ticker = attempt.get("ticker")
        expiration = attempt.get("expiration")
        if not chain or not ticker or not expiration or (ticker, expiration) in rows:
            continue
        if attempt.get("strike") is None or attempt.get("n_strikes") is None or attempt.get("n_contracts") is None:
            continue
        rows[(ticker, expiration)] = {
            "ticker": ticker,
            "expiration": expiration,
            "strike": attempt.get("strike"),
            "open_interest_date": attempt.get("oi_date"),
            "n_strikes": attempt.get("n_strikes"),
            "n_contracts": attempt.get("n_contracts"),
            "source": attempt.get("source"),
            "oi_by_strike": chain,
        }
    return list(rows.values())


def record_max_pain_history(
    client: Any,
    *,
    portfolio_id: Any,
    session_date: str,
    captured_at: datetime,
    attempts: list[dict[str, Any]],
) -> int:
    """Write this tick's chains and snapshots. Returns the snapshot rows written.

    Never raises: a missing client is a silent no-op and any Supabase error is logged.
    """
    if client is None or not attempts:
        return 0

    chains = _chain_rows(attempts)
    if chains:
        try:
            (client.table(CHAIN_TABLE).upsert(chains, on_conflict=CHAIN_CONFLICT, ignore_duplicates=True).execute())
        except Exception:
            logger.exception("Max Pain chain history write failed")

    rows = _snapshot_rows(portfolio_id, session_date, captured_at, attempts)
    try:
        response = (
            client.table(SNAPSHOT_TABLE).upsert(rows, on_conflict=SNAPSHOT_CONFLICT, ignore_duplicates=True).execute()
        )
    except Exception:
        logger.exception("Max Pain snapshot history write failed")
        return 0
    # return=representation reports the rows actually inserted, so a deduped retry is not
    # logged as if it had written anything.
    inserted = getattr(response, "data", None)
    return len(inserted) if isinstance(inserted, list) else len(rows)


def stamp_attempt_trade_id(attempts: list[dict[str, Any]], ticker: str, trade_id: Any) -> None:
    """Attach the executed ledger trade to this tick's snapshot row."""
    for attempt in attempts:
        if (
            attempt.get("ticker") == ticker.upper().strip()
            and attempt.get("outcome") in ("entered", "holding_exit")
            and attempt.get("trade_id") is None
        ):
            if trade_id:
                attempt["trade_id"] = str(trade_id)
            elif attempt.get("outcome") == "entered":
                attempt["outcome"] = "entry_failed"
                attempt["skip_reason"] = "execute_trade returned no trade id"
            return


def mark_unallocated_entries(attempts: list[dict[str, Any]], planned_tickers: set[str]) -> None:
    """A Jev-qualified candidate the planner did not allocate is not an entry."""
    for attempt in attempts:
        if attempt.get("outcome") == "entered" and attempt.get("ticker") not in planned_tickers:
            attempt["outcome"] = "skip_no_order"
            attempt["skip_reason"] = "qualified but the planner allocated no order (slot, cash or size)"
