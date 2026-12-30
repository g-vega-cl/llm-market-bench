"""5-minute live intraday runner for Auto-Go Research Swarm (`live_spy` + `live_btc`).

Completely isolated from the public `live-spy-trader` and `live-btc-trader` daemons:
- Reads recent 1-minute bars from `public.live_trader_bars` first, validates freshness
  (`<= 15 min`), and falls back to Alpaca Data API if stale or empty; refuses to trade
  if fresh tape is still unavailable.
- Reads recent `MARKET_MOVING` catalysts from `public.intraday_market_news` read-only.
- Runs `swarm-live-spy-vwap` during regular US equity hours (9:30 to 16:00 ET Mon-Fri)
  and `swarm-live-btc-momentum` 24/7 via `auto` (`X-Purpose: swarm-live-spy|btc`).
- Executes cash/virtual-short paper legs via `execute_intraday_portfolio_turn(...,
  alpaca_broker=None, reasoning_source="swarm", skip_alpaca_mirror=True)`.
- Writes telemetry exclusively to `public.swarm_turns` (never touches `market_feeling`).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from core.config import ALPACA_API_KEY, ALPACA_SECRET_KEY, AUTO_MODEL, logger
from core.db import get_db_client
from core.time_utils import EASTERN_TZ
from swarm.prompt_store import (
    SWARM_LIVE_PROMPT_NAME,
    get_active_swarm_variant,
    save_swarm_variant,
)
from swarm.roster import (
    LIVE_SWARM_LANES,
    SwarmLane,
    SwarmSlotSpec,
    compose_lane_prompt,
    get_roster_for_lanes,
    sync_roster_to_db,
)
from trading.intraday_llm import (
    DEFAULT_CHEAP_PROXY_URL,
    TRADER_LLM_TIMEOUT_SECONDS,
    _extract_json_decision,
    calculate_technical_snapshot,
    query_multi_tier_llm_raw,
    truncate_reasoning_trace,
)
from trading.intraday_portfolio import (
    execute_intraday_portfolio_turn,
    get_live_trader_open_shorts,
    get_live_trader_position,
    summarize_open_shorts,
)
from trading.intraday_tape import fetch_crypto_intraday_bars, fetch_intraday_bars
from trading.market_calendar import get_market_calendar

SWARM_LIVE_INTERVAL_SECONDS = 300
SWARM_LIVE_BAR_LIMIT = 120
SWARM_LIVE_MAX_BAR_AGE_MINUTES = 15.0
SWARM_LIVE_VALID_ACTIONS = frozenset({"BUY", "SELL", "SHORT", "COVER", "HOLD"})


def ticker_for_live_lane(lane: SwarmLane) -> str:
    return "BTC/USD" if lane == SwarmLane.LIVE_BTC else "SPY"


def purpose_for_live_lane(lane: SwarmLane) -> str:
    return "swarm-live-btc" if lane == SwarmLane.LIVE_BTC else "swarm-live-spy"


def is_live_slot_active_window(slot: SwarmSlotSpec, now_et: datetime | None = None) -> bool:
    """BTC runs 24/7; SPY runs strictly during US regular market hours."""
    if slot.lane == SwarmLane.LIVE_BTC:
        return True
    now = now_et or datetime.now(EASTERN_TZ)
    return bool(get_market_calendar().is_open(now))


def _latest_bar_age_minutes(bars: list[dict[str, Any]], now_et: datetime) -> float | None:
    if not bars:
        return None
    raw_ts = str(bars[-1].get("time") or "").strip()
    if not raw_ts:
        return None
    try:
        parsed = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    now_utc = now_et.astimezone(UTC) if now_et.tzinfo else now_et.replace(tzinfo=EASTERN_TZ).astimezone(UTC)
    return max(0.0, (now_utc - parsed.astimezone(UTC)).total_seconds() / 60.0)


def is_tape_fresh(
    bars: list[dict[str, Any]],
    now_et: datetime,
    *,
    max_age_minutes: float = SWARM_LIVE_MAX_BAR_AGE_MINUTES,
) -> bool:
    """Return True when the latest 1m bar is within `max_age_minutes` of `now_et`."""
    age = _latest_bar_age_minutes(bars, now_et)
    return age is not None and age <= max_age_minutes


def fetch_recent_tape_from_db(sb_client: Any, ticker: str, limit: int = SWARM_LIVE_BAR_LIMIT) -> list[dict[str, Any]]:
    """Read latest 1m bars chronologically from `public.live_trader_bars`."""
    try:
        res = (
            sb_client.table("live_trader_bars")
            .select("bar_time, open, high, low, close, volume")
            .eq("ticker", ticker.upper())
            .order("bar_time", desc=True)
            .limit(limit)
            .execute()
        )
        rows = list(getattr(res, "data", None) or [])
    except Exception:
        logger.exception("Failed reading live_trader_bars for %s", ticker)
        return []

    return [
        {
            "time": str(r.get("bar_time") or ""),
            "open": float(r.get("open") or 0.0),
            "high": float(r.get("high") or 0.0),
            "low": float(r.get("low") or 0.0),
            "close": float(r.get("close") or 0.0),
            "volume": float(r.get("volume") or 0.0),
        }
        for r in reversed(rows)
        if float(r.get("close") or 0.0) > 0
    ]


async def _fetch_fallback_bars_from_alpaca(lane: SwarmLane, ticker: str) -> list[dict[str, Any]]:
    """Fallback to Alpaca Data API when DB `live_trader_bars` are empty or stale."""
    if not ALPACA_API_KEY or not ALPACA_SECRET_KEY:
        return []
    try:
        if lane == SwarmLane.LIVE_BTC:
            from alpaca.data.historical import CryptoHistoricalDataClient

            client = CryptoHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY)
            return list(
                await fetch_crypto_intraday_bars(client, ticker=ticker, window_minutes=SWARM_LIVE_BAR_LIMIT) or []
            )
        from alpaca.data.historical import StockHistoricalDataClient

        client = StockHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY)
        return list(await fetch_intraday_bars(client, ticker=ticker, window_minutes=SWARM_LIVE_BAR_LIMIT) or [])
    except Exception:
        logger.exception("Alpaca fallback bar fetch failed for %s", ticker)
        return []


def fetch_recent_intraday_headlines(sb_client: Any, limit: int = 5) -> list[str]:
    """Read latest MARKET_MOVING headlines from `public.intraday_market_news` read-only."""
    try:
        res = (
            sb_client.table("intraday_market_news")
            .select("headline, source, event_timestamp")
            .eq("jev_choice", "MARKET_MOVING")
            .order("event_timestamp", desc=True)
            .limit(limit)
            .execute()
        )
        rows = getattr(res, "data", None) or []
        return [
            f"- [{r.get('source') or 'wire'}] {str(r.get('headline') or '').strip()}"
            for r in rows
            if str(r.get("headline") or "").strip()
        ]
    except Exception:
        logger.exception("Failed reading intraday_market_news for swarm live context")
        return []


def _format_live_position_block(
    sb_client: Any,
    portfolio_id: str | None,
    ticker: str,
    last_close: float,
    fractional: bool,
) -> str:
    if not portfolio_id:
        return "Current Position: FLAT (no portfolio_id yet)"
    pos = get_live_trader_position(sb_client, portfolio_id, ticker)
    long_qty = float(pos.get("quantity") or 0.0)
    avg_cost = float(pos.get("average_cost_basis") or 0.0)
    shorts = get_live_trader_open_shorts(sb_client, portfolio_id, ticker)
    short_qty, short_avg, _, short_unr = summarize_open_shorts(shorts, last_close, fractional=fractional)
    if long_qty > 0:
        pnl = (last_close - avg_cost) * long_qty
        return f"Current Position: LONG {long_qty:g} {ticker} @ avg ${avg_cost:.2f} (unrealized ${pnl:+.2f})"
    if short_qty > 0:
        return f"Current Position: SHORT {short_qty:g} {ticker} @ avg ${short_avg:.2f} (unrealized ${short_unr:+.2f})"
    return f"Current Position: FLAT (100% cash, {ticker} spot ${last_close:.2f})"


async def resolve_live_slot_prompt(slot: SwarmSlotSpec, *, dry_run: bool = False) -> tuple[str, str]:
    """Load or seed the isolated `SWARM_LIVE_INTRADAY_PROMPT` for a live swarm slot."""
    variant = await get_active_swarm_variant(track_id=slot.owner_id, prompt_name=SWARM_LIVE_PROMPT_NAME)
    if variant and variant.get("prompt_content"):
        return str(variant["prompt_content"]), str(variant.get("variant_tag") or "")

    seed_prompt = compose_lane_prompt(slot, slot.seed_strategy, slot.seed_blocks)
    if dry_run:
        return seed_prompt, f"{slot.owner_id}-seed-dryrun"

    today = datetime.now(EASTERN_TZ).date()
    tag = await save_swarm_variant(
        track_id=slot.owner_id,
        prompt_content=seed_prompt,
        week_start=today,
        week_end=today + timedelta(days=28),
        prompt_name=SWARM_LIVE_PROMPT_NAME,
        metrics={"score": 0.0},
        change_description=f"Seed live 5m archetype baseline ({slot.archetype})",
        experiment_type="baseline",
        research_output={
            "selected_prompt_blocks": list(slot.seed_blocks),
            "charter": slot.charter,
            "lane": slot.lane.value,
        },
    )
    return seed_prompt, tag


async def _load_fresh_bars(sb: Any, slot: SwarmSlotSpec, ticker: str, now_et: datetime) -> list[dict[str, Any]]:
    """Prefer fresh DB `live_trader_bars`; fall back to Alpaca Data API when stale or empty."""
    bars = fetch_recent_tape_from_db(sb, ticker)
    if is_tape_fresh(bars, now_et):
        return bars
    fallback = await _fetch_fallback_bars_from_alpaca(slot.lane, ticker)
    if is_tape_fresh(fallback, now_et):
        return fallback
    return []


async def run_swarm_live_step(
    slot: SwarmSlotSpec,
    *,
    sb_client: Any = None,
    http_client: httpx.AsyncClient | None = None,
    cheap_proxy_url: str = DEFAULT_CHEAP_PROXY_URL,
    now_et: datetime | None = None,
    dry_run: bool = False,
    force_open: bool = False,
) -> dict[str, Any]:
    """Execute one 5-minute intraday turn for a single live swarm slot."""
    sb = sb_client or get_db_client()
    now = now_et or datetime.now(EASTERN_TZ)
    is_open = True if force_open else is_live_slot_active_window(slot, now)
    ticker = ticker_for_live_lane(slot.lane)
    fractional = slot.lane == SwarmLane.LIVE_BTC

    if not is_open:
        return {"owner_id": slot.owner_id, "ticker": ticker, "status": "market_closed", "action": "HOLD"}

    bars = await _load_fresh_bars(sb, slot, ticker, now)
    if not bars:
        logger.warning("No fresh 1m bars available for %s (%s); skipping turn", slot.owner_id, ticker)
        return {"owner_id": slot.owner_id, "ticker": ticker, "status": "stale_bars", "action": "HOLD"}

    last_close = float(bars[-1]["close"])
    tech = calculate_technical_snapshot(bars)
    headlines = fetch_recent_intraday_headlines(sb, limit=5)

    slot_res = sb.table("swarm_slots").select("portfolio_id, epoch_number").eq("owner_id", slot.owner_id).execute()
    slot_rows = getattr(slot_res, "data", None) or []
    portfolio_id = str(slot_rows[0]["portfolio_id"]) if slot_rows and slot_rows[0].get("portfolio_id") else None
    epoch_number = int(slot_rows[0].get("epoch_number") or 1) if slot_rows else 1

    system_prompt, variant_tag = await resolve_live_slot_prompt(slot, dry_run=dry_run)
    pos_block = _format_live_position_block(sb, portfolio_id, ticker, last_close, fractional)
    recent_tail = "\n".join(
        f"  {b['time'][-8:]} O={b['open']:.2f} H={b['high']:.2f} L={b['low']:.2f} C={b['close']:.2f} V={b['volume']:.0f}"
        for b in bars[-10:]
    )
    user_prompt = (
        f"Ticker: {ticker} | Timestamp: {now.strftime('%Y-%m-%d %H:%M ET')}\n"
        f"{pos_block}\n"
        f"Technicals (1m rolling): Close=${last_close:.2f} | VWAP=${tech['vwap']:.2f} | "
        f"EMA20=${tech['ema_20']:.2f} | RSI14={tech['rsi_14']:.1f} | Trend={tech['trend']}\n"
        f"Last 10 1m Bars:\n{recent_tail}\n"
        f"Market-Moving Headlines:\n" + ("\n".join(headlines) if headlines else "- None")
    )

    try:
        raw_resp = await asyncio.wait_for(
            query_multi_tier_llm_raw(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                http_client=http_client,
                cheap_proxy_url=cheap_proxy_url,
                purpose=purpose_for_live_lane(slot.lane),
                model=AUTO_MODEL,
            ),
            timeout=TRADER_LLM_TIMEOUT_SECONDS,
        )
        decision = _extract_json_decision(raw_resp.get("content") or "")
        action = str(decision.get("action") or "HOLD").strip().upper()
        if action not in SWARM_LIVE_VALID_ACTIONS:
            action = "HOLD"
        conviction = int(decision.get("conviction") or 50)
        thought = str(decision.get("thought") or "Evaluated 5m tape.")[:500]
        reasoning_trace = truncate_reasoning_trace(raw_resp.get("reasoning") or "")

        trades_executed = 0
        exec_status = "DRY_RUN"
        if not dry_run:
            turn = await execute_intraday_portfolio_turn(
                sb_client=sb,
                action=action,
                current_price=last_close,
                is_market_open=True,
                thought=thought,
                reasoning_trace=reasoning_trace,
                alpaca_broker=None,
                ticker=ticker,
                owner_id=slot.owner_id,
                fractional=fractional,
                reasoning_source="swarm",
                skip_alpaca_mirror=True,
            )
            exec_status = str(turn.get("status") or "NO_OP")
            trades_executed = 1 if exec_status == "EXECUTED" else 0
            portfolio_id = str(turn.get("portfolio_id") or portfolio_id or "") or None
            turn_status = "ok" if trades_executed > 0 else "flat"

            sb.table("swarm_turns").insert(
                {
                    "owner_id": slot.owner_id,
                    "portfolio_id": portfolio_id,
                    "epoch_number": epoch_number,
                    "lane": slot.lane.value,
                    "session_date": now.date().isoformat(),
                    "prompt_variant_tag": variant_tag,
                    "status": turn_status,
                    "decisions_count": 1,
                    "trades_executed": trades_executed,
                    "tool_calls_count": 0,
                    "tool_failures_count": 0,
                    "decisions_json": [
                        {
                            "ticker": ticker,
                            "action": action,
                            "conviction": conviction,
                            "price": last_close,
                            "thought": thought,
                            "exec_status": exec_status,
                        }
                    ],
                    "summary": f"{action} {ticker} @ ${last_close:.2f} (conv {conviction}%, {exec_status})"[:1000],
                }
            ).execute()
            sb.table("swarm_slots").update(
                {"active_variant_tag": variant_tag, "updated_at": datetime.now(UTC).isoformat()}
            ).eq("owner_id", slot.owner_id).execute()

        return {
            "owner_id": slot.owner_id,
            "ticker": ticker,
            "status": "ok" if trades_executed > 0 else "flat",
            "action": action,
            "conviction": conviction,
            "price": last_close,
            "trades_executed": trades_executed,
            "exec_status": exec_status,
            "variant_tag": variant_tag,
        }
    except Exception as exc:
        logger.exception("Swarm live 5m turn failed for %s", slot.owner_id)
        if not dry_run:
            sb.table("swarm_turns").insert(
                {
                    "owner_id": slot.owner_id,
                    "portfolio_id": portfolio_id,
                    "epoch_number": epoch_number,
                    "lane": slot.lane.value,
                    "session_date": now.date().isoformat(),
                    "prompt_variant_tag": variant_tag,
                    "status": "error",
                    "decisions_count": 0,
                    "trades_executed": 0,
                    "tool_calls_count": 0,
                    "tool_failures_count": 0,
                    "decisions_json": [],
                    "summary": f"Live 5m turn error on {ticker}",
                    "error_message": str(exc)[:1000],
                }
            ).execute()
        return {"owner_id": slot.owner_id, "ticker": ticker, "status": "error", "error": str(exc)}


async def run_swarm_live_once(
    *,
    lane_filter: str | None = None,
    dry_run: bool = False,
    force_open: bool = False,
) -> list[dict[str, Any]]:
    """Run one 5-minute cycle across the live swarm slots (`live_spy`, `live_btc`)."""
    sb = get_db_client()
    slots = list(get_roster_for_lanes(LIVE_SWARM_LANES))
    if lane_filter:
        clean = lane_filter.strip().lower()
        slots = [s for s in slots if s.lane.value == clean or s.owner_id == clean]
    if not slots:
        return []
    if not dry_run:
        await sync_roster_to_db(sb, tuple(slots))

    async with httpx.AsyncClient(timeout=200.0) as http_client:
        results = await asyncio.gather(
            *(
                run_swarm_live_step(
                    slot,
                    sb_client=sb,
                    http_client=http_client,
                    dry_run=dry_run,
                    force_open=force_open,
                )
                for slot in slots
            )
        )
    return list(results)


async def run_swarm_live_loop(
    *,
    interval_seconds: int = SWARM_LIVE_INTERVAL_SECONDS,
    lane_filter: str | None = None,
) -> None:
    """Continuously run live 5-minute swarm turns every `interval_seconds` (default 300s)."""
    logger.info("Starting Auto-Go Research Swarm 5m live loop (interval=%ds, lane=%s)", interval_seconds, lane_filter)
    while True:
        try:
            results = await run_swarm_live_once(lane_filter=lane_filter, dry_run=False)
            logger.info(
                "Swarm live 5m cycle: %s",
                ", ".join(f"{r['owner_id']}={r.get('action', r.get('status'))}" for r in results),
            )
        except Exception:
            logger.exception("Swarm live 5m loop iteration failed")
        await asyncio.sleep(max(30, int(interval_seconds)))
