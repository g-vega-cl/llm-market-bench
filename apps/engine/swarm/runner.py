"""Daily execution runner for the Auto-Go Research Swarm (Phase 1: 18 daily portfolios).

Reads today's already-ingested newsletters, consensus memories, macro context, and
live quotes READ-ONLY, runs each swarm slot through `auto-go` (`X-Purpose: swarm-portfolio`),
executes cash-only paper trades with `skip_alpaca_mirror=True`, and records per-slot
telemetry exclusively in `public.swarm_turns`.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from autoresearch.prompt_blocks import render_prompt_blocks
from autoresearch.prompt_store import get_active_variant
from core.config import AUTO_GO_MODEL, logger
from core.db import get_db_client
from core.llm.analysis import analyze_with_provider
from core.llm.prompts import (
    CORE_ANALYSIS_SYSTEM_PROMPT,
    SYSTEM_PROMPT_CONSTRAINTS_FOOTER,
    SYSTEM_PROMPT_CONSTRAINTS_HEADER,
    split_prompt,
)
from core.macro_tracker import get_global_macro_context
from core.time_utils import EASTERN_TZ, get_current_day_info
from execution.market_data import MarketDataManager
from execution.portfolio import Portfolio
from memory.store import get_top_trending_concepts, retrieve_top_memories
from swarm.prompt_store import get_active_swarm_variant, save_swarm_variant
from swarm.roster import (
    PHASE_1_ROSTER,
    SWARM_COHORT,
    SwarmRole,
    SwarmSlotSpec,
    compose_swarm_prompt,
    sync_roster_to_db,
)

SWARM_DAILY_PURPOSE = "swarm-portfolio"
DEFAULT_MAX_CONCURRENCY = 4
DEFAULT_NEWSLETTER_LOOKBACK_LIMIT = 15


def _load_recent_news_chunks(sb_client: Any, limit: int = DEFAULT_NEWSLETTER_LOOKBACK_LIMIT) -> list[dict[str, Any]]:
    """Read recent newsletter chunks read-only from `newsletter_snapshots` (fallback: `generated_newsletters`)."""
    try:
        res = (
            sb_client.table("newsletter_snapshots")
            .select("source_id, sender, subject, content, created_at")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        rows = getattr(res, "data", None) or []
        chunks = [
            {
                "source_id": str(r.get("source_id") or r.get("id") or f"snap-{idx}"),
                "sender": str(r.get("sender") or "Newsletter"),
                "subject": str(r.get("subject") or "Market Briefing"),
                "content": str(r.get("content") or ""),
            }
            for idx, r in enumerate(rows)
            if str(r.get("content") or "").strip()
        ]
        if chunks:
            return chunks
    except Exception:
        logger.exception("Failed reading newsletter_snapshots for swarm daily context")

    try:
        gen_res = (
            sb_client.table("generated_newsletters")
            .select("id, title, content, created_at")
            .order("created_at", desc=True)
            .limit(3)
            .execute()
        )
        gen_rows = getattr(gen_res, "data", None) or []
        return [
            {
                "source_id": f"generated-{r.get('id', idx)}",
                "sender": "Benchify Daily Briefing",
                "subject": str(r.get("title") or "Daily Briefing"),
                "content": str(r.get("content") or ""),
            }
            for idx, r in enumerate(gen_rows)
            if str(r.get("content") or "").strip()
        ]
    except Exception:
        logger.exception("Failed reading generated_newsletters fallback for swarm daily context")
        return []


def _format_portfolio_context(portfolio: Portfolio, price_map: dict[str, float]) -> str:
    """Format cash and open positions for prompt injection."""
    lines = [
        f"Cash Balance: ${portfolio.cash_balance:,.2f}",
        f"Total Equity: ${portfolio.total_equity:,.2f}",
        "Current Positions:",
    ]
    if not portfolio.positions:
        lines.append("- None (100% Cash)")
    else:
        for ticker, pos in sorted(portfolio.positions.items()):
            px = price_map.get(ticker, pos.average_cost_basis)
            val = pos.quantity * px
            lines.append(f"- {ticker}: {pos.quantity} shares @ avg ${pos.average_cost_basis:.2f} (mkt ${val:,.2f})")
    return "\n".join(lines)


async def resolve_slot_prompt(slot: SwarmSlotSpec, *, dry_run: bool = False) -> tuple[str, str | None]:
    """Resolve `(system_prompt, prompt_variant_tag)` for a mirror or exploratory swarm slot."""
    if slot.role == SwarmRole.MIRROR:
        if not slot.mirrored_track_id:
            return CORE_ANALYSIS_SYSTEM_PROMPT, "baseline-frozen"
        variant = await get_active_variant(track_id=slot.mirrored_track_id)
        if variant and variant.get("prompt_content"):
            ro = variant.get("research_output")
            blocks_text = render_prompt_blocks(ro.get("selected_prompt_blocks")) if isinstance(ro, dict) else ""
            _, mutable_part, _ = split_prompt(str(variant["prompt_content"]))
            rendered = (
                SYSTEM_PROMPT_CONSTRAINTS_HEADER + blocks_text + mutable_part + SYSTEM_PROMPT_CONSTRAINTS_FOOTER
                if mutable_part.strip()
                else str(variant["prompt_content"])
            )
            return rendered, str(variant.get("variant_tag") or slot.mirrored_track_id)
        return CORE_ANALYSIS_SYSTEM_PROMPT, f"{slot.mirrored_track_id}-fallback"

    variant = await get_active_swarm_variant(track_id=slot.owner_id)
    if variant and variant.get("prompt_content"):
        return str(variant["prompt_content"]), str(variant.get("variant_tag") or "")

    seed_prompt = compose_swarm_prompt(
        charter=slot.charter,
        mutable_strategy=slot.seed_strategy,
        selected_blocks=slot.seed_blocks,
    )
    if dry_run:
        return seed_prompt, f"{slot.owner_id}-seed-dryrun"

    today = datetime.now(EASTERN_TZ).date()
    tag = await save_swarm_variant(
        track_id=slot.owner_id,
        prompt_content=seed_prompt,
        week_start=today,
        week_end=today,
        metrics={"score": 0.0},
        change_description=f"Seed archetype baseline ({slot.archetype})",
        experiment_type="baseline",
        research_output={"selected_prompt_blocks": list(slot.seed_blocks), "charter": slot.charter},
        parent_tag=None,
    )
    return seed_prompt, tag


def _record_swarm_turn(
    sb_client: Any,
    *,
    slot: SwarmSlotSpec,
    portfolio_id: str | None,
    epoch_number: int,
    session_date: str,
    variant_tag: str | None,
    status: str,
    decisions_payload: list[dict[str, Any]],
    trades_executed: int,
    tool_calls_count: int,
    tool_failures_count: int,
    summary: str,
    error_message: str | None = None,
) -> None:
    """Persist one isolated turn record to `public.swarm_turns`."""
    sb_client.table("swarm_turns").insert(
        {
            "owner_id": slot.owner_id,
            "portfolio_id": portfolio_id,
            "epoch_number": epoch_number,
            "lane": slot.lane.value,
            "session_date": session_date,
            "prompt_variant_tag": variant_tag,
            "status": status,
            "decisions_count": len(decisions_payload),
            "trades_executed": trades_executed,
            "tool_calls_count": tool_calls_count,
            "tool_failures_count": tool_failures_count,
            "decisions_json": decisions_payload,
            "summary": summary[:1000],
            "error_message": error_message[:1000] if error_message else None,
        }
    ).execute()


async def _execute_slot_decisions(
    portfolio: Portfolio,
    decisions: list[Any],
    price_map: dict[str, float],
    market_data: MarketDataManager,
    *,
    dry_run: bool,
) -> int:
    """Execute validated BUY/SELL decisions in a swarm portfolio without Alpaca mirroring."""
    executed = 0
    for dec in decisions:
        signal = str(getattr(dec, "signal", "HOLD") or "HOLD").upper()
        ticker = str(getattr(dec, "ticker", "") or "").strip().upper()
        if signal not in ("BUY", "SELL") or not ticker:
            continue
        price = price_map.get(ticker) or getattr(dec, "injected_market_price", None)
        if not price or price <= 0:
            quote = await market_data.get_quote(ticker)
            if quote and quote.exists and quote.price > 0:
                price = quote.price
                price_map[ticker] = price
        if not price or price <= 0:
            continue

        if signal == "BUY":
            alloc_pct = float(getattr(dec, "allocation_percentage", 0) or 0)
            if alloc_pct <= 0:
                continue
            budget = min(portfolio.cash_balance, portfolio.total_equity * (alloc_pct / 100.0))
            qty = int(budget // price)
            if qty <= 0:
                continue
        else:
            pos = portfolio.positions.get(ticker)
            if not pos or pos.quantity <= 0:
                continue
            alloc_pct = float(getattr(dec, "allocation_percentage", 100) or 100)
            qty = max(1, min(pos.quantity, int(round(pos.quantity * (alloc_pct / 100.0)))))

        if dry_run:
            executed += 1
            continue

        reason = str(getattr(dec, "reasoning", "") or f"Swarm {signal} {ticker}")[:500]
        trade_id = await portfolio.execute_trade(
            ticker=ticker,
            quantity=qty,
            price=float(price),
            signal=signal,
            current_prices=price_map,
            reason=reason,
            reasoning_source="swarm",
            skip_alpaca_mirror=True,
        )
        if trade_id:
            executed += 1
    return executed


async def _run_single_slot(
    slot: SwarmSlotSpec,
    *,
    sb_client: Any,
    chunks: list[dict[str, Any]],
    rag_context: str,
    macro_context: str,
    market_data_block: str,
    price_map: dict[str, float],
    market_data: MarketDataManager,
    day_info: str,
    session_date: str,
    epoch_number: int,
    dry_run: bool,
) -> dict[str, Any]:
    """Execute one swarm slot end-to-end and persist its isolated `swarm_turns` row."""
    portfolio = Portfolio(owner_id=slot.owner_id, cohort=SWARM_COHORT)
    await portfolio.initialize()
    portfolio_id = str(portfolio.id) if portfolio.id else None
    tool_stats = {"tool_calls": 0, "tool_failures": 0}
    variant_tag: str | None = None

    try:
        system_prompt, variant_tag = await resolve_slot_prompt(slot, dry_run=dry_run)
        resp = await analyze_with_provider(
            provider="auto_go",
            model_name=AUTO_GO_MODEL,
            chunks=chunks,
            context=rag_context,
            portfolio_context=_format_portfolio_context(portfolio, price_map),
            current_day_info=day_info,
            macro_context=macro_context,
            market_data_block=market_data_block,
            owner_id=slot.owner_id,
            system_prompt_override=system_prompt,
            purpose=SWARM_DAILY_PURPOSE,
            tool_stats=tool_stats,
            skip_reasoning_log=True,
        )
        decisions = list(getattr(resp, "decisions", None) or [])
        trades_executed = await _execute_slot_decisions(portfolio, decisions, price_map, market_data, dry_run=dry_run)
        serialized = [d.model_dump(mode="json") if hasattr(d, "model_dump") else {"raw": str(d)} for d in decisions]
        status = "ok" if trades_executed > 0 or decisions else "flat"
        summary = f"{len(decisions)} decisions, {trades_executed} trades ({tool_stats['tool_calls']} tools)"

        if not dry_run:
            _record_swarm_turn(
                sb_client,
                slot=slot,
                portfolio_id=portfolio_id,
                epoch_number=epoch_number,
                session_date=session_date,
                variant_tag=variant_tag,
                status=status,
                decisions_payload=serialized,
                trades_executed=trades_executed,
                tool_calls_count=tool_stats["tool_calls"],
                tool_failures_count=tool_stats["tool_failures"],
                summary=summary,
            )
            sb_client.table("swarm_slots").update(
                {"active_variant_tag": variant_tag, "updated_at": datetime.now(UTC).isoformat()}
            ).eq("owner_id", slot.owner_id).execute()

        return {
            "owner_id": slot.owner_id,
            "status": status,
            "variant_tag": variant_tag,
            "decisions": len(decisions),
            "trades_executed": trades_executed,
            **tool_stats,
        }
    except Exception as exc:
        logger.exception("Swarm daily run failed for %s", slot.owner_id)
        if not dry_run:
            _record_swarm_turn(
                sb_client,
                slot=slot,
                portfolio_id=portfolio_id,
                epoch_number=epoch_number,
                session_date=session_date,
                variant_tag=variant_tag,
                status="error",
                decisions_payload=[],
                trades_executed=0,
                tool_calls_count=tool_stats["tool_calls"],
                tool_failures_count=tool_stats["tool_failures"],
                summary="Turn failed with exception",
                error_message=str(exc),
            )
        return {
            "owner_id": slot.owner_id,
            "status": "error",
            "variant_tag": variant_tag,
            "decisions": 0,
            "trades_executed": 0,
            "error": str(exc),
            **tool_stats,
        }


async def run_swarm_daily(
    *,
    dry_run: bool = False,
    owner_filter: str | None = None,
    max_concurrency: int = DEFAULT_MAX_CONCURRENCY,
) -> list[dict[str, Any]]:
    """Run Phase 1 daily multi-stock swarm portfolios on `auto-go`."""
    sb_client = get_db_client()
    slots = [s for s in PHASE_1_ROSTER if not owner_filter or s.owner_id == owner_filter]
    if not slots:
        logger.warning("No swarm slots matched owner_filter=%s", owner_filter)
        return []

    if not dry_run:
        await sync_roster_to_db(sb_client, tuple(slots))

    # Load epoch numbers from swarm_slots.
    slot_rows_res = sb_client.table("swarm_slots").select("owner_id, epoch_number").execute()
    epoch_by_owner = {
        str(r["owner_id"]): int(r.get("epoch_number") or 1) for r in (getattr(slot_rows_res, "data", None) or [])
    }

    chunks = _load_recent_news_chunks(sb_client)
    if not chunks:
        logger.warning("No recent newsletter chunks available for swarm daily run; skipping.")
        return []

    historical_context = retrieve_top_memories(limit=5) or ""
    trending_concepts = get_top_trending_concepts(limit=5) or ""
    rag_context = "\n\n".join(part for part in (historical_context, trending_concepts) if part)

    market_data = MarketDataManager()
    macro_context = await get_global_macro_context(market_data)

    from core.llm.analysis import _extract_tickers_from_chunks

    tickers = list(_extract_tickers_from_chunks(chunks, []))
    quotes = await market_data.get_quotes(tickers) if tickers else {}
    price_map = {t: q.price for t, q in quotes.items() if q and q.exists and q.price > 0}

    mkt_lines = ["=== VERIFIED MARKET DATA ==="]
    for t in sorted(price_map):
        q = quotes[t]
        mkt_lines.append(f"  {t:<6} ${q.price:.2f}  Market Cap: ${q.market_cap / 1e9:.2f}B  Status: VALID")
    mkt_lines.append("GROUND RULES: Trades execute at market price at settlement. Do NOT produce price fields.")
    market_data_block = "\n".join(mkt_lines)

    day_info = get_current_day_info()
    session_date = datetime.now(EASTERN_TZ).date().isoformat()
    sem = asyncio.Semaphore(max(1, max_concurrency))

    async def _bounded(slot: SwarmSlotSpec) -> dict[str, Any]:
        async with sem:
            return await _run_single_slot(
                slot,
                sb_client=sb_client,
                chunks=chunks,
                rag_context=rag_context,
                macro_context=macro_context,
                market_data_block=market_data_block,
                price_map=price_map,
                market_data=market_data,
                day_info=day_info,
                session_date=session_date,
                epoch_number=epoch_by_owner.get(slot.owner_id, 1),
                dry_run=dry_run,
            )

    results = await asyncio.gather(*(_bounded(slot) for slot in slots))
    logger.info(
        "Swarm daily run complete: %d/%d slots ok/flat",
        sum(1 for r in results if r["status"] in ("ok", "flat")),
        len(results),
    )
    return list(results)
