"""Settle SHORT legs stranded by the aborted 2026-12-03 close run, per lane.

The 15:30 ET ingestion run that day aborted with "Market is currently closed
(Time: 15:31 ET)" — the offline calendar called Dec 3 a 13:00 half day — so no
daily close lane ran. Each lane settles at *its own* instrument's session close:

    lane  owner prefix               price    exit stamp (ET)
    spy   sys-daily-spy-             739.14   15:57
    tlt   sys-daily-tlt-close-        79.88   16:00 (the bond lane's own edge)

A date-keyed scan once matched TLT shorts and would have covered them at the SPY
close; the lane prefix *and* the ticker must both match, and a settlement larger
than 20% of equity aborts the run.

    ./apps/engine/.venv/bin/python3 specs/daily-spy-session/repair_settle_stranded_shorts.py --lane tlt

Runs actually applied on 2026-12-04 (each dry-run first, then `--apply`):

    lane  session     price    stamp                    legs  pnl
    spy   2026-12-03  739.14   2026-12-03T20:57:00Z     4     -72.93 each
    tlt   2026-12-03  79.88    2026-12-03T21:00:00Z     2     -16.12, -16.51
    tlt   2026-12-02  79.81    2026-12-02T21:00:00Z     2     +69.30, +67.65
    spy   2026-12-03  739.14   2026-12-03T20:57:00Z     1     -78.54  (portfolio
          c071b541, run separately before this script existed)

The 12-02 bond pair only surfaced when shorts were paired with covers 1:1: a 12-03
COVER made an older 12-02 SHORT look closed under a "cover at or after" test.
"""

import json
import sys
from pathlib import Path

import requests

ENGINE = Path(__file__).resolve().parents[1] / "apps" / "engine"
SESSION = "2026-12-03"

LANES = {
    "spy": {
        "prefix": "sys-daily-spy-",
        "ticker": "SPY",
        "price": 739.14,
        "stamp": "2026-12-03T20:57:00Z",
    },
    "tlt": {
        "prefix": "sys-daily-tlt-close-",
        "ticker": "TLT",
        "price": 79.88,
        "stamp": "2026-12-03T21:00:00Z",
    },
}

APPLY = "--apply" in sys.argv


def _arg(flag, default=None):
    return sys.argv[sys.argv.index(flag) + 1] if flag in sys.argv else default


LANE = _arg("--lane", "spy")
if LANE not in LANES:
    raise SystemExit(f"unknown lane {LANE!r}; choose from {sorted(LANES)}")
CFG = dict(LANES[LANE])
# The run above settled 12-03; the bond lane also had a leg stranded on 12-02, so the
# session, its close and the stamp are overridable rather than hardcoded.
SESSION = _arg("--session", SESSION)
CFG["price"] = float(_arg("--price", CFG["price"]))
CFG["stamp"] = _arg("--stamp", CFG["stamp"])


def load_env(path):
    env = {}
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


env = load_env(ENGINE / ".env")
KEY = env["SUPABASE_SERVICE_ROLE_KEY"]
URL = env["SUPABASE_PROJECT_URL"].rstrip("/")
H = {
    "apikey": KEY,
    "Authorization": f"Bearer {KEY}",
    "Content-Type": "application/json",
    "Prefer": "return=representation",
}


def get(table, **p):
    r = requests.get(f"{URL}/rest/v1/{table}", headers=H, params=p, timeout=30)
    r.raise_for_status()
    return r.json()


def post(table, payload, on_conflict=None):
    headers = dict(H)
    params = {}
    if on_conflict:
        headers["Prefer"] = "resolution=merge-duplicates,return=representation"
        params["on_conflict"] = on_conflict
    r = requests.post(
        f"{URL}/rest/v1/{table}",
        headers=headers,
        params=params,
        data=json.dumps(payload),
        timeout=30,
    )
    r.raise_for_status()
    return r.json()


def patch(table, params, payload):
    r = requests.patch(
        f"{URL}/rest/v1/{table}",
        headers=H,
        params=params,
        data=json.dumps(payload),
        timeout=30,
    )
    r.raise_for_status()
    return r.json()


shorts = get(
    "trades",
    signal="eq.SHORT",
    realized_pnl="is.null",
    executed_at=f"gte.{SESSION}T00:00:00Z",
    select="id,portfolio_id,quantity,price,executed_at",
)
shorts = [s for s in shorts if str(s["executed_at"])[:10] == SESSION]
print(
    f"lane={LANE} ticker={CFG['ticker']} close={CFG['price']} — {len(shorts)} candidate SHORT leg(s)\n"
)

plans = []
for short in shorts:
    portfolio = get(
        "portfolios",
        id=f"eq.{short['portfolio_id']}",
        select="id,owner_id,cash_balance,total_equity",
    )[0]
    if not str(portfolio.get("owner_id", "")).startswith(CFG["prefix"]):
        print(f"SKIP {portfolio['owner_id']:<45} not the {LANE} lane")
        continue

    qty = int(short["quantity"])
    entry = float(short["price"])
    realized = (entry - CFG["price"]) * qty
    if abs(realized) > 0.2 * max(1.0, float(portfolio["total_equity"])):
        raise SystemExit(
            f"ABORT: {portfolio['owner_id']} settlement of {realized:+.2f} exceeds 20% of "
            f"equity {portfolio['total_equity']:.2f} — wrong instrument or wrong price"
        )
    pct = ((entry - CFG["price"]) / entry) * 100.0
    perf = get(
        "portfolio_performance",
        portfolio_id=f"eq.{short['portfolio_id']}",
        date=f"eq.{SESSION}",
        select="*",
    )
    plans.append(
        {
            "portfolio": portfolio,
            "short": short,
            "qty": qty,
            "entry": entry,
            "realized": realized,
            "pct": pct,
            "cash_new": float(portfolio["cash_balance"]) + realized,
            "equity_new": float(portfolio["total_equity"]) + realized,
            "perf_new": (float(perf[0]["total_equity"]) + realized)
            if perf
            else float(portfolio["total_equity"]) + realized,
        }
    )
    print(
        f"{portfolio['owner_id']:<45} SHORT {qty} @ {entry:.2f} -> pnl {realized:+.2f} "
        f"cash {portfolio['cash_balance']:.2f} -> {plans[-1]['cash_new']:.2f}"
    )

print(f"\n{len(plans)} to settle at {CFG['price']} stamped {CFG['stamp']}")
if not APPLY:
    print("Dry run. Re-run with --apply to write.")
    sys.exit(0)

for plan in plans:
    portfolio, short = plan["portfolio"], plan["short"]
    post(
        "trades",
        {
            "portfolio_id": portfolio["id"],
            "ticker": CFG["ticker"],
            "signal": "COVER",
            "quantity": plan["qty"],
            "price": CFG["price"],
            "total_cost": plan["qty"] * CFG["price"],
            "realized_pnl": plan["realized"],
            "realized_pnl_pct": plan["pct"],
            "alpaca_status": "NO_MIRROR",
            "executed_at": CFG["stamp"],
            "reasoning": "settled by repair: 2026-12-03 close lane aborted on a bogus 13:00 half day",
        },
    )
    patch(
        "trades",
        {"id": f"eq.{short['id']}"},
        {"realized_pnl": plan["realized"], "realized_pnl_pct": plan["pct"]},
    )
    patch(
        "portfolios",
        {"id": f"eq.{portfolio['id']}"},
        {
            "cash_balance": plan["cash_new"],
            "total_equity": plan["equity_new"],
            "realized": plan["equity_new"],
            "buying_power": plan["cash_new"],
            "excess_liquidity": plan["cash_new"],
        },
    )
    post(
        "portfolio_performance",
        {
            "portfolio_id": portfolio["id"],
            "date": SESSION,
            "total_equity": plan["perf_new"],
            "cash_balance": plan["perf_new"],
            "buying_power": plan["perf_new"],
            "sma": 0.0,
            "realized": plan["perf_new"],
        },
        on_conflict="portfolio_id,date",
    )
    print(f"settled {portfolio['owner_id']}")

left = get(
    "trades",
    signal="eq.SHORT",
    realized_pnl="is.null",
    executed_at=f"gte.{SESSION}T00:00:00Z",
    select="id,portfolio_id,executed_at",
)
left = [r for r in left if str(r["executed_at"])[:10] == SESSION]
print(f"\nremaining {SESSION} shorts across all lanes: {len(left)}")
