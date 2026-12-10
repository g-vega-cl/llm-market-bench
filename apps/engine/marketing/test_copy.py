"""Hermetic tests for marketing.copy grounding, formatting, and anti-slop guards."""

from __future__ import annotations

import pytest

from marketing.copy import (
    render_postclose,
    render_premarket,
    render_weekly,
    validate_tweet_text,
)
from marketing.queries import (
    ExperimentRow,
    LeaderboardRow,
    PostcloseSnapshot,
    PredictionRow,
    PremarketSnapshot,
    WeeklySnapshot,
)


def _pred(**overrides: object) -> PredictionRow:
    base: dict[str, object] = {
        "ticker": "SPY",
        "target_date": "2026-12-10",
        "model_name": "deepseek-flash",
        "predicted_direction": "UP",
        "confidence": 72.0,
        "expected_return_pct": 0.4,
        "open_price": None,
        "close_price": None,
        "actual_direction": None,
        "is_correct": None,
        "status": "pending",
        "postmortem_category": None,
        "postmortem_lesson": None,
    }
    base.update(overrides)
    return PredictionRow(**base)  # type: ignore[arg-type]


def test_validate_tweet_text_rejects_urls_dashes_emojis_and_overflow() -> None:
    validate_tweet_text("SPY pre-market (09:15 ET): 3 UP, 1 DOWN. Full trace in card.")

    with pytest.raises(ValueError, match="URL"):
        validate_tweet_text("Check https://benchify.dev for receipts.")

    with pytest.raises(ValueError, match="URL"):
        validate_tweet_text("See benchify.dev now.")

    for bare_domain in ("alpha.io", "trade.com", "t.co/xyz", "x.ai"):
        with pytest.raises(ValueError, match="URL"):
            validate_tweet_text(f"Top mover {bare_domain} gained +4.00%.")

    with pytest.raises(ValueError, match="dash"):
        validate_tweet_text("SPY moved — models split.")

    with pytest.raises(ValueError, match="ASCII"):
        validate_tweet_text("SPY up 🚀 today.")

    with pytest.raises(ValueError, match="280"):
        validate_tweet_text("a" * 281)


def test_render_premarket_fails_closed_when_empty() -> None:
    assert render_premarket(PremarketSnapshot("2026-12-10", ())) is None


def test_render_premarket_produces_grounded_url_free_copy() -> None:
    snap = PremarketSnapshot(
        target_date="2026-12-10",
        rows=(
            _pred(ticker="SPY", model_name="deepseek-flash", predicted_direction="UP", confidence=74.0),
            _pred(ticker="SPY", model_name="gpt-6-luna", predicted_direction="DOWN", confidence=68.0),
            _pred(ticker="SPY", model_name="minimax-m3.1-flash", predicted_direction="UP", confidence=61.0),
            _pred(ticker="TLT", model_name="deepseek-flash", predicted_direction="DOWN", confidence=65.0),
            _pred(ticker="TLT", model_name="gpt-6-luna", predicted_direction="DOWN", confidence=70.0),
        ),
    )

    post = render_premarket(snap)
    assert post is not None
    validate_tweet_text(post.tweet_text)
    assert "2026-12-10" in post.tweet_text
    assert "09:15 ET" in post.tweet_text
    assert "SPY" in post.tweet_text
    assert "2 UP / 1 DOWN" in post.tweet_text
    assert "TLT" in post.tweet_text
    assert "0 UP / 2 DOWN" in post.tweet_text
    assert len(post.rows) == 5


def test_render_postclose_fails_closed_without_evaluated_prices() -> None:
    snap = PostcloseSnapshot("2026-12-10", (_pred(status="evaluated", open_price=None, close_price=None),))
    assert render_postclose(snap) is None


def test_render_postclose_shows_misses_realized_move_and_postmortem() -> None:
    snap = PostcloseSnapshot(
        target_date="2026-12-10",
        rows=(
            _pred(
                ticker="SPY",
                model_name="deepseek-flash",
                predicted_direction="UP",
                confidence=74.0,
                open_price=600.0,
                close_price=594.0,
                actual_direction="DOWN",
                is_correct=False,
                status="evaluated",
                postmortem_category="CATALYST_INVERSION",
                postmortem_lesson="Hot CPI reversed pre-market futures.",
            ),
            _pred(
                ticker="SPY",
                model_name="gpt-6-luna",
                predicted_direction="DOWN",
                confidence=68.0,
                open_price=600.0,
                close_price=594.0,
                actual_direction="DOWN",
                is_correct=True,
                status="evaluated",
            ),
            _pred(
                ticker="TLT",
                model_name="gpt-6-luna",
                predicted_direction="DOWN",
                confidence=70.0,
                open_price=90.0,
                close_price=89.1,
                actual_direction="DOWN",
                is_correct=True,
                status="evaluated",
            ),
        ),
    )

    post = render_postclose(snap)
    assert post is not None
    validate_tweet_text(post.tweet_text)
    assert "-1.00%" in post.tweet_text
    assert "1/2" in post.tweet_text
    assert "CATALYST_INVERSION" in post.tweet_text
    assert post.callout is not None
    assert "CPI" in post.callout


def test_render_weekly_shows_leader_laggard_and_experiment() -> None:
    snap = WeeklySnapshot(
        as_of_date="2026-12-10",
        window_days=30,
        leaderboard=(
            LeaderboardRow("gpt-6-luna", "GPT-6 Luna", "llm", 4.25, 62.5, 16, True, 1),
            LeaderboardRow("deepseek-flash", "DeepSeek Flash", "llm", 1.80, 54.0, 12, True, 2),
            LeaderboardRow("minimax-m3.1", "MiniMax M3.1", "llm", -2.40, 41.0, 14, True, 3),
        ),
        spy_return_pct=1.10,
        latest_experiment=ExperimentRow(
            variant_tag="v2026-w50-inc",
            prompt_name="CORE_ANALYSIS_SYSTEM_PROMPT",
            status="kept",
            change_description="Tightened IV/HV ratio threshold before earnings.",
            week_start="2026-12-01",
            week_end="2026-12-07",
            metrics={"score_delta": 0.42},
        ),
    )

    post = render_weekly(snap)
    assert post is not None
    validate_tweet_text(post.tweet_text)
    assert "GPT-6 Luna" in post.tweet_text
    assert "+4.25%" in post.tweet_text
    assert "-2.40%" in post.tweet_text
    assert "SPY +1.10%" in post.tweet_text
    assert "v2026-w50-inc" in post.tweet_text
    assert post.callout is not None
    assert "kept" in post.callout.lower()


def test_render_weekly_fails_closed_when_no_active_rows() -> None:
    snap = WeeklySnapshot("2026-12-10", 30, (), None, None)
    assert render_weekly(snap) is None
