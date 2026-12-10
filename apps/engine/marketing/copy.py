"""Deterministic, DB-grounded copy renderer and anti-slop validator for X drafts."""

from __future__ import annotations

import re
from dataclasses import dataclass

from marketing.queries import (
    ARENA_TICKERS,
    LeaderboardRow,
    PostcloseSnapshot,
    PredictionRow,
    PremarketSnapshot,
    WeeklySnapshot,
)

MAX_TWEET_LEN = 280
URL_PATTERN = re.compile(
    r"(?:https?://|www\.|\b[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\."
    r"(?:com|org|net|io|dev|ai|co|uk|app|xyz|gg|me|tv|finance|trade|capital|edu|gov)\b)",
    re.IGNORECASE,
)
FORBIDDEN_DASHES = ("\u2014", "\u2013")
ASCII_SAFE_REPLACEMENTS = (
    ("\u2014", ", "),
    ("\u2013", "-"),
    ("\u2018", "'"),
    ("\u2019", "'"),
    ("\u201c", '"'),
    ("\u201d", '"'),
    ("\u2026", "..."),
)


@dataclass(frozen=True)
class CardRow:
    left: str
    middle: str
    right: str
    tone: str = "neutral"  # "up" | "down" | "accent" | "neutral"


@dataclass(frozen=True)
class RenderedPost:
    event_type: str
    as_of_date: str
    title: str
    subtitle: str
    timestamp_label: str
    tweet_text: str
    rows: tuple[CardRow, ...]
    callout: str | None = None
    footer_left: str = "PAPER BENCHMARK | NOT FINANCIAL ADVICE"
    footer_right: str = "benchify.dev"


def clean_ascii(text: str) -> str:
    """Normalize typography to plain ASCII with no dashes, curly quotes, or emojis."""
    cleaned = text
    for bad, good in ASCII_SAFE_REPLACEMENTS:
        cleaned = cleaned.replace(bad, good)
    return "".join(ch for ch in cleaned if ch == "\n" or (32 <= ord(ch) <= 126)).strip()


def validate_tweet_text(text: str) -> str:
    """Enforce hard copy invariants: <= 280 chars, URL-free, plain ASCII, no dashes."""
    if not text or not text.strip():
        raise ValueError("Tweet text is empty.")
    if len(text) > MAX_TWEET_LEN:
        raise ValueError(f"Tweet exceeds {MAX_TWEET_LEN} chars ({len(text)}).")
    if URL_PATTERN.search(text):
        raise ValueError("Automated tweet text must not contain a URL or domain.")
    if any(ch in text for ch in FORBIDDEN_DASHES):
        raise ValueError("Tweet text contains forbidden em/en dash.")
    if any(ord(ch) > 126 or (ord(ch) < 32 and ch != "\n") for ch in text):
        raise ValueError("Tweet text must be plain ASCII (no emojis or curly quotes).")
    return text


def _short_model(name: str) -> str:
    trimmed = clean_ascii(name).replace("sys-", "")
    return trimmed[:22] if len(trimmed) > 22 else trimmed


def _fit_tweet(lines: list[str]) -> str:
    text = clean_ascii("\n".join(line for line in lines if line))
    if len(text) <= MAX_TWEET_LEN:
        return validate_tweet_text(text)
    trimmed = text[: MAX_TWEET_LEN - 3].rstrip() + "..."
    return validate_tweet_text(trimmed)


def _realized_pct(row: PredictionRow) -> float | None:
    if row.open_price is None or row.close_price is None or row.open_price <= 0:
        return None
    return ((row.close_price - row.open_price) / row.open_price) * 100.0


def render_premarket(snapshot: PremarketSnapshot) -> RenderedPost | None:
    """Render pre-market SPY/TLT arena split locked before 09:15 ET."""
    if not snapshot.rows:
        return None

    by_ticker: dict[str, list[PredictionRow]] = {}
    for row in snapshot.rows:
        by_ticker.setdefault(row.ticker, []).append(row)

    summary_lines: list[str] = [f"Pre-market calls locked 09:15 ET ({snapshot.target_date}):"]
    card_rows: list[CardRow] = []

    for ticker in ARENA_TICKERS:
        rows = by_ticker.get(ticker, [])
        if not rows:
            continue
        ups = sum(1 for r in rows if r.predicted_direction == "UP")
        downs = sum(1 for r in rows if r.predicted_direction == "DOWN")
        top = max(rows, key=lambda r: r.confidence)
        summary_lines.append(
            f"{ticker}: {ups} UP / {downs} DOWN (top conviction: {_short_model(top.model_name)} "
            f"{top.predicted_direction} {top.confidence:.0f}%)"
        )
        for r in rows:
            tone = "up" if r.predicted_direction == "UP" else "down" if r.predicted_direction == "DOWN" else "neutral"
            card_rows.append(
                CardRow(
                    left=f"{ticker}  {_short_model(r.model_name)}",
                    middle=r.predicted_direction,
                    right=f"{r.confidence:.0f}% conf",
                    tone=tone,
                )
            )

    if not card_rows:
        return None

    summary_lines.append("Zero-lookahead inputs logged before the bell. Close scorecard at 16:15 ET.")
    tweet = _fit_tweet(summary_lines)
    return RenderedPost(
        event_type="daily_premarket",
        as_of_date=snapshot.target_date,
        title="PRE-MARKET ARENA CALLS",
        subtitle=f"{snapshot.target_date} | ZERO-LOOKAHEAD SNAPSHOT",
        timestamp_label="09:15 ET LOCK",
        tweet_text=tweet,
        rows=tuple(card_rows[:8]),
        callout="All prompts and tool traces locked before market open.",
    )


def render_postclose(snapshot: PostcloseSnapshot) -> RenderedPost | None:
    """Render post-close realized move, hits/misses, and postmortem root cause."""
    evaluated = [r for r in snapshot.rows if _realized_pct(r) is not None and r.actual_direction]
    if not evaluated:
        return None

    by_ticker: dict[str, list[PredictionRow]] = {}
    for row in evaluated:
        by_ticker.setdefault(row.ticker, []).append(row)

    lines: list[str] = [f"Close scorecard ({snapshot.target_date}, 16:00 ET):"]
    card_rows: list[CardRow] = []
    categories: list[str] = []
    lessons: list[str] = []

    for ticker in ARENA_TICKERS:
        rows = by_ticker.get(ticker, [])
        if not rows:
            continue
        move = _realized_pct(rows[0])
        if move is None:
            continue
        scored = [r for r in rows if r.is_correct is not None]
        hits = sum(1 for r in scored if r.is_correct)
        lines.append(f"{ticker} {move:+.2f}% ({rows[0].actual_direction}): {hits}/{len(scored)} models right")

        for r in rows:
            if r.postmortem_category and r.postmortem_category not in categories:
                categories.append(clean_ascii(r.postmortem_category))
            if r.postmortem_lesson and r.postmortem_lesson not in lessons:
                lessons.append(clean_ascii(r.postmortem_lesson))
            outcome = "HIT" if r.is_correct else "MISS" if r.is_correct is False else "HOLD"
            tone = "up" if r.is_correct else "down" if r.is_correct is False else "neutral"
            card_rows.append(
                CardRow(
                    left=f"{ticker}  {_short_model(r.model_name)}",
                    middle=f"{r.predicted_direction} ({r.confidence:.0f}%)",
                    right=f"{outcome} {move:+.2f}%",
                    tone=tone,
                )
            )

    if not card_rows:
        return None

    callout: str | None = None
    if categories:
        cat = categories[0]
        lines.append(f"Postmortem root cause: {cat}.")
        callout = f"{cat}: {lessons[0][:95]}" if lessons else f"Root cause: {cat}"
    else:
        lines.append("Misses and full traces stay on the ledger.")

    tweet = _fit_tweet(lines)
    return RenderedPost(
        event_type="daily_postclose",
        as_of_date=snapshot.target_date,
        title="POST-CLOSE RECEIPT",
        subtitle=f"{snapshot.target_date} | REALIZED SESSION OUTCOME",
        timestamp_label="16:00 ET CLOSE",
        tweet_text=tweet,
        rows=tuple(card_rows[:8]),
        callout=callout,
    )


def _format_lb_row(row: LeaderboardRow) -> CardRow:
    tone = "up" if row.return_pct > 0 else "down" if row.return_pct < 0 else "neutral"
    rank_label = f"#{row.rank}" if row.rank is not None else "-"
    win = f"{row.win_rate:.0f}% win" if row.win_rate is not None else f"{row.total_trades} trades"
    return CardRow(
        left=f"{rank_label} {_short_model(row.display_name)}",
        middle=win,
        right=f"{row.return_pct:+.2f}%",
        tone=tone,
    )


def render_weekly(snapshot: WeeklySnapshot) -> RenderedPost | None:
    """Render 30-day active leaderboard movers vs SPY plus latest autoresearch diff."""
    llm_and_bots = [r for r in snapshot.leaderboard if r.entity_type != "system"]
    ranked = llm_and_bots or list(snapshot.leaderboard)
    if not ranked:
        return None

    leader = ranked[0]
    laggard = ranked[-1] if len(ranked) > 1 else None
    spy_note = f" vs SPY {snapshot.spy_return_pct:+.2f}%" if snapshot.spy_return_pct is not None else ""

    lines: list[str] = [f"{snapshot.window_days}d active leaderboard ({snapshot.as_of_date}){spy_note}:"]
    lines.append(f"Top: {_short_model(leader.display_name)} {leader.return_pct:+.2f}% ({leader.total_trades} trades)")
    if laggard is not None and laggard.model_name != leader.model_name:
        lines.append(
            f"Lagging: {_short_model(laggard.display_name)} {laggard.return_pct:+.2f}% ({laggard.total_trades} trades)"
        )

    callout: str | None = None
    if snapshot.latest_experiment is not None:
        exp = snapshot.latest_experiment
        tag = clean_ascii(exp.variant_tag)
        status = clean_ascii(exp.status).lower()
        lines.append(f"Autoresearch {tag} ({status}).")
        desc = clean_ascii(exp.change_description or "")[:85]
        callout = f"Autoresearch {tag} [{status.upper()}]: {desc}" if desc else f"Autoresearch {tag} [{status.upper()}]"

    display_rows: list[CardRow] = [_format_lb_row(r) for r in ranked[:5]]
    if laggard is not None and laggard not in ranked[:5]:
        display_rows.append(_format_lb_row(laggard))

    tweet = _fit_tweet(lines)
    return RenderedPost(
        event_type="weekly_digest",
        as_of_date=snapshot.as_of_date,
        title=f"{snapshot.window_days}D LEADERBOARD + AUTORESEARCH",
        subtitle=f"AS OF {snapshot.as_of_date} | ACTIVE BOOKS ONLY",
        timestamp_label=f"SPY {snapshot.spy_return_pct:+.2f}%"
        if snapshot.spy_return_pct is not None
        else "WEEKLY DIFF",
        tweet_text=tweet,
        rows=tuple(display_rows[:6]),
        callout=callout,
    )
