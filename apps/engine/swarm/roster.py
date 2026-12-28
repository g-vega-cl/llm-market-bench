"""Phase 1 Auto-Go Research Swarm roster, state enums, prompt composer, and DB sync."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any

from autoresearch.prompt_blocks import AVAILABLE_PROMPT_BLOCKS, render_prompt_blocks
from core.config import logger
from core.llm.prompts import (
    SYSTEM_PROMPT_CONSTRAINTS_FOOTER,
    SYSTEM_PROMPT_CONSTRAINTS_HEADER,
    split_prompt,
)
from swarm.roster_phase2 import SWARM_SECTOR_ETFS, build_phase_2_roster

SWARM_COHORT = "swarm"
SWARM_OWNER_PREFIX = "swarm-"
STAGGER_BATCH_COUNT = 4
CHARTER_HEADER = "\n=== SWARM MANDATE CHARTER (FROZEN) ===\n"
CHARTER_FOOTER = "\n=== END SWARM MANDATE CHARTER ===\n\n"
SWARM_LIVE_HEADER = (
    "You are an autonomous 5-minute intraday paper trader operating inside an isolated research swarm.\n"
    "Respond ONLY with valid JSON: "
    '{"action": "BUY"|"SELL"|"SHORT"|"COVER"|"HOLD", "conviction": 0-100, "thought": "concise rationale"}.\n'
)
SWARM_PREDICTOR_HEADER = (
    "You are an autonomous quantitative market forecaster operating inside an isolated research swarm.\n"
    "Obey the frozen mandate charter below and return strictly structured output matching the schema.\n"
)


class SwarmLane(StrEnum):
    DAILY_PORTFOLIO = "daily_portfolio"
    DAILY_SPY = "daily_spy"
    DAILY_TLT = "daily_tlt"
    DAILY_PICKS = "daily_picks"
    WEEKLY_SECTOR = "weekly_sector"
    LIVE_SPY = "live_spy"
    LIVE_BTC = "live_btc"


class SwarmRole(StrEnum):
    MIRROR = "mirror"
    EXPLORATORY = "exploratory"


class SwarmLifecycleState(StrEnum):
    ACTIVE = "active"
    FROZEN_SURVIVOR = "frozen_survivor"
    CULLED = "culled"
    GRADUATE_CANDIDATE = "graduate_candidate"


@dataclass(frozen=True)
class SwarmSlotSpec:
    """Immutable definition of a single Phase 1 swarm slot."""

    owner_id: str
    display_name: str
    lane: SwarmLane
    role: SwarmRole
    archetype: str
    charter: str
    stagger_batch: int = 0
    mirrored_target: str | None = None
    mirrored_track_id: str | None = None
    seed_blocks: tuple[str, ...] = ()
    seed_strategy: str = ""


PHASE_1_ROSTER: tuple[SwarmSlotSpec, ...] = (
    # --- 6 Mirror Controls (never culled, synced to public LLM portfolio tracks + 1 frozen baseline) ---
    SwarmSlotSpec(
        owner_id="swarm-mirror-gpt-luna",
        display_name="Mirror: GPT-Luna Track",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.MIRROR,
        archetype="mirror_control",
        charter="Control mirror running the active track_openai prompt via auto-go.",
        stagger_batch=0,
        mirrored_target="gpt-luna",
        mirrored_track_id="track_openai",
    ),
    SwarmSlotSpec(
        owner_id="swarm-mirror-claude-haiku",
        display_name="Mirror: Claude Haiku Track",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.MIRROR,
        archetype="mirror_control",
        charter="Control mirror running the active track_claude prompt via auto-go.",
        stagger_batch=0,
        mirrored_target="claude-haiku",
        mirrored_track_id="track_claude",
    ),
    SwarmSlotSpec(
        owner_id="swarm-mirror-deepseek-flash",
        display_name="Mirror: DeepSeek Flash Track",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.MIRROR,
        archetype="mirror_control",
        charter="Second control mirror running the active track_claude prompt via auto-go to gauge sampling variance.",
        stagger_batch=1,
        mirrored_target="deepseek-flash",
        mirrored_track_id="track_claude",
    ),
    SwarmSlotSpec(
        owner_id="swarm-mirror-gemini-flash-lite",
        display_name="Mirror: Gemini Flash Lite Track",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.MIRROR,
        archetype="mirror_control",
        charter="Control mirror running the active track_default prompt via auto-go.",
        stagger_batch=2,
        mirrored_target="gemini-flash-lite",
        mirrored_track_id="track_default",
    ),
    SwarmSlotSpec(
        owner_id="swarm-mirror-minimax-flash",
        display_name="Mirror: MiniMax Flash Track",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.MIRROR,
        archetype="mirror_control",
        charter="Second control mirror running the active track_default prompt via auto-go to gauge sampling variance.",
        stagger_batch=3,
        mirrored_target="minimax-flash",
        mirrored_track_id="track_default",
    ),
    SwarmSlotSpec(
        owner_id="swarm-mirror-baseline",
        display_name="Mirror: Frozen Baseline",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.MIRROR,
        archetype="frozen_baseline",
        charter="Unmutated control running the hardcoded baseline CORE_ANALYSIS_SYSTEM_PROMPT via auto-go.",
        stagger_batch=0,
        mirrored_target="baseline",
        mirrored_track_id=None,
    ),
    # --- 12 Exploratory Archetypes (3 per staggered Sunday batch 0..3) ---
    SwarmSlotSpec(
        owner_id="swarm-exp-momentum",
        display_name="Momentum Trend",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.EXPLORATORY,
        archetype="momentum_trend",
        charter="Ride confirmed multi-week relative strength leaders and let winners run while cutting broken trends fast.",
        stagger_batch=0,
        seed_blocks=("let_winners_run", "cut_losers_fast", "ticker_news_verification"),
        seed_strategy=(
            "Prioritize equities demonstrating persistent positive multi-week price momentum corroborated by fresh "
            "fundamental or sector catalysts. Scale into confirmed winners; exit rapidly if trend breaks."
        ),
    ),
    SwarmSlotSpec(
        owner_id="swarm-exp-mean-reversion",
        display_name="Oversold Mean Reversion",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.EXPLORATORY,
        archetype="oversold_mean_reversion",
        charter="Buy statistically oversold quality equities after non-structural pullbacks and exit into reversion rallies.",
        stagger_batch=0,
        seed_blocks=("overreaction_mean_reversion", "disconfirming_evidence_gate", "cut_losers_fast"),
        seed_strategy=(
            "Target sharp 1-to-5 day selloffs where fundamentals remain intact and valuation support is clear. "
            "Reject structural impairment; take profits once price mean-reverts toward recent range."
        ),
    ),
    SwarmSlotSpec(
        owner_id="swarm-exp-pead-drift",
        display_name="PEAD / Earnings Drift",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.EXPLORATORY,
        archetype="pead_earnings_drift",
        charter="Capture post-earnings continuation driven by high-SUE beats, clean accruals, and upward guidance revisions.",
        stagger_batch=0,
        seed_blocks=("let_winners_run", "ticker_news_verification", "catalyst_expiry_timer"),
        seed_strategy=(
            "Focus on companies reporting clean revenue and EPS beats with raised guidance and no parabolic pre-print "
            "exhaustion. Hold through multi-week institutional re-rating while guidance thesis holds."
        ),
    ),
    SwarmSlotSpec(
        owner_id="swarm-exp-macro-etf",
        display_name="Macro / Rates ETF Rotation",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.EXPLORATORY,
        archetype="macro_etf_rotation",
        charter="Allocate primarily via liquid index, sector, rate, and commodity ETFs aligned with yield-curve and macro regimes.",
        stagger_batch=1,
        seed_blocks=("macro_regime_routing", "market_regime_classification", "forward_calendar_scenario_anticipation"),
        seed_strategy=(
            "Express macro conviction through liquid ETFs (SPY, QQQ, IWM, TLT, GLD, XLE, XLF, XLK, XLU, XLP, XLV, country ETFs). "
            "Align duration and cyclicality with Treasury yield curve shifts and scheduled macro prints."
        ),
    ),
    SwarmSlotSpec(
        owner_id="swarm-exp-options-vol",
        display_name="Options Vol / Skew",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.EXPLORATORY,
        archetype="options_vol_skew",
        charter="Anchor entries and exits on options implied-move cones, IV-vs-RV richness, and put/call skew dislocations.",
        stagger_batch=1,
        seed_blocks=("options_vol_discipline", "iv_hist_iv_ratio_coiled_springs", "option_pin_gamma_levels"),
        seed_strategy=(
            "Inspect options sentiment, put/call ratios, and implied-vs-realized volatility before every trade. "
            "Avoid chasing extended breakouts when IV is rich; target coiled setups and extreme sentiment dislocations."
        ),
    ),
    SwarmSlotSpec(
        owner_id="swarm-exp-smart-money",
        display_name="Insider / Congress / Whale Flow",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.EXPLORATORY,
        archetype="smart_money_flow",
        charter="Follow corroborated Form 4 insider clusters, 13F/13D whale filings, and STOCK Act disclosures.",
        stagger_batch=1,
        seed_blocks=("sovereign_fiscal_and_capex_alignment", "disconfirming_evidence_gate", "five_whys_causal"),
        seed_strategy=(
            "Query insider trades, whale holdings, and congress disclosures to identify asymmetric alignment between "
            "informed buyers, government capex/policy tailwinds, and underappreciated equities."
        ),
    ),
    SwarmSlotSpec(
        owner_id="swarm-exp-concentrated",
        display_name="High-Conviction Concentrated",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.EXPLORATORY,
        archetype="high_conviction_concentrated",
        charter="Hold only 2 to 3 highest-conviction asymmetric ideas at a time and stay in cash when conviction is low.",
        stagger_batch=2,
        seed_blocks=("dialectical_thesis_deliberation", "let_winners_run", "regime_gated_confidence_calibration"),
        seed_strategy=(
            "Maintain a strict 2-to-3 position ceiling. Demand multi-source confirmation and a falsifiable counter-thesis "
            "before deploying capital; default to cash on mediocre setups."
        ),
    ),
    SwarmSlotSpec(
        owner_id="swarm-exp-quality-lowvol",
        display_name="Low-Vol Quality Compounders",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.EXPLORATORY,
        archetype="quality_lowvol_compounders",
        charter="Favor durable free-cash-flow compounders with clean balance sheets and low drawdown sensitivity.",
        stagger_batch=2,
        seed_blocks=("multibagger_entry_and_affordable_growth", "mece_risk_partition", "disconfirming_evidence_gate"),
        seed_strategy=(
            "Audit fundamental quality, FCF yield, balance-sheet resilience, and affordable valuation before buying. "
            "Avoid speculative hype spikes and minimize unnecessary portfolio turnover."
        ),
    ),
    SwarmSlotSpec(
        owner_id="swarm-exp-uncrowded",
        display_name="Contrarian Secondary Effects",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.EXPLORATORY,
        archetype="contrarian_secondary_effects",
        charter="Hunt second-order, under-the-radar beneficiaries of macro/policy shifts while avoiding crowded consensus trades.",
        stagger_batch=2,
        seed_blocks=("five_whys_causal", "historical_analog_benchmarking", "anti_pessimism_prior_conditioning"),
        seed_strategy=(
            "Trace the second- and third-order supply-chain or policy chain of events behind headlines. "
            "Skip already-crowded front-page winners and target neglected adjacent beneficiaries."
        ),
    ),
    SwarmSlotSpec(
        owner_id="swarm-exp-catalyst-swing",
        display_name="Catalyst-Expiry Swing",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.EXPLORATORY,
        archetype="catalyst_expiry_swing",
        charter="Trade event-driven catalysts with strict 48h to 5d time stops, rotating immediately out of stagnant positions.",
        stagger_batch=3,
        seed_blocks=("catalyst_expiry_timer", "catalyst_radar_discipline", "cut_losers_fast"),
        seed_strategy=(
            "Enter only around identifiable near-term catalysts with clear digestion timelines. "
            "Enforce disciplined time stops if price fails to respond within 2 to 5 sessions."
        ),
    ),
    SwarmSlotSpec(
        owner_id="swarm-exp-sector-pairs",
        display_name="Sector-Relative Rotation",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.EXPLORATORY,
        archetype="sector_relative_rotation",
        charter="Concentrate on leading GICS sectors backed by breadth/correlation strength and exit lagging sectors swiftly.",
        stagger_batch=3,
        seed_blocks=("market_regime_classification", "macro_regime_routing", "let_winners_run"),
        seed_strategy=(
            "Combine market breadth barometer and uncorrelated asset checks to tilt capital into the strongest "
            "outperforming GICS sectors and rotate out of laggards before drawdowns compound."
        ),
    ),
    SwarmSlotSpec(
        owner_id="swarm-exp-defensive-cash",
        display_name="Drawdown-First Defensive",
        lane=SwarmLane.DAILY_PORTFOLIO,
        role=SwarmRole.EXPLORATORY,
        archetype="drawdown_first_defensive",
        charter="Prioritize capital preservation, high cash buffers in hostile regimes, and asymmetric risk-reward entries.",
        stagger_batch=3,
        seed_blocks=("cut_losers_fast", "shadow_banking_liquidity_plumbing", "regime_gated_confidence_calibration"),
        seed_strategy=(
            "Treat capital preservation as the primary objective. Hold defensive equities, gold/Treasuries, or cash "
            "when liquidity stress or breadth deterioration appears; deploy risk selectively on high-asymmetry setups."
        ),
    ),
)

PHASE_2_ROSTER: tuple[SwarmSlotSpec, ...] = build_phase_2_roster(SwarmSlotSpec, SwarmLane, SwarmRole)
ALL_SWARM_ROSTER: tuple[SwarmSlotSpec, ...] = PHASE_1_ROSTER + PHASE_2_ROSTER

LIVE_SWARM_LANES = frozenset({SwarmLane.LIVE_SPY, SwarmLane.LIVE_BTC})
PREDICTOR_SWARM_LANES = frozenset(
    {SwarmLane.DAILY_SPY, SwarmLane.DAILY_TLT, SwarmLane.DAILY_PICKS, SwarmLane.WEEKLY_SECTOR}
)

_ROSTER_BY_OWNER: dict[str, SwarmSlotSpec] = {slot.owner_id: slot for slot in ALL_SWARM_ROSTER}


def get_roster_for_lanes(lanes: frozenset[SwarmLane] | set[SwarmLane]) -> tuple[SwarmSlotSpec, ...]:
    """Return all static swarm slots matching any lane in `lanes`."""
    return tuple(s for s in ALL_SWARM_ROSTER if s.lane in lanes)


def is_swarm_owner(owner_id: str | None) -> bool:
    """Return True if an owner_id belongs to the Auto-Go Research Swarm namespace."""
    return str(owner_id or "").strip().lower().startswith(SWARM_OWNER_PREFIX)


def get_slot_spec(owner_id: str) -> SwarmSlotSpec | None:
    """Return the static SwarmSlotSpec for an owner_id, or None."""
    return _ROSTER_BY_OWNER.get(str(owner_id or "").strip())


def active_stagger_batch(as_of: date | None = None) -> int:
    """Map a calendar date deterministically onto stagger batch 0..3 using ISO week number."""
    target = as_of or datetime.now(UTC).date()
    return (target.isocalendar().week - 1) % STAGGER_BATCH_COUNT


def validate_roster_invariants() -> None:
    """Verify static roster integrity (30 slots: 18 Phase 1 + 12 Phase 2 across 4 batches)."""
    owners = [s.owner_id for s in ALL_SWARM_ROSTER]
    if len(owners) != len(set(owners)):
        raise ValueError("Duplicate owner_id in ALL_SWARM_ROSTER")
    for slot in ALL_SWARM_ROSTER:
        if not is_swarm_owner(slot.owner_id):
            raise ValueError(f"Swarm slot {slot.owner_id} must start with '{SWARM_OWNER_PREFIX}'")
        if not (0 <= slot.stagger_batch < STAGGER_BATCH_COUNT):
            raise ValueError(f"Invalid stagger_batch {slot.stagger_batch} for {slot.owner_id}")
        for blk in slot.seed_blocks:
            if blk not in AVAILABLE_PROMPT_BLOCKS:
                raise ValueError(f"Unknown seed prompt block '{blk}' on {slot.owner_id}")


def compose_lane_prompt(
    slot: SwarmSlotSpec,
    mutable_strategy: str,
    selected_blocks: list[str] | tuple[str, ...] | None = None,
) -> str:
    """Compose a lane-appropriate system prompt keeping frozen constraints and charter intact."""
    if slot.lane == SwarmLane.DAILY_PORTFOLIO:
        return compose_swarm_prompt(
            charter=slot.charter,
            mutable_strategy=mutable_strategy,
            selected_blocks=selected_blocks,
        )
    header = SWARM_LIVE_HEADER if slot.lane in LIVE_SWARM_LANES else SWARM_PREDICTOR_HEADER
    blocks_text = render_prompt_blocks(list(selected_blocks) if selected_blocks else None)
    charter_section = f"{CHARTER_HEADER}{slot.charter.strip()}{CHARTER_FOOTER}"
    clean_body = mutable_strategy.strip()
    if slot.lane == SwarmLane.WEEKLY_SECTOR:
        etfs = ", ".join(SWARM_SECTOR_ETFS)
        clean_body = f"Allowed GICS Sector ETFs: {etfs}\n\n{clean_body}"
    return header + charter_section + blocks_text + clean_body


def compose_swarm_prompt(
    charter: str,
    mutable_strategy: str,
    selected_blocks: list[str] | tuple[str, ...] | None = None,
) -> str:
    """Compose a full swarm system prompt keeping frozen constraints and mandate charter intact."""
    _, clean_mutable, _ = split_prompt(mutable_strategy)
    if not clean_mutable.strip():
        clean_mutable = mutable_strategy.strip()
    blocks_text = render_prompt_blocks(list(selected_blocks) if selected_blocks else None)
    charter_section = f"{CHARTER_HEADER}{charter.strip()}{CHARTER_FOOTER}"
    return (
        SYSTEM_PROMPT_CONSTRAINTS_HEADER
        + charter_section
        + blocks_text
        + clean_mutable
        + "\n\n"
        + SYSTEM_PROMPT_CONSTRAINTS_FOOTER
    )


async def sync_roster_to_db(
    sb_client: Any,
    roster: tuple[SwarmSlotSpec, ...] = PHASE_1_ROSTER,
    *,
    as_of: date | None = None,
) -> dict[str, str]:
    """Ensure all swarm portfolios (`cohort='swarm'`) and `swarm_slots` rows exist idempotently.

    Returns a mapping of `owner_id -> portfolio_id`.
    """
    today = (as_of or datetime.now(UTC).date()).isoformat()
    now_iso = datetime.now(UTC).isoformat()
    portfolio_ids: dict[str, str] = {}

    for slot in roster:
        existing_p = sb_client.table("portfolios").select("id, cohort").eq("owner_id", slot.owner_id).execute()
        rows = getattr(existing_p, "data", None) or []
        if rows:
            pid = str(rows[0]["id"])
            if rows[0].get("cohort") != SWARM_COHORT:
                sb_client.table("portfolios").update({"cohort": SWARM_COHORT}).eq("id", pid).execute()
        else:
            inserted = (
                sb_client.table("portfolios")
                .insert(
                    {
                        "owner_id": slot.owner_id,
                        "cohort": SWARM_COHORT,
                        "cash_balance": 10000.00,
                        "sma": 10000.00,
                        "total_equity": 10000.00,
                        "buying_power": 10000.00,
                        "excess_liquidity": 10000.00,
                        "maintenance_margin": 0.0,
                        "realized": 10000.00,
                    }
                )
                .execute()
            )
            created_rows = getattr(inserted, "data", None) or []
            if not created_rows:
                raise RuntimeError(f"Failed to create swarm portfolio for {slot.owner_id}")
            pid = str(created_rows[0]["id"])
            logger.info("Initialized swarm portfolio %s (%s)", slot.owner_id, pid)

        portfolio_ids[slot.owner_id] = pid

        existing_slot = sb_client.table("swarm_slots").select("owner_id").eq("owner_id", slot.owner_id).execute()
        if getattr(existing_slot, "data", None):
            sb_client.table("swarm_slots").update(
                {
                    "portfolio_id": pid,
                    "display_name": slot.display_name,
                    "mirrored_target": slot.mirrored_target,
                    "mirrored_track_id": slot.mirrored_track_id,
                    "archetype": slot.archetype,
                    "charter": slot.charter,
                    "stagger_batch": slot.stagger_batch,
                    "updated_at": now_iso,
                }
            ).eq("owner_id", slot.owner_id).execute()
        else:
            sb_client.table("swarm_slots").insert(
                {
                    "owner_id": slot.owner_id,
                    "portfolio_id": pid,
                    "lane": slot.lane.value,
                    "role": slot.role.value,
                    "display_name": slot.display_name,
                    "mirrored_target": slot.mirrored_target,
                    "mirrored_track_id": slot.mirrored_track_id,
                    "archetype": slot.archetype,
                    "charter": slot.charter,
                    "stagger_batch": slot.stagger_batch,
                    "lifecycle_state": SwarmLifecycleState.ACTIVE.value,
                    "epoch_number": 1,
                    "epoch_started_at": today,
                    "cycle_started_at": today,
                    "consecutive_neg_cycles": 0,
                    "updated_at": now_iso,
                }
            ).execute()

    return portfolio_ids
