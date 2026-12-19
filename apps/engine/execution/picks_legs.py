"""Daily stock picks basket sizing, leg read/write, and portfolio status helpers."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, time
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from core.config import logger, model_for_portfolio, portfolio_owner_for_model

SYS_PICKS_OWNER_PREFIX = "sys-picks-"
# Version-free model families that run picks books; consensus is an RRF blend, not a
# model. Model ids are resolved from PORTFOLIO_MODELS at call time so a model bump
# needs no code edit here (daily_stock_* rows are keyed by the model version id).
PICKS_MODEL_SLOTS = ("deepseek-flash", "minimax-flash", "gpt-luna")


def picks_model_tracks() -> tuple[str, ...]:
    """Current model-id track list for the picks baskets, plus consensus."""
    return (*(model_for_portfolio(slot) for slot in PICKS_MODEL_SLOTS), "consensus")


PICKS_MODEL_TRACKS = picks_model_tracks()
SYS_PICKS_START_DATE = "2026-11-19"
SESSION_OPEN_ET = time(9, 30)
SESSION_CLOSE_ET = time(16, 0)
# The close runs from here to the bell so the 1-share venue receipt sweep can attest it.
PICKS_EXIT_ET = time(15, 57)
LONG_BUDGET_FRACTION = 0.5


def exit_stamp_time(now_et: datetime, session_date: str) -> time:
    """Return live ET time for same-day closes, or 16:00 ET for backdated runs."""
    if session_date[:10] == now_et.date().isoformat():
        return now_et.time().replace(microsecond=0)
    return SESSION_CLOSE_ET


def entry_stamp_time(now_et: datetime, session_date: str) -> time:
    """Return live ET time for same-day entries, or 09:30 ET for backdated runs.

    A live entry is stamped when it actually ran, the same rule the exit path
    follows: the trade-broadcast trigger only enqueues a row whose `executed_at`
    is under two minutes old, so a fixed 09:30 stamp silences any late entry.
    """
    if session_date[:10] == now_et.date().isoformat():
        return now_et.time().replace(microsecond=0)
    return SESSION_OPEN_ET


def picks_owner_id(model_name: str) -> str:
    """Owner id for a model track (version-free slot; consensus stays `sys-picks-consensus`)."""
    return f"{SYS_PICKS_OWNER_PREFIX}{portfolio_owner_for_model(model_name)}"


def trade_timestamp(session_date: str, at: time) -> str:
    """UTC timestamp for an ET session time, DST-correct."""
    local = datetime.combine(date.fromisoformat(session_date), at, tzinfo=ZoneInfo("America/New_York"))
    return local.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def within_entry_window(now_et: datetime) -> bool:
    """True inside 09:31-10:00 ET, the only window allowed to open a session's legs."""
    return 571 <= now_et.hour * 60 + now_et.minute <= 600


def _price(price_map: dict[str, float], ticker: str) -> float:
    raw = price_map.get(str(ticker).upper())
    try:
        value = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0
    return value if value > 0 else 0.0


def _prior_open_dates(client: Any, portfolio_id: str, session_date: str) -> list[str]:
    """Return sorted prior session dates that still have unclosed BUY/SHORT legs."""
    open_trades = (
        client.table("trades")
        .select("signal, executed_at")
        .eq("portfolio_id", portfolio_id)
        .is_("realized_pnl", "null")
        .execute()
        .data
        or []
    )
    return sorted(
        {
            str(t.get("executed_at", ""))[:10]
            for t in open_trades
            if t.get("signal") in ("BUY", "SHORT") and str(t.get("executed_at", ""))[:10] < session_date
        }
    )


def _split_legs(picks: list[dict[str, Any]]) -> tuple[list[dict], list[dict]]:
    longs = sorted(
        [p for p in picks if str(p.get("direction", "")).upper() == "UP"],
        key=lambda p: int(p.get("rank") or 0),
    )
    shorts = sorted(
        [p for p in picks if str(p.get("direction", "")).upper() == "DOWN"],
        key=lambda p: int(p.get("rank") or 0),
    )
    return longs, shorts


def _budgets(equity: float, longs: list[dict], shorts: list[dict]) -> tuple[float, float]:
    if longs and shorts:
        return equity * LONG_BUDGET_FRACTION, equity * (1.0 - LONG_BUDGET_FRACTION)
    if longs:
        return equity, 0.0
    return 0.0, equity


def _plan_basket_legs(
    longs: list[dict[str, Any]],
    shorts: list[dict[str, Any]],
    per_long: float,
    per_short: float,
    price_map: dict[str, float],
    slip: float,
    owner_id: str = "",
) -> list[dict[str, Any]]:
    """Price and size every leg before any write (no price / below one share is skipped)."""
    planned: list[dict[str, Any]] = []
    for side, picks, budget, factor in (
        ("LONG", longs, per_long, 1.0 + slip),
        ("SHORT", shorts, per_short, 1.0 - slip),
    ):
        for pick in picks:
            ticker = str(pick["ticker"]).upper()
            price = _price(price_map, ticker)
            if price <= 0:
                logger.warning(f"[{owner_id}] Skipping {side.lower()} {ticker}: no open price")
                continue
            entry_price = price * factor
            shares = int(budget // entry_price) if entry_price > 0 else 0
            if shares <= 0:
                logger.warning(f"[{owner_id}] Skipping {side.lower()} {ticker}: allocation below one share")
                continue
            planned.append(
                {
                    "ticker": ticker,
                    "side": side,
                    "signal": "BUY" if side == "LONG" else "SHORT",
                    "quantity": shares,
                    "entry_price": entry_price,
                    "reasoning": pick.get("reasoning"),
                }
            )
    return planned


def _open_basket_legs(
    client: Any,
    portfolio_id: str,
    basket_id: str,
    owner_id: str,
    longs: list[dict[str, Any]],
    shorts: list[dict[str, Any]],
    per_long: float,
    per_short: float,
    price_map: dict[str, float],
    slip: float,
    entry_ts: str,
    dry_run: bool,
    skip_keys: set[tuple[str, str]] | None = None,
) -> tuple[list[dict[str, Any]], float]:
    """Insert the entry trades (and long positions) for one basket.

    ``skip_keys`` holds the (ticker, signal) legs a previous, interrupted run
    already wrote; only the missing legs are opened and returned.
    """
    legs: list[dict[str, Any]] = []
    long_cost = 0.0
    skip = skip_keys or set()

    for planned in _plan_basket_legs(longs, shorts, per_long, per_short, price_map, slip, owner_id):
        if (planned["ticker"], planned["signal"]) in skip:
            continue
        shares = planned["quantity"]
        entry_price = planned["entry_price"]

        trade_id = None
        if not dry_run:
            if planned["side"] == "LONG":
                inserted = (
                    client.table("trades")
                    .insert(
                        {
                            "portfolio_id": portfolio_id,
                            "ticker": planned["ticker"],
                            "signal": "BUY",
                            "quantity": shares,
                            "price": entry_price,
                            "total_cost": shares * entry_price,
                            "executed_at": entry_ts,
                            "decision_id": basket_id,
                            "reasoning": planned.get("reasoning"),
                            "reasoning_source": "stock_pick",
                        }
                    )
                    .execute()
                    .data
                    or []
                )
                trade_id = inserted[0]["id"] if inserted else None
                client.table("portfolio_positions").upsert(
                    {
                        "portfolio_id": portfolio_id,
                        "ticker": planned["ticker"],
                        "quantity": shares,
                        "average_cost_basis": entry_price,
                        "last_updated_at": datetime.now(UTC).isoformat(),
                    },
                    on_conflict="portfolio_id,ticker",
                ).execute()
            else:
                trade_id = str(uuid4())
                client.table("trades").insert(
                    {
                        "id": trade_id,
                        "portfolio_id": portfolio_id,
                        "ticker": planned["ticker"],
                        "signal": "SHORT",
                        "quantity": shares,
                        "price": entry_price,
                        "total_cost": shares * entry_price,
                        "executed_at": entry_ts,
                        "decision_id": basket_id,
                        "reasoning": planned.get("reasoning"),
                        "reasoning_source": "stock_pick",
                    }
                ).execute()

        if planned["side"] == "LONG":
            long_cost += shares * entry_price
        legs.append(
            {
                "ticker": planned["ticker"],
                "side": planned["side"],
                "quantity": shares,
                "entry_price": entry_price,
                "trade_id": trade_id,
            }
        )

    return legs, long_cost


def _write_close_legs(
    client: Any,
    portfolio_id: str,
    entries: list[dict[str, Any]],
    price_map: dict[str, float],
    slip: float,
    exit_ts: str,
    dry_run: bool,
) -> tuple[list[dict[str, Any]], float, float, float]:
    """Write one session's close rows (and stamps) and return the cash components."""
    long_proceeds = 0.0
    short_pnl_total = 0.0
    realized_pnl_total = 0.0
    legs: list[dict[str, Any]] = []

    for entry in entries:
        price = _price(price_map, entry["ticker"])
        shares = int(entry["quantity"])
        entry_price = float(entry["price"])
        is_long = entry["signal"] == "BUY"
        exit_price = price * (1.0 - slip) if is_long else price * (1.0 + slip)
        pnl = (exit_price - entry_price) * shares if is_long else (entry_price - exit_price) * shares
        pnl_pct = (
            ((exit_price / entry_price) - 1.0) * 100.0
            if is_long
            else ((entry_price - exit_price) / entry_price) * 100.0
        )
        exit_signal = "SELL" if is_long else "COVER"

        if is_long:
            long_proceeds += shares * exit_price
        else:
            short_pnl_total += pnl
        realized_pnl_total += pnl

        exit_trade_id = str(uuid4()) if not dry_run else None
        if not dry_run:
            client.table("trades").insert(
                {
                    "id": exit_trade_id,
                    "portfolio_id": portfolio_id,
                    "ticker": entry["ticker"],
                    "signal": exit_signal,
                    "quantity": shares,
                    "price": exit_price,
                    "total_cost": shares * exit_price,
                    "realized_pnl": pnl,
                    "realized_pnl_pct": pnl_pct,
                    "executed_at": exit_ts,
                    "decision_id": entry.get("decision_id"),
                    "reasoning": entry.get("reasoning") or f"Close {exit_signal} for basket leg {entry['ticker']}",
                    "reasoning_source": "stock_pick",
                }
            ).execute()
            client.table("trades").update({"realized_pnl": pnl, "realized_pnl_pct": pnl_pct}).eq(
                "id", entry["id"]
            ).execute()
            if is_long:
                client.table("portfolio_positions").delete().match(
                    {"portfolio_id": portfolio_id, "ticker": entry["ticker"]}
                ).execute()

        legs.append(
            {
                "ticker": entry["ticker"],
                "side": exit_signal,
                "quantity": shares,
                "pnl": round(pnl, 4),
                "trade_id": exit_trade_id,
            }
        )

    return legs, long_proceeds, short_pnl_total, realized_pnl_total


async def _picks_entry_tickers(client: Any, session_date: str) -> list[str]:
    """Tickers in today's baskets that need an opening quote."""
    baskets = (
        client.table("daily_stock_baskets")
        .select("id")
        .eq("target_date", session_date)
        .in_("model_name", list(picks_model_tracks()))
        .execute()
        .data
        or []
    )
    if not baskets:
        return []
    picks = (
        client.table("daily_stock_picks").select("ticker").in_("basket_id", [b["id"] for b in baskets]).execute().data
        or []
    )
    return sorted({str(p["ticker"]).upper() for p in picks if p.get("ticker")})


async def _picks_open_leg_tickers(client: Any) -> list[str]:
    """Tickers with an open BUY/SHORT leg across the four picks portfolios."""
    tickers: set[str] = set()
    portfolios = (
        client.table("portfolios")
        .select("id")
        .in_("owner_id", [picks_owner_id(m) for m in picks_model_tracks()])
        .execute()
        .data
        or []
    )
    for portfolio in portfolios:
        open_trades = (
            client.table("trades")
            .select("ticker")
            .eq("portfolio_id", str(portfolio["id"]))
            .is_("realized_pnl", "null")
            .execute()
            .data
            or []
        )
        tickers.update(str(t.get("ticker", "")).upper() for t in open_trades if t.get("ticker"))
    return sorted(tickers)


async def get_picks_portfolios_status_impl(
    get_db_fn: Callable[[], Any],
    get_portfolio_fn: Callable[[str], Awaitable[Any]],
) -> dict[str, Any]:
    """Current legs, cash and equity for every sys-picks-* portfolio."""
    client = get_db_fn()
    summary: dict[str, Any] = {}

    for model_name in picks_model_tracks():
        owner_id = picks_owner_id(model_name)
        portfolio = await get_portfolio_fn(owner_id)
        if not portfolio.id:
            summary[owner_id] = {"portfolio_id": None, "positions": [], "open_trades": []}
            continue
        positions = (
            client.table("portfolio_positions")
            .select("ticker, quantity, average_cost_basis")
            .eq("portfolio_id", str(portfolio.id))
            .execute()
            .data
            or []
        )
        open_trades = (
            client.table("trades")
            .select("id, ticker, signal, quantity, price, executed_at")
            .eq("portfolio_id", str(portfolio.id))
            .is_("realized_pnl", "null")
            .execute()
            .data
            or []
        )
        summary[owner_id] = {
            "portfolio_id": str(portfolio.id),
            "cash_balance": portfolio.cash_balance,
            "total_equity": portfolio.total_equity,
            "positions": positions,
            "open_trades": open_trades,
        }
    return summary
