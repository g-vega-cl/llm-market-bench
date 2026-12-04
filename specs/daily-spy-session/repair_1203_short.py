"""One-off repair: settle the 2026-12-03 SHORT that the aborted close lane stranded.

Applied 2026-12-04 against portfolio c071b541-114e-4f2d-8313-2cfe2f413dbc (dry run, then
`--apply`). Kept in the repo as the record of a live write, not as a routine tool.

The 15:30 ingestion run on 2026-12-03 aborted with "Market is currently closed
(Time: 15:31 ET)" — the offline calendar marked Dec 3 as a 13:00 half day — so
`execute_daily_close_exits` never ran and the virtual SHORT (14 @ 733.53) is still
open with realized_pnl NULL.

Settlement basis is the engine's own RTH close for that session, 739.14, which is
what `fetch_regular_trading_hours_ohlc` returns and what `daily_predictions.close_price`
already records.

Usage:
    python3 .scratch/repair_1203_short.py            # dry run, prints the plan
    python3 .scratch/repair_1203_short.py --apply    # write
"""

import json
import sys
from pathlib import Path

import requests

ENGINE = Path(__file__).resolve().parents[1] / "apps" / "engine"

PORTFOLIO_ID = "c071b541-114e-4f2d-8313-2cfe2f413dbc"
SESSION = "2026-12-03"
CLOSE_PRICE = 739.14
COVER_STAMP = "2026-12-03T20:57:00Z"  # 15:57 ET under EST
APPLY = "--apply" in sys.argv


def load_env(path):
    env = {}
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env


env = load_env(ENGINE / ".env")
KEY = env["SUPABASE_SERVICE_ROLE_KEY"]
URL = env["SUPABASE_PROJECT_URL"].rstrip("/")
H = {"apikey": KEY, "Authorization": f"Bearer {KEY}", "Content-Type": "application/json", "Prefer": "return=representation"}


def get(table, **params):
    r = requests.get(f"{URL}/rest/v1/{table}", headers=H, params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def post(table, payload, on_conflict=None):
    headers = dict(H)
    params = {}
    if on_conflict:
        headers["Prefer"] = "resolution=merge-duplicates,return=representation"
        params["on_conflict"] = on_conflict
    r = requests.post(f"{URL}/rest/v1/{table}", headers=headers, params=params, data=json.dumps(payload), timeout=30)
    r.raise_for_status()
    return r.json()


def patch(table, params, payload):
    r = requests.patch(f"{URL}/rest/v1/{table}", headers=H, params=params, data=json.dumps(payload), timeout=30)
    r.raise_for_status()
    return r.json()


portfolio = get("portfolios", id=f"eq.{PORTFOLIO_ID}", select="*")[0]
trades = get(
    "trades",
    portfolio_id=f"eq.{PORTFOLIO_ID}",
    executed_at=f"gte.{SESSION}T00:00:00Z",
    select="id,signal,quantity,price,executed_at,realized_pnl",
)
day = [t for t in trades if str(t["executed_at"])[:10] == SESSION]
shorts = [t for t in day if t["signal"] == "SHORT" and t["realized_pnl"] is None]
covers = [t for t in day if t["signal"] == "COVER"]
print("portfolio cash/equity:", portfolio["cash_balance"], portfolio["total_equity"], "realized:", portfolio["realized"])
print("2026-12-03 trades:", json.dumps(day, indent=2, default=str))

if covers:
    print("ABORT: a COVER already exists for this session; nothing to do.")
    sys.exit(1)
if len(shorts) != 1:
    print(f"ABORT: expected exactly one open SHORT, found {len(shorts)}")
    sys.exit(1)

short = shorts[0]
qty = int(short["quantity"])
entry_price = float(short["price"])
realized = (entry_price - CLOSE_PRICE) * qty
pct = ((entry_price - CLOSE_PRICE) / entry_price) * 100.0
# Exact arithmetic: clamping at zero would silently swallow part of the loss.
# Cash goes slightly negative for a few hours until the 15:57 exit converts the lot.
cash_new = float(portfolio["cash_balance"]) + realized
equity_new = float(portfolio["total_equity"]) + realized
perf = get("portfolio_performance", portfolio_id=f"eq.{PORTFOLIO_ID}", date=f"eq.{SESSION}", select="*")
perf_new = (float(perf[0]["total_equity"]) + realized) if perf else equity_new

print(f"\nPLAN: COVER {qty} @ {CLOSE_PRICE} stamped {COVER_STAMP}")
print(f"  entry {entry_price} -> realized PnL {realized:.2f} ({pct:.4f}%)")
print(f"  cash {portfolio['cash_balance']:.2f} -> {cash_new:.2f}")
print(f"  total_equity {portfolio['total_equity']:.2f} -> {equity_new:.2f}")
print(f"  portfolio_performance {SESSION}: {perf[0]['total_equity'] if perf else 'missing'} -> {perf_new:.2f}")

if not APPLY:
    print("\nDry run. Re-run with --apply to write.")
    sys.exit(0)

post(
    "trades",
    {
        "portfolio_id": PORTFOLIO_ID,
        "ticker": "SPY",
        "signal": "COVER",
        "quantity": qty,
        "price": CLOSE_PRICE,
        "total_cost": qty * CLOSE_PRICE,
        "realized_pnl": realized,
        "realized_pnl_pct": pct,
        "alpaca_status": "NO_MIRROR",
        "executed_at": COVER_STAMP,
        "reasoning": "settled by repair: 2026-12-03 close lane aborted on a bogus 13:00 half day",
    },
)
patch("trades", {"id": f"eq.{short['id']}"}, {"realized_pnl": realized, "realized_pnl_pct": pct})
patch(
    "portfolios",
    {"id": f"eq.{PORTFOLIO_ID}"},
    {
        "cash_balance": cash_new,
        "total_equity": equity_new,
        "realized": equity_new,
        "buying_power": cash_new,
        "excess_liquidity": cash_new,
    },
)
post(
    "portfolio_performance",
    {
        "portfolio_id": PORTFOLIO_ID,
        "date": SESSION,
        "total_equity": perf_new,
        "cash_balance": perf_new,
        "buying_power": perf_new,
        "sma": 0.0,
        "realized": perf_new,
    },
    on_conflict="portfolio_id,date",
)

print("\nAPPLIED.")
check = get("trades", portfolio_id=f"eq.{PORTFOLIO_ID}", realized_pnl="is.null", select="id,signal,executed_at")
print("still-open legs:", json.dumps(check, indent=2, default=str))
