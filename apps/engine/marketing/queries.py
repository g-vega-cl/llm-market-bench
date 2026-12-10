"""Read-only PostgREST queries backing Benchify X marketing receipt drafts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import httpx

USER_AGENT = "BenchifyMarketing/1.0 (+https://benchify.dev)"
TIMEOUT = httpx.Timeout(connect=5.0, read=10.0, write=10.0, pool=5.0)
ARENA_TICKERS = ("SPY", "TLT")
PREDICTION_SELECT = (
    "ticker,target_date,model_name,predicted_direction,confidence,"
    "expected_return_pct,open_price,close_price,actual_direction,"
    "is_correct,status,postmortem_category,postmortem_lesson"
)
EXPERIMENT_SELECT = "variant_tag,prompt_name,status,change_description,week_start,week_end,metrics"
PRICE_HISTORY_SELECT = "price,fetched_at"


@dataclass(frozen=True)
class PredictionRow:
    ticker: str
    target_date: str
    model_name: str
    predicted_direction: str
    confidence: float
    expected_return_pct: float | None = None
    open_price: float | None = None
    close_price: float | None = None
    actual_direction: str | None = None
    is_correct: bool | None = None
    status: str = "pending"
    postmortem_category: str | None = None
    postmortem_lesson: str | None = None


@dataclass(frozen=True)
class LeaderboardRow:
    model_name: str
    display_name: str
    entity_type: str
    return_pct: float
    win_rate: float | None
    total_trades: int
    is_active: bool
    rank: int | None


@dataclass(frozen=True)
class ExperimentRow:
    variant_tag: str
    prompt_name: str
    status: str
    change_description: str | None
    week_start: str
    week_end: str
    metrics: dict[str, Any]


@dataclass(frozen=True)
class PremarketSnapshot:
    target_date: str
    rows: tuple[PredictionRow, ...]


@dataclass(frozen=True)
class PostcloseSnapshot:
    target_date: str
    rows: tuple[PredictionRow, ...]


@dataclass(frozen=True)
class WeeklySnapshot:
    as_of_date: str
    window_days: int
    leaderboard: tuple[LeaderboardRow, ...]
    spy_return_pct: float | None
    latest_experiment: ExperimentRow | None


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _parse_prediction(raw: dict[str, Any]) -> PredictionRow:
    return PredictionRow(
        ticker=str(raw.get("ticker") or "").upper(),
        target_date=str(raw.get("target_date") or ""),
        model_name=str(raw.get("model_name") or ""),
        predicted_direction=str(raw.get("predicted_direction") or "").upper(),
        confidence=_to_float(raw.get("confidence")) or 0.0,
        expected_return_pct=_to_float(raw.get("expected_return_pct")),
        open_price=_to_float(raw.get("open_price")),
        close_price=_to_float(raw.get("close_price")),
        actual_direction=str(raw["actual_direction"]).upper() if raw.get("actual_direction") else None,
        is_correct=raw.get("is_correct") if isinstance(raw.get("is_correct"), bool) else None,
        status=str(raw.get("status") or "pending"),
        postmortem_category=str(raw["postmortem_category"]) if raw.get("postmortem_category") else None,
        postmortem_lesson=str(raw["postmortem_lesson"]) if raw.get("postmortem_lesson") else None,
    )


def _parse_leaderboard(raw: dict[str, Any]) -> LeaderboardRow:
    rank_val = raw.get("rank")
    return LeaderboardRow(
        model_name=str(raw.get("model_name") or ""),
        display_name=str(raw.get("display_name") or raw.get("model_name") or ""),
        entity_type=str(raw.get("entity_type") or ""),
        return_pct=_to_float(raw.get("return_pct")) or 0.0,
        win_rate=_to_float(raw.get("win_rate")),
        total_trades=int(raw.get("total_trades") or 0),
        is_active=bool(raw.get("is_active")),
        rank=int(rank_val) if rank_val is not None else None,
    )


class MarketingStore:
    """Thin PostgREST reader with explicit scalar column projections."""

    def __init__(self, base_url: str, service_key: str, client: httpx.Client | None = None) -> None:
        self._base = base_url.rstrip("/")
        self._client = client or httpx.Client(timeout=TIMEOUT)
        self._headers = {
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }

    def _get(self, table: str, params: dict[str, str]) -> list[dict[str, Any]]:
        response = self._client.get(
            f"{self._base}/rest/v1/{table}",
            params=params,
            headers={**self._headers, "Prefer": "count=none"},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        payload = response.json()
        return list(payload) if isinstance(payload, list) else []

    def _rpc(self, name: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
        response = self._client.post(
            f"{self._base}/rest/v1/rpc/{name}",
            json=payload,
            headers=self._headers,
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        body = response.json()
        return list(body) if isinstance(body, list) else []

    def fetch_premarket(self, target_date: str) -> PremarketSnapshot:
        tickers = ",".join(ARENA_TICKERS)
        raw_rows = self._get(
            "daily_predictions",
            {
                "select": PREDICTION_SELECT,
                "target_date": f"eq.{target_date}",
                "ticker": f"in.({tickers})",
                "order": "ticker.asc,model_name.asc",
            },
        )
        return PremarketSnapshot(
            target_date=target_date,
            rows=tuple(_parse_prediction(r) for r in raw_rows),
        )

    def fetch_postclose(self, target_date: str) -> PostcloseSnapshot:
        tickers = ",".join(ARENA_TICKERS)
        raw_rows = self._get(
            "daily_predictions",
            {
                "select": PREDICTION_SELECT,
                "target_date": f"eq.{target_date}",
                "ticker": f"in.({tickers})",
                "status": "eq.evaluated",
                "order": "ticker.asc,model_name.asc",
            },
        )
        return PostcloseSnapshot(
            target_date=target_date,
            rows=tuple(_parse_prediction(r) for r in raw_rows),
        )

    def _fetch_spy_window_return(self, as_of_date: str, window_days: int) -> float | None:
        end_day = date.fromisoformat(as_of_date)
        start_day = end_day - timedelta(days=window_days)
        window_filter = f"(fetched_at.gte.{start_day.isoformat()}T00:00:00Z,fetched_at.lte.{as_of_date}T23:59:59Z)"
        base_params = {
            "select": PRICE_HISTORY_SELECT,
            "ticker": "eq.SPY",
            "and": window_filter,
            "limit": "1",
        }
        oldest = self._get("price_history", {**base_params, "order": "fetched_at.asc"})
        newest = self._get("price_history", {**base_params, "order": "fetched_at.desc"})
        if not oldest or not newest:
            return None
        start_ts = str(oldest[0].get("fetched_at") or "")
        end_ts = str(newest[0].get("fetched_at") or "")
        start_price = _to_float(oldest[0].get("price"))
        end_price = _to_float(newest[0].get("price"))
        if not start_ts or start_ts == end_ts or start_price is None or end_price is None or start_price <= 0:
            return None
        return ((end_price - start_price) / start_price) * 100.0

    def fetch_weekly(self, as_of_date: str, window_days: int = 30) -> WeeklySnapshot:
        raw_lb = self._rpc(
            "get_leaderboard_page",
            {
                "p_time_window_days": window_days,
                "p_category": "llm",
                "p_sort_by": "return_pct",
                "p_sort_dir": "desc",
                "p_limit": 50,
                "p_offset": 0,
            },
        )
        active = [row for row in (_parse_leaderboard(r) for r in raw_lb) if row.is_active]
        spy_ret = self._fetch_spy_window_return(as_of_date, window_days)

        raw_exp = self._get(
            "prompt_experiments",
            {
                "select": EXPERIMENT_SELECT,
                "is_backtest": "eq.false",
                "order": "created_at.desc",
                "limit": "1",
            },
        )
        latest: ExperimentRow | None = None
        if raw_exp:
            item = raw_exp[0]
            metrics = item.get("metrics") if isinstance(item.get("metrics"), dict) else {}
            latest = ExperimentRow(
                variant_tag=str(item.get("variant_tag") or ""),
                prompt_name=str(item.get("prompt_name") or ""),
                status=str(item.get("status") or ""),
                change_description=str(item["change_description"]) if item.get("change_description") else None,
                week_start=str(item.get("week_start") or ""),
                week_end=str(item.get("week_end") or ""),
                metrics=metrics,
            )

        return WeeklySnapshot(
            as_of_date=as_of_date,
            window_days=window_days,
            leaderboard=tuple(active),
            spy_return_pct=spy_ret,
            latest_experiment=latest,
        )
