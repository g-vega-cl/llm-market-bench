"""Phase 2 Auto-Go Research Swarm roster: 2 live 5m intraday traders + 10 predictor slots."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from swarm.roster import SwarmSlotSpec

SWARM_SECTOR_ETFS: tuple[str, ...] = (
    "XLK",
    "SMH",
    "XLE",
    "XLF",
    "XLV",
    "XLY",
    "XLI",
    "XLB",
    "XLU",
    "XLRE",
    "XLC",
    "XOP",
    "XME",
    "XBI",
)


def build_phase_2_roster(
    slot_cls: type[SwarmSlotSpec],
    lane_cls: type,
    role_cls: type,
) -> tuple[SwarmSlotSpec, ...]:
    """Construct the 12 immutable Phase 2 exploratory slots (2 live 5m + 10 predictors)."""
    return (
        # --- 2 Live 5-Minute Intraday Traders (1 SPY regular-hours, 1 BTC 24/7) ---
        slot_cls(
            owner_id="swarm-live-spy-vwap",
            display_name="Live 5m: SPY VWAP Reversion",
            lane=lane_cls.LIVE_SPY,
            role=role_cls.EXPLORATORY,
            archetype="live_spy_vwap_reversion",
            charter=(
                "Trade 5-minute intraday SPY deviations around session VWAP and opening range extremes; "
                "fade overextended spikes and exit promptly into VWAP reversion."
            ),
            stagger_batch=0,
            seed_blocks=("overreaction_mean_reversion", "cut_losers_fast"),
            seed_strategy=(
                "Compare latest SPY price against VWAP, EMA-20, and RSI-14 on the rolling 1-minute tape. "
                "Buy extreme oversold washes below VWAP when downside momentum stalls; short or sell "
                "overextended upside spikes far above VWAP; default to HOLD inside tight mid-range chop."
            ),
        ),
        slot_cls(
            owner_id="swarm-live-btc-momentum",
            display_name="Live 5m: BTC Breakout Momentum",
            lane=lane_cls.LIVE_BTC,
            role=role_cls.EXPLORATORY,
            archetype="live_btc_breakout_momentum",
            charter=(
                "Trade 24/7 5-minute BTC/USD volatility breakouts aligned with EMA-20 and VWAP trend; "
                "ride directional impulses and cut immediately on trend failure."
            ),
            stagger_batch=1,
            seed_blocks=("let_winners_run", "cut_losers_fast"),
            seed_strategy=(
                "Monitor rolling 1-minute BTC/USD range expansion, VWAP alignment, EMA-20 slope, and RSI-14. "
                "Enter BUY on clean upside trend confirmation above VWAP and EMA-20, SHORT on clean breakdown "
                "below both, and flatten swiftly if price crosses back across EMA-20."
            ),
        ),
        # --- 4 Daily SPY Predictors (pre-market UP/DOWN/HOLD, open-to-close paper book) ---
        slot_cls(
            owner_id="swarm-pred-spy-macro",
            display_name="SPY Predictor: Macro & Rates",
            lane=lane_cls.DAILY_SPY,
            role=role_cls.EXPLORATORY,
            archetype="spy_macro_rates",
            charter=(
                "Forecast daily SPY open-to-close direction anchored on Treasury yield curve shifts, "
                "scheduled economic releases, and macro liquidity regimes."
            ),
            stagger_batch=0,
            seed_blocks=("macro_regime_routing", "forward_calendar_scenario_anticipation"),
            seed_strategy=(
                "Weight Treasury yield movements, scheduled macro catalysts, and Fed/liquidity tone first. "
                "Call UP when rate pressure eases into constructive breadth, DOWN when yields spike or "
                "macro prints threaten multiples, and HOLD when catalysts are two-sided."
            ),
        ),
        slot_cls(
            owner_id="swarm-pred-spy-gap",
            display_name="SPY Predictor: Gap & Technicals",
            lane=lane_cls.DAILY_SPY,
            role=role_cls.EXPLORATORY,
            archetype="spy_gap_technicals",
            charter=(
                "Forecast daily SPY direction from overnight gap behavior, multi-day trend extension, "
                "and short-horizon mean-reversion probabilities."
            ),
            stagger_batch=1,
            seed_blocks=("overreaction_mean_reversion", "market_regime_classification"),
            seed_strategy=(
                "Evaluate recent 1d/5d SPY returns, overnight futures gap magnitude, and volatility regime. "
                "Follow moderate breakouts with trend confirmation, fade exhausted multi-day extensions, "
                "and output HOLD when directional edge is weak."
            ),
        ),
        slot_cls(
            owner_id="swarm-pred-spy-options",
            display_name="SPY Predictor: Options Skew & Vol",
            lane=lane_cls.DAILY_SPY,
            role=role_cls.EXPLORATORY,
            archetype="spy_options_skew",
            charter=(
                "Forecast daily SPY direction from index put/call skew, implied-vs-realized volatility "
                "richness, and dealer gamma/pin levels."
            ),
            stagger_batch=2,
            seed_blocks=("options_vol_discipline", "option_pin_gamma_levels"),
            seed_strategy=(
                "Inspect index options sentiment, VIX term structure, and implied-move cones before calling "
                "SPY direction. Avoid chasing high-IV downside panics when skew is extreme; respect gamma pins "
                "by outputting HOLD when range compression dominates."
            ),
        ),
        slot_cls(
            owner_id="swarm-pred-spy-fade",
            display_name="SPY Predictor: Contrarian Fade",
            lane=lane_cls.DAILY_SPY,
            role=role_cls.EXPLORATORY,
            archetype="spy_contrarian_fade",
            charter=(
                "Contrarian daily SPY forecaster that fades crowded consensus narratives and extreme "
                "single-day sentiment dislocations."
            ),
            stagger_batch=3,
            seed_blocks=("disconfirming_evidence_gate", "anti_pessimism_prior_conditioning"),
            seed_strategy=(
                "Audit overnight headlines and consensus mood for one-sided panic or euphoria. Fade crowded "
                "headline overreactions when fundamental deterioration is absent; default to HOLD on balanced days."
            ),
        ),
        # --- 2 Daily TLT Bond Predictors ---
        slot_cls(
            owner_id="swarm-pred-tlt-curve",
            display_name="TLT Predictor: Yield Curve & Econ",
            lane=lane_cls.DAILY_TLT,
            role=role_cls.EXPLORATORY,
            archetype="tlt_yield_curve",
            charter=(
                "Forecast daily TLT 20+ year Treasury direction from yield curve slope, term premium shifts, "
                "and scheduled macroeconomic data releases."
            ),
            stagger_batch=0,
            seed_blocks=("macro_regime_routing", "forward_calendar_scenario_anticipation"),
            seed_strategy=(
                "Analyze 2Y/10Y/30Y Treasury yield trends and today's inflation/labor calendar. Call UP on TLT "
                "when growth softens or disinflation caps long yields, DOWN when hot data or supply steepens "
                "the long end, and HOLD when bond direction is coin-flip."
            ),
        ),
        slot_cls(
            owner_id="swarm-pred-tlt-haven",
            display_name="TLT Predictor: Safe Haven & Vol",
            lane=lane_cls.DAILY_TLT,
            role=role_cls.EXPLORATORY,
            archetype="tlt_safe_haven",
            charter=(
                "Forecast daily TLT direction from equity volatility stress, risk-off flight-to-safety flows, "
                "and macro options positioning."
            ),
            stagger_batch=2,
            seed_blocks=("options_vol_discipline", "shadow_banking_liquidity_plumbing"),
            seed_strategy=(
                "Track equity drawdown stress, credit/liquidity signals, and bond options skew. Call UP on TLT "
                "into risk-off equity de-risking when inflation shock is not driving yields higher; call DOWN "
                "into risk-on reflation or liquidity-driven bond selling."
            ),
        ),
        # --- 2 Daily 3-Up / 3-Down Stock Pickers ---
        slot_cls(
            owner_id="swarm-pred-picks-momentum",
            display_name="Stock Picker: Momentum 3U/3D",
            lane=lane_cls.DAILY_PICKS,
            role=role_cls.EXPLORATORY,
            archetype="picks_momentum_3u3d",
            charter=(
                "Select 3 long momentum/catalyst leaders and 3 short broken-trend laggards for an "
                "equal-weight 50/50 daily long/short equity basket."
            ),
            stagger_batch=1,
            seed_blocks=("let_winners_run", "ticker_news_verification"),
            seed_strategy=(
                "From today's candidate liquid equities, pick 3 UP stocks with fresh positive catalysts and "
                "relative strength, paired against 3 DOWN stocks with negative revisions or weak trend structure. "
                "Never overlap UP and DOWN tickers."
            ),
        ),
        slot_cls(
            owner_id="swarm-pred-picks-reversion",
            display_name="Stock Picker: Mean Reversion 3U/3D",
            lane=lane_cls.DAILY_PICKS,
            role=role_cls.EXPLORATORY,
            archetype="picks_reversion_3u3d",
            charter=(
                "Select 3 oversold quality bounce candidates and 3 overextended euphoria fades for an "
                "equal-weight 50/50 daily long/short equity basket."
            ),
            stagger_batch=3,
            seed_blocks=("overreaction_mean_reversion", "disconfirming_evidence_gate"),
            seed_strategy=(
                "From today's candidate liquid equities, select 3 UP bounce candidates after sharp non-structural "
                "pullbacks and 3 DOWN crowded parabolic runners primed for intraday profit-taking."
            ),
        ),
        # --- 2 Weekly Sector Predictors (Monday best/worst GICS ETF pair) ---
        slot_cls(
            owner_id="swarm-pred-sector-macro",
            display_name="Sector Predictor: Macro & Breadth",
            lane=lane_cls.WEEKLY_SECTOR,
            role=role_cls.EXPLORATORY,
            archetype="sector_macro_rotation",
            charter=(
                "Pick the strongest and weakest GICS sector ETF pair for the week using market breadth, "
                "macro regime alignment, and relative strength."
            ),
            stagger_batch=1,
            seed_blocks=("market_regime_classification", "macro_regime_routing"),
            seed_strategy=(
                "Rank the 14 liquid US sector ETFs against yield-curve direction, sector momentum, and macro "
                "newsflow. Go long the single strongest regime-aligned sector and short the weakest lagging sector."
            ),
        ),
        slot_cls(
            owner_id="swarm-pred-sector-fade",
            display_name="Sector Predictor: Contrarian Reversion",
            lane=lane_cls.WEEKLY_SECTOR,
            role=role_cls.EXPLORATORY,
            archetype="sector_contrarian_fade",
            charter=(
                "Contrarian weekly sector rotator picking an oversold lagging sector ETF long against an "
                "overextended crowded leader short."
            ),
            stagger_batch=3,
            seed_blocks=("overreaction_mean_reversion", "disconfirming_evidence_gate"),
            seed_strategy=(
                "Identify weekly overreaction dispersion across the 14 US sector ETFs. Pick an oversold quality "
                "sector with stabilizing catalysts as best_sector and an overbought crowded sector as worst_sector."
            ),
        ),
    )
