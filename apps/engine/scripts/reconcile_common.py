"""Shared strict parsing, receipt headers, and independent ledger accounting helpers."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

_MIN_TRADE_NOTIONAL = 10.0


def safe_float(val: Any) -> float | None:
    """Parse a finite float, returning None for booleans, None, strings, NaN, or Inf."""
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError, OverflowError):
        return None
    return num if math.isfinite(num) else None


def safe_int(val: Any) -> int | None:
    """Parse an exact integer, rejecting booleans, fractional floats, and non-finite values."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val
    num = safe_float(val)
    return int(num) if num is not None and num.is_integer() else None


def date_window(labels: list[str]) -> str:
    """Format start..end window label from ordered timestamp strings."""
    cleaned = [str(x).strip() for x in labels if str(x).strip()]
    return "NA" if not cleaned else (cleaned[0] if len(cleaned) == 1 else f"{cleaned[0]} .. {cleaned[-1]}")


def base_receipt(
    source: str, oracle: str, labels: list[str], n: int, slip_bps: float | None, basis: str, hold: str
) -> dict[str, Any]:
    """Build standard labeled audit header shared by all reconciliation reports."""
    return {
        "dataset_source": source,
        "oracle_engine": oracle,
        "date_window": date_window(labels),
        "sample_size": n,
        "slippage_bps": slip_bps,
        "return_basis": basis,
        "hold_handling": hold,
    }


def bps_diff(actual: float, expected: float, base: float) -> float | None:
    """Compute finite absolute basis-point difference relative to ``base``, or None on overflow."""
    denom = abs(base) if abs(base) > 1e-9 else 1.0
    val = (abs(actual - expected) / denom) * 10000.0
    return round(val, 4) if math.isfinite(val) else None


def valid_slippage_bps(raw: Any) -> float | None:
    """Validate finite slippage in [0, 10000) basis points."""
    bps = safe_float(raw)
    return bps if bps is not None and 0.0 <= bps < 10000.0 else None


def _normalize_prices(raw: Any) -> dict[str, float]:
    if not isinstance(raw, dict):
        return {}
    return {str(k).upper().strip(): px for k, v in raw.items() if (px := safe_float(v)) is not None and px > 0.0}


@dataclass
class OracleBook:
    """Independent Long/Short ledger replay state."""

    cash: float
    slip: float
    max_open: int
    pct_per_trade: float
    positions: dict[str, dict[str, float]] = field(default_factory=dict)
    last_prices: dict[str, float] = field(default_factory=dict)
    closed_trades: int = 0
    overflowed: bool = False

    def close(self, ticker: str, exit_px: float) -> None:
        pos = self.positions.pop(ticker)
        shares = pos["shares"]
        delta = -(abs(shares) * exit_px * (1.0 + self.slip)) if shares < 0 else shares * exit_px * (1.0 - self.slip)
        if not math.isfinite(delta) or not math.isfinite(self.cash + delta):
            self.overflowed = True
            return
        self.cash += delta
        self.closed_trades += 1

    def open_pos(self, ticker: str, entry_px: float, *, is_short: bool, pre_equity: float) -> None:
        if self.overflowed or ticker in self.positions or len(self.positions) >= self.max_open:
            return
        alloc_cap = pre_equity * (self.pct_per_trade / 100.0)
        alloc = round(alloc_cap if is_short else min(self.cash, alloc_cap), 4)
        fill_px = entry_px * (1.0 - self.slip if is_short else 1.0 + self.slip)
        if not (math.isfinite(alloc) and math.isfinite(fill_px) and fill_px > 0.0):
            self.overflowed = True
            return
        ratio = alloc // fill_px
        if not math.isfinite(ratio):
            self.overflowed = True
            return
        shares = int(ratio) if alloc >= _MIN_TRADE_NOTIONAL else 0
        if shares < 1:
            return
        notional = round(shares * fill_px, 4)
        if not math.isfinite(notional):
            self.overflowed = True
            return
        self.positions[ticker] = {"shares": float(-shares if is_short else shares), "last_px": entry_px}
        self.cash += notional if is_short else -notional

    def equity(self) -> float:
        return self.cash + sum(p["shares"] * p["last_px"] for p in self.positions.values())


def _partition_signals(signals: list[Any], held: set[str]) -> tuple[list[str], list[str], list[str]]:
    exits, shorts, buys = [], [], []
    for sig in signals:
        if not isinstance(sig, dict):
            continue
        action, ticker = str(sig.get("action", "")).upper().strip(), str(sig.get("ticker", "")).upper().strip()
        if not ticker:
            continue
        if action in {"EXIT", "COVER", "SELL"} and ticker in held:
            exits.append(ticker)
        elif action in {"SELL", "SHORT"}:
            shorts.append(ticker)
        elif action == "BUY":
            buys.append(ticker)
    return exits, shorts, buys


def step_book(book: OracleBook, step: dict[str, Any], *, liquidate_now: bool) -> float | None:
    """Advance ``OracleBook`` through one slot and return finite rounded MTM equity."""
    prices = _normalize_prices(step.get("slot_prices"))
    book.last_prices.update(prices)
    for tkr, pos in book.positions.items():
        if tkr in prices:
            pos["last_px"] = prices[tkr]
    pre_equity = book.equity()

    raw_signals = step.get("signals")
    exits, shorts, buys = _partition_signals(
        list(raw_signals) if isinstance(raw_signals, list) else [], set(book.positions)
    )
    for tkr in exits:
        if tkr in book.positions and tkr in prices:
            book.close(tkr, prices[tkr])
    for is_short, tickers in ((True, shorts), (False, buys)):
        for tkr in tickers:
            if tkr in prices:
                book.open_pos(tkr, prices[tkr], is_short=is_short, pre_equity=pre_equity)
    if liquidate_now and book.positions:
        for tkr in list(book.positions):
            book.close(tkr, prices.get(tkr, book.last_prices.get(tkr, book.positions[tkr]["last_px"])))
    eq = book.equity()
    return None if (book.overflowed or not math.isfinite(eq)) else round(eq, 4)


def recompute_trade_pnl_net(trade: Any, slip: float) -> tuple[float, float] | None:
    """Validate one closed trade's action/shares sign and PnL within 2dp display tolerance."""
    if not isinstance(trade, dict):
        return None
    shares, entry_px, exit_px, recorded = (
        safe_float(trade.get("shares")),
        safe_float(trade.get("entry_price")),
        safe_float(trade.get("exit_price")),
        safe_float(trade.get("pnl_net")),
    )
    action = str(trade.get("action") or "").upper().strip()
    if (
        shares is None
        or entry_px is None
        or exit_px is None
        or recorded is None
        or shares == 0.0
        or entry_px <= 0.0
        or exit_px <= 0.0
    ):
        return None
    if action in {"BUY", "LONG"} and shares > 0:
        expected = (shares * exit_px * (1.0 - slip)) - (shares * entry_px * (1.0 + slip))
    elif action in {"COVER", "SHORT", "SELL"} and shares < 0:
        qty = abs(shares)
        expected = (qty * entry_px * (1.0 - slip)) - (qty * exit_px * (1.0 + slip))
    else:
        return None
    if not math.isfinite(expected):
        return None
    excess = abs(recorded - expected) - (0.0101 * abs(shares) + 0.01)
    if not math.isfinite(excess):
        return None
    return recorded, excess


def summarize_open_positions(positions: list[Any], slip: float) -> tuple[float, float, bool]:
    """Validate open positions (non-zero shares, valid cost_basis) and return (cash_delta, mtm, bad)."""
    cash_delta, mtm, bad = 0.0, 0.0, False
    for pos in positions:
        if not isinstance(pos, dict) or (shares := safe_float(pos.get("shares"))) is None or shares == 0.0:
            return 0.0, 0.0, True
        entry_px = safe_float(pos.get("entry_price"))
        mark_px = safe_float(pos.get("current_price")) if pos.get("current_price") is not None else entry_px
        cost_basis = safe_float(pos.get("cost_basis"))
        if entry_px is None or mark_px is None or entry_px <= 0.0 or mark_px <= 0.0 or cost_basis is None:
            return 0.0, 0.0, True
        expected_cb = abs(shares) * entry_px * ((1.0 - slip) if shares < 0 else (1.0 + slip))
        if not math.isfinite(expected_cb):
            return 0.0, 0.0, True
        if abs(cost_basis - expected_cb) > (0.0002 * abs(shares) + 0.01):
            bad = True
        cash_delta += cost_basis if shares < 0 else -cost_basis
        mtm += -(abs(shares) * mark_px) if shares < 0 else (shares * mark_px)
    return cash_delta, mtm, bad


def audit_ledger_state(
    *,
    trades: list[Any],
    positions: list[Any],
    recorded_cash: float,
    recorded_equity: float | None,
    starting_capital: float,
    slip_bps: float,
) -> dict[str, Any]:
    """Verify per-trade PnL, per-position cost_basis, cash conservation, and equity consistency."""
    if starting_capital < 1e-6:
        return {
            "recorded_pnl": 0.0,
            "engine_return_pct": None,
            "oracle_return_pct": None,
            "final_equity_drift_bps": None,
            "rounding_slack_bps": 0.0,
            "max_trade_pnl_excess_drift": 0.0,
            "ledger_ok": False,
        }
    slip = slip_bps / 10000.0
    checks = [recompute_trade_pnl_net(t, slip) for t in trades]
    bad_trade = any(chk is None or chk[1] > 0.0 for chk in checks)
    recorded_pnl = sum(chk[0] for chk in checks if chk is not None)
    max_excess = max((chk[1] for chk in checks if chk is not None), default=0.0)
    open_cash_delta, open_mtm, bad_pos = summarize_open_positions(positions, slip)
    actual_equity = recorded_equity if recorded_equity is not None else (recorded_cash + open_mtm)
    expected_cash = starting_capital + recorded_pnl + open_cash_delta
    oracle_equity = expected_cash + open_mtm
    drifts = [
        bps_diff(actual_equity, oracle_equity, starting_capital),
        bps_diff(recorded_cash, expected_cash, starting_capital),
        bps_diff(actual_equity, recorded_cash + open_mtm, starting_capital),
    ]
    eng_ret = safe_float(((actual_equity - starting_capital) / starting_capital) * 100.0)
    orc_ret = safe_float(((oracle_equity - starting_capital) / starting_capital) * 100.0)
    slack_bps = safe_float((0.0101 * len(trades) / starting_capital) * 10000.0)
    excess_val = safe_float(max(0.0, max_excess))
    if (
        any(d is None for d in drifts)
        or eng_ret is None
        or orc_ret is None
        or slack_bps is None
        or excess_val is None
        or not math.isfinite(recorded_pnl)
    ):
        return {
            "recorded_pnl": 0.0,
            "engine_return_pct": None,
            "oracle_return_pct": None,
            "final_equity_drift_bps": None,
            "rounding_slack_bps": 0.0,
            "max_trade_pnl_excess_drift": 0.0,
            "ledger_ok": False,
        }
    return {
        "recorded_pnl": recorded_pnl,
        "engine_return_pct": round(eng_ret, 4),
        "oracle_return_pct": round(orc_ret, 4),
        "final_equity_drift_bps": max(d for d in drifts if d is not None),
        "rounding_slack_bps": round(slack_bps, 4),
        "max_trade_pnl_excess_drift": round(excess_val, 4),
        "ledger_ok": (not bad_trade) and (not bad_pos),
    }


def _fmt_val(val: Any, suffix: str = "") -> str:
    return "NA" if val is None else f"{val:.4f}{suffix}" if isinstance(val, float) else f"{val}{suffix}"


def format_receipt_markdown(reports: list[dict[str, Any]]) -> str:
    """Format reconciliation and IC audit reports as a clearly labeled Markdown receipt."""
    lines = ["# Offline Ledger Reconciliation & IC Receipt", ""]
    for rep in reports:
        src = rep.get("dataset_source", "unknown")
        lines.extend(
            [
                f"## Dataset: `{src}`",
                f"- **Oracle Engine**: `{rep.get('oracle_engine', 'unknown')}`",
                f"- **Date Window**: `{rep.get('date_window', 'NA')}` (`N={rep.get('sample_size', 0)}`)",
                f"- **Slippage**: `{_fmt_val(rep.get('slippage_bps'), ' bps')}` | **Return Basis**: `{rep.get('return_basis', 'NA')}`",
                f"- **Hold Handling**: `{rep.get('hold_handling', 'NA')}`",
            ]
        )
        if rep.get("passed") is False and src not in {"recipe_backtest", "live_recipe_paper"}:
            lines.append("- **Status**: `FAILED (invalid input)`")
        elif src in {"recipe_backtest", "live_recipe_paper"}:
            if src == "live_recipe_paper":
                lines.append(
                    f"- **Recipe**: `{rep.get('recipe_name', 'unknown')}` (`{rep.get('recipe_id', 'unknown')}`)"
                )
            lines.append(
                f"- **Returns**: engine `{_fmt_val(rep.get('engine_return_pct'), '%')}` vs oracle `{_fmt_val(rep.get('oracle_return_pct'), '%')}` (final drift: `{_fmt_val(rep.get('final_equity_drift_bps'), ' bps')}`, passed: `{rep.get('passed')}`)"
            )
        else:
            lines.append(
                f"- **Model / Ticker**: `{rep.get('model_name', 'ALL')}` / `{rep.get('ticker', 'ALL')}` (`active={rep.get('active_signal_count', 0)}`)"
            )
            lines.append(
                f"- **IC (Pearson)**: `{_fmt_val(rep.get('signal_ic_pearson'))}` | **Rank-IC (Spearman)**: `{_fmt_val(rep.get('signal_rank_ic_spearman'))}` | **Expected-Return Rank-IC**: `{_fmt_val(rep.get('expected_return_rank_ic_spearman'))}`"
            )
            lines.append(
                f"- **Sized Return**: `{_fmt_val(rep.get('sized_cumulative_return_pct'), '%')}` | **Annualized Sharpe**: `{_fmt_val(rep.get('sized_annualized_sharpe'))}`"
            )
        lines.append("")
    return "\n".join(lines)
