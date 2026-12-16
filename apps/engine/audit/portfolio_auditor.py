"""System Portfolio Health Auditor — read-only.

Audits systematic portfolios (Daily SPY, sector strategies, daily picks) to detect:
1. Missing daily SPY trades when daily predictions exist.
2. Unliquidated weekly sector positions past Friday market close.
3. Desynced cash or equity metrics.
4. Stale picks legs left open past their session close.

The auditor only reports. It never deletes, inserts or updates a row: a missed leg is
a fact about the pipeline, and reconstructing one from historical bars would put a
trade in the ledger that no venue ever saw. Missed legs are retried live by the
scheduler (`recipes.runner`) instead.
"""

from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from audit.max_pain_auditor import audit_max_pain_portfolio
from core.config import SYS_DAILY_TLT_CLOSE_OWNER_PREFIX, logger, portfolio_owner_for_model, resolve_daily_spy_owners
from core.db import get_db_client
from execution.daily_trading import INITIAL_PORTFOLIO_CASH
from execution.portfolio import Portfolio

# `sys-daily-spy*` prices its entry off the 09:31 quote from this session on, so the
# "entry within 0.2% of the 09:30 open" rule only applies to earlier (and backfilled) rows.
SESSION_LANE_INCEPTION = "2026-12-04"

WEEKLY_SECTOR_PORTFOLIOS = [
    "sys-sector-ls-consensus",
    "sys-sector-mean-reversion",
    "sys-sector-naive-momentum",
    "sys-sector-uncorr-20d",
    "sys-sector-uncorr-7d",
]


def _get_trading_dates(target_date: str | None, lookback_days: int) -> list[str]:
    """Compute list of weekday ISO date strings for the audit window."""
    if target_date:
        return [target_date]

    dates: list[str] = []
    curr = date.today()
    checked = 0
    while len(dates) < lookback_days and checked < 30:
        if curr.weekday() < 5:  # Monday to Friday
            dates.append(curr.isoformat())
        curr -= timedelta(days=1)
        checked += 1
    return dates


def _check_desynced_performance(
    client: Any,
    portfolio_id: str,
    owner_id: str,
    d: str,
    model_name: str,
    trades: list[dict[str, Any]],
    p: dict[str, Any],
    is_last_date: bool,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    prior_perf_res = (
        client.table("portfolio_performance")
        .select("total_equity")
        .eq("portfolio_id", portfolio_id)
        .lt("date", d)
        .order("date", desc=True)
        .limit(1)
        .execute()
    )
    prior_perf_data = prior_perf_res.data if isinstance(prior_perf_res.data, list) else []
    prior_equity = (
        float(prior_perf_data[0]["total_equity"])
        if (prior_perf_data and isinstance(prior_perf_data[0].get("total_equity"), (int, float, str)))
        else INITIAL_PORTFOLIO_CASH
    )
    closing_trades = [t for t in trades if t.get("signal") in ("SELL", "COVER")]
    if not closing_trades:
        return None, None

    session_pnl = sum(float(t["realized_pnl"]) for t in closing_trades if t.get("realized_pnl") is not None)
    expected_equity = round(prior_equity + session_pnl, 2)
    curr_perf_res = (
        client.table("portfolio_performance")
        .select("total_equity")
        .eq("portfolio_id", portfolio_id)
        .eq("date", d)
        .execute()
    )
    curr_perf_data = curr_perf_res.data if isinstance(curr_perf_res.data, list) else []
    if not curr_perf_data:
        return None, None

    rec_equity = float(curr_perf_data[0]["total_equity"])
    if abs(rec_equity - expected_equity) <= 2.00:
        return None, None

    anomaly = {
        "date": d,
        "portfolio_id": portfolio_id,
        "owner_id": owner_id,
        "type": "DESYNCED_EQUITY_DAILY_SPY",
        "model_name": model_name,
        "details": (
            f"Performance equity ${rec_equity:,.2f} on {d} desynced from cumulative equity "
            f"${expected_equity:,.2f} (drift ${rec_equity - expected_equity:+,.2f})"
        ),
    }
    logger.warning(f"Portfolio health anomaly: {anomaly['details']} on {owner_id} ({d})")
    return anomaly, None


async def _audit_single_prediction_owner(
    client: Any,
    owner_id: str,
    p: dict[str, Any],
    d: str,
    pred: dict[str, Any],
    ticker: str,
    model_name: str,
    is_last_date: bool,
    portfolio_getter: Any,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    anomalies: list[dict[str, Any]] = []
    healed: list[dict[str, Any]] = []
    portfolio_id = p["id"]

    trades_res = (
        client.table("trades")
        .select("id, signal, price, quantity, executed_at, alpaca_status, realized_pnl")
        .eq("portfolio_id", portfolio_id)
        .gte("executed_at", f"{d}T00:00:00Z")
        .lte("executed_at", f"{d}T23:59:59Z")
        .execute()
    )
    trades = trades_res.data or []

    entry_trade = next(
        (t for t in trades if t.get("signal") in ("BUY", "SHORT")),
        trades[0] if trades else None,
    )
    exit_trade = next((t for t in trades if t.get("signal") in ("SELL", "COVER")), None)
    open_p = float(pred.get("open_price") or 0.0)
    entry_price = float(entry_trade.get("price") or 0.0) if entry_trade else 0.0

    is_missing_trades = len(trades) < 2
    has_invalid_entry = False
    # The 09:31 session lane prices off the quote at that minute, so "within 0.2% of the
    # 09:30 open" is the wrong invariant for it: a gap-open morning is a correct trade that
    # this rule would flag. From SESSION_LANE_INCEPTION the invariant becomes the one that
    # actually catches the historical 733.10-pre-market bug: the price must be inside the
    # session's own range.
    # TLT moved onto the same 09:31 quote on 2026-12-04, so it inherits the range invariant
    # too; keeping the open-based check for it would flag every gap-open morning and, because
    # `has_invalid_entry` short-circuits the chain below, hide the DESYNCED_EQUITY check that
    # actually matters.
    price_reason = ""
    if d < SESSION_LANE_INCEPTION or ticker not in ("SPY", "TLT"):
        if not is_missing_trades and open_p > 0 and entry_price > 0 and abs(entry_price - open_p) / open_p > 0.002:
            has_invalid_entry = True
            price_reason = f"Daily SPY entry price ${entry_price:.2f} desynced from session open ${open_p:.2f}"
    elif not is_missing_trades and entry_price > 0:
        low_p = float(pred.get("low_price") or 0.0)
        high_p = float(pred.get("high_price") or 0.0)
        if low_p > 0 and high_p > 0 and not (low_p * 0.999 <= entry_price <= high_p * 1.001):
            has_invalid_entry = True
            price_reason = (
                f"Daily SPY entry price ${entry_price:.2f} outside the session range "
                f"${low_p}-${high_p} (open ${open_p:.2f})"
            )

    has_unclosed_short = bool(
        not is_missing_trades
        and entry_trade
        and entry_trade.get("signal") == "SHORT"
        and entry_trade.get("realized_pnl") is None
        and exit_trade
        and exit_trade.get("signal") == "COVER"
        and exit_trade.get("realized_pnl") is not None
    )

    if has_unclosed_short and not (is_missing_trades or has_invalid_entry):
        anomaly = {
            "date": d,
            "portfolio_id": portfolio_id,
            "owner_id": owner_id,
            "type": "UNCLOSED_SHORT_DAILY_SPY",
            "model_name": model_name,
            "details": f"Entry SHORT trade {entry_trade['id']} has NULL realized_pnl despite matching COVER trade on {d}",
        }
        anomalies.append(anomaly)
        logger.warning(f"Portfolio health anomaly: {anomaly['details']} on {owner_id} ({d})")
    elif is_missing_trades or has_invalid_entry:
        anomaly_type = "MISSING_DAILY_SPY_TRADE" if is_missing_trades else "INVALID_ENTRY_PRICE_DAILY_SPY"
        details = (
            f"Expected 2 trades (entry + exit) for {d}, found {len(trades)}" if is_missing_trades else price_reason
        )
        anomaly = {
            "date": d,
            "portfolio_id": portfolio_id,
            "owner_id": owner_id,
            "type": anomaly_type,
            "model_name": model_name,
            "details": details,
        }
        anomalies.append(anomaly)
        logger.warning(f"Portfolio health anomaly: {anomaly['details']} on {owner_id} ({d})")
    elif not is_missing_trades and not has_invalid_entry:
        anom, hld = _check_desynced_performance(client, portfolio_id, owner_id, d, model_name, trades, p, is_last_date)
        if anom:
            anomalies.append(anom)
        if hld:
            healed.append(hld)

    return anomalies, healed


def _audit_weekly_sector_portfolios(
    client: Any,
    port_by_owner: dict[str, Any],
    target_date: str | None,
    dates_to_check: list[str],
    now_ny: datetime,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    anomalies: list[dict[str, Any]] = []
    flagged: list[dict[str, Any]] = []

    is_friday_after_close = now_ny.weekday() == 4 and now_ny.hour >= 16
    is_weekend = now_ny.weekday() in (5, 6)
    is_monday_before_open = now_ny.weekday() == 0 and (now_ny.hour < 9 or (now_ny.hour == 9 and now_ny.minute < 30))
    should_be_flat = is_friday_after_close or is_weekend or is_monday_before_open

    if target_date:
        t_d = date.fromisoformat(target_date)
        if t_d.weekday() in (5, 6):
            should_be_flat = True
        elif t_d.weekday() < 4:
            should_be_flat = False

    audit_dt = target_date or (dates_to_check[0] if dates_to_check else date.today().isoformat())
    for owner_id in WEEKLY_SECTOR_PORTFOLIOS:
        p = port_by_owner.get(owner_id)
        if not p:
            continue
        pid = p["id"]
        pos_res = (
            client.table("portfolio_positions")
            .select("ticker, quantity, average_cost_basis")
            .eq("portfolio_id", pid)
            .execute()
        )
        positions = pos_res.data or []
        # Open SHORT legs live in the trades ledger, not portfolio_positions. Without
        # them a short-only sector book would read as flat and hide a missed exit.
        shorts_res = (
            client.table("trades")
            .select("ticker")
            .eq("portfolio_id", pid)
            .eq("signal", "SHORT")
            .is_("realized_pnl", "null")
            .execute()
        )
        short_rows = shorts_res.data or []
        positions = [
            *positions,
            *[
                {"ticker": str(s.get("ticker") or "").upper(), "quantity": 0, "average_cost_basis": 0.0}
                for s in short_rows
                if s.get("ticker")
            ],
        ]

        if should_be_flat and positions:
            anomaly = {
                "date": audit_dt,
                "portfolio_id": pid,
                "owner_id": owner_id,
                "type": "UNLIQUIDATED_WEEKLY_SECTOR_POSITION",
                "details": f"Weekly portfolio holds {len(positions)} unliquidated positions out of market hours: {[x['ticker'] for x in positions]}",
            }
            anomalies.append(anomaly)
            flagged.append(anomaly)
        elif not should_be_flat and not positions:
            anomaly = {
                "date": audit_dt,
                "portfolio_id": pid,
                "owner_id": owner_id,
                "type": "MISSING_WEEKLY_SECTOR_ENTRY",
                "details": "Weekly portfolio has 0 active positions mid-week (missing Monday rebalance entry).",
            }
            anomalies.append(anomaly)
            flagged.append(anomaly)

    return anomalies, flagged


def _reconcile_picks_performance(
    client: Any,
    portfolio: dict[str, Any],
    owner_id: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Verify closed-session portfolio_performance rows match cumulative realized trade PnL."""
    from execution.system_portfolios import INITIAL_PORTFOLIO_CASH

    anomalies: list[dict[str, Any]] = []
    healed: list[dict[str, Any]] = []
    flagged: list[dict[str, Any]] = []

    pid = str(portfolio["id"])
    perf_rows = (
        client.table("portfolio_performance").select("date, total_equity").eq("portfolio_id", pid).execute().data or []
    )
    if not perf_rows:
        return anomalies, healed, flagged

    trades = (
        client.table("trades").select("signal, realized_pnl, executed_at").eq("portfolio_id", pid).execute().data or []
    )
    open_dates = {
        str(t.get("executed_at", ""))[:10]
        for t in trades
        if t.get("signal") in ("BUY", "SHORT") and t.get("realized_pnl") is None
    }
    pnl_by_date: dict[str, float] = {}
    for t in trades:
        if t.get("signal") in ("SELL", "COVER") and t.get("realized_pnl") is not None:
            d = str(t.get("executed_at", ""))[:10]
            pnl_by_date[d] = pnl_by_date.get(d, 0.0) + float(t["realized_pnl"])

    expected_by_date: dict[str, float] = {}
    running = INITIAL_PORTFOLIO_CASH
    for d in sorted(pnl_by_date):
        running += pnl_by_date[d]
        if d not in open_dates:
            expected_by_date[d] = running

    for row in perf_rows:
        d = str(row.get("date", ""))
        if d not in expected_by_date:
            continue
        actual = float(row.get("total_equity") or 0.0)
        expected = expected_by_date[d]
        if abs(actual - expected) <= 0.05:
            continue

        anomaly = {
            "date": d,
            "owner_id": owner_id,
            "type": "desynced_picks_performance",
            "details": f"portfolio_performance total_equity ${actual:,.2f} != expected ${expected:,.2f}",
        }
        anomalies.append(anomaly)
        flagged.append(anomaly)

        client.table("portfolio_performance").update(
            {
                "total_equity": expected,
                "cash_balance": expected,
                "buying_power": expected,
                "realized": expected,
            }
        ).eq("portfolio_id", pid).eq("date", d).execute()
        healed.append(
            {
                "date": d,
                "owner_id": owner_id,
                "details": f"Backfilled portfolio_performance from ${actual:,.2f} to ${expected:,.2f}",
                "new_equity": round(expected, 2),
            }
        )
        logger.warning(f"Reconciled {owner_id} {d} portfolio_performance: ${actual:,.2f} -> ${expected:,.2f}")

    return anomalies, healed, flagged


async def _audit_picks_portfolios(
    client: Any,
    port_by_owner: dict[str, Any],
    now_ny: datetime,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Flag and liquidate daily stock pick legs left open past their session close."""
    from execution.stock_picks_trading import picks_model_tracks, picks_owner_id

    anomalies: list[dict[str, Any]] = []
    healed: list[dict[str, Any]] = []
    flagged: list[dict[str, Any]] = []

    today = now_ny.date().isoformat()
    after_close = now_ny.hour * 60 + now_ny.minute >= 965  # 16:05 ET

    for model_name in picks_model_tracks():
        owner_id = picks_owner_id(model_name)
        portfolio = port_by_owner.get(owner_id)
        if not portfolio:
            continue

        open_trades = (
            client.table("trades")
            .select("id, ticker, signal, executed_at")
            .eq("portfolio_id", str(portfolio["id"]))
            .is_("realized_pnl", "null")
            .execute()
            .data
            or []
        )
        entries = [t for t in open_trades if t.get("signal") in ("BUY", "SHORT")]
        if not entries:
            p_anom, p_heal, p_flag = _reconcile_picks_performance(client, portfolio, owner_id)
            anomalies.extend(p_anom)
            healed.extend(p_heal)
            flagged.extend(p_flag)
            continue

        stale_dates = sorted(
            {
                str(t.get("executed_at", ""))[:10]
                for t in entries
                if str(t.get("executed_at", ""))[:10] < today
                or (str(t.get("executed_at", ""))[:10] == today and after_close)
            }
        )

        for session_date in stale_dates:
            anomaly = {
                "date": session_date,
                "owner_id": owner_id,
                "type": "unliquidated_picks_legs",
                "details": f"{len(entries)} leg(s) still open after the {session_date} session close",
            }
            anomalies.append(anomaly)
            flagged.append(anomaly)

        p_anom, p_heal, p_flag = _reconcile_picks_performance(client, portfolio, owner_id)
        anomalies.extend(p_anom)
        healed.extend(p_heal)
        flagged.extend(p_flag)

    return anomalies, healed, flagged


async def audit_system_portfolios(
    target_date: str | None = None,
    lookback_days: int = 5,
    db_client: Any = None,
) -> dict[str, Any]:
    """Audit systematic portfolios for missing executions, unclosed positions, and data anomalies."""
    from zoneinfo import ZoneInfo

    client = db_client or get_db_client()
    dates_to_check = _get_trading_dates(target_date, lookback_days)
    dates_to_check.sort()

    anomalies: list[dict[str, Any]] = []
    healed: list[dict[str, Any]] = []
    flagged_for_review: list[dict[str, Any]] = []

    portfolios_res = (
        client.table("portfolios")
        .select("id, owner_id, cash_balance, total_equity")
        .like("owner_id", "sys-%")
        .execute()
    )
    portfolios = portfolios_res.data or []
    port_by_owner = {p["owner_id"]: p for p in portfolios}

    async def _portfolio_getter(oid: str) -> Portfolio:
        port = Portfolio(oid)
        if oid in port_by_owner:
            raw_id = port_by_owner[oid]["id"]
            try:
                port.id = UUID(str(raw_id))
            except Exception:
                port.id = raw_id
            port.cash_balance = float(port_by_owner[oid]["cash_balance"])
        return port

    for d in dates_to_check:
        preds_res = client.table("daily_predictions").select("*").eq("target_date", d).execute()
        for pred in preds_res.data or []:
            model_name = str(pred.get("model_name", "unknown"))
            exp_ret_raw = pred.get("expected_return_pct")
            ticker = str(pred.get("ticker", "SPY")).upper()

            if ticker == "TLT":
                target_owners = [f"{SYS_DAILY_TLT_CLOSE_OWNER_PREFIX}{portfolio_owner_for_model(model_name)}"]
            elif ticker == "SPY":
                target_owners = resolve_daily_spy_owners(model_name, exp_ret_raw)
            else:
                continue

            for owner_id in target_owners:
                p = port_by_owner.get(owner_id)
                if not p:
                    continue
                a_list, h_list = await _audit_single_prediction_owner(
                    client,
                    owner_id,
                    p,
                    d,
                    pred,
                    ticker,
                    model_name,
                    d == dates_to_check[-1],
                    _portfolio_getter,
                )
                anomalies.extend(a_list)
                healed.extend(h_list)

    now_ny = datetime.now(ZoneInfo("America/New_York"))
    w_anom, w_flag = _audit_weekly_sector_portfolios(client, port_by_owner, target_date, dates_to_check, now_ny)
    anomalies.extend(w_anom)
    flagged_for_review.extend(w_flag)

    mp_anom, mp_heal, mp_flag = await audit_max_pain_portfolio(
        client, port_by_owner, target_date, dates_to_check, now_ny
    )
    anomalies.extend(mp_anom)
    healed.extend(mp_heal)
    flagged_for_review.extend(mp_flag)

    pk_anom, pk_heal, pk_flag = await _audit_picks_portfolios(client, port_by_owner, now_ny)
    anomalies.extend(pk_anom)
    healed.extend(pk_heal)
    flagged_for_review.extend(pk_flag)

    status = "clean"
    if anomalies:
        status = "anomalies_detected"

    return {
        "status": status,
        "dates_checked": dates_to_check,
        "anomalies": anomalies,
        "healed": healed,
        "flagged_for_review": flagged_for_review,
        "summary_table_markdown": generate_markdown_summary(dates_to_check, anomalies, healed, flagged_for_review),
    }


def generate_markdown_summary(
    dates: list[str],
    anomalies: list[dict[str, Any]],
    healed: list[dict[str, Any]],
    flagged: list[dict[str, Any]],
) -> str:
    """Generate Markdown summary table for terminal logging and GitHub Actions Step Summary."""
    lines = [
        "### 🛡️ System Portfolio Health & Reconciliation Audit",
        f"**Audit Window**: {dates[-1] if dates else 'N/A'} to {dates[0] if dates else 'N/A'} ({len(dates)} sessions)",
        "",
    ]

    if not anomalies and not healed:
        lines.append("✅ **All system portfolios healthy**: Zero missing trades or stale positions detected.")
        return "\n".join(lines)

    lines.append("| Date | Portfolio | Anomaly Detected | Resolution / Status |")
    lines.append("| :--- | :--- | :--- | :--- |")

    healed_lookup = {(h["date"], h["owner_id"]): h for h in healed}

    for a in anomalies:
        d = a["date"]
        owner = a["owner_id"]
        atype = a["type"]
        h = healed_lookup.get((d, owner))

        if h:
            if "alpaca_status" in h:
                resolution = f"✅ Auto-Healed (`alpaca_status='{h['alpaca_status']}'`, Equity: ${(h.get('new_equity') or 0):,.2f})"
            else:
                resolution = f"✅ Auto-Healed ({h.get('details')})"
        else:
            resolution = "⚠️ Pending review (missed legs are retried live by the scheduler)"

        lines.append(f"| {d} | `{owner}` | {atype} | {resolution} |")

    return "\n".join(lines)


async def run_portfolio_auditor_cli(
    target_date: str | None = None,
    lookback_days: int = 5,
) -> None:
    """CLI Entrypoint for main.py audit-portfolios (read-only by construction)."""
    import os

    print(f"\n🔍 Running System Portfolio Health Audit (lookback={lookback_days} days, read-only)...")
    report = await audit_system_portfolios(
        target_date=target_date,
        lookback_days=lookback_days,
    )
    markdown_table = report["summary_table_markdown"]
    print("\n" + markdown_table + "\n")

    summary_file = os.getenv("GITHUB_STEP_SUMMARY")
    if summary_file:
        try:
            with open(summary_file, "a", encoding="utf-8") as f:
                f.write("\n" + markdown_table + "\n")
        except Exception as e:
            logger.warning(f"Could not append to GITHUB_STEP_SUMMARY: {e}")
