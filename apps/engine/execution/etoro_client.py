"""Thin HTTP client for the eToro Public API (Demo and Real environments).

Only handles HTTP transport, authentication headers, instrument resolution, and
wire-response parsing. Sizing, budgets, and ledger tracking live in etoro_mirror.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import uuid4

import httpx

from core.config import logger

ETORO_BASE_URL = "https://public-api.etoro.com/api/v1"
VALID_ETORO_MODES = frozenset({"demo", "real"})

# Verified via live GET /api/v1/market-data/search on 2026-12-24.
# Keep static fast-path limited to fixed index/inverse ETFs; single stocks resolve dynamically.
STATIC_INSTRUMENT_IDS: dict[str, int] = {
    "SPY": 3000,
    "QQQ": 3006,
    "SH": 3225,
    "PSQ": 2192,
}

# eToro order statusID values verified on Demo 2026-12-24:
# 1 = accepted/pending, 3 = filled/executed, 4 = rejected.
_ETORO_STATUS_FILLED = 3
_ETORO_STATUS_REJECTED = 4


class EtoroOrderStatus(StrEnum):
    """Canonical lifecycle states for an eToro mirror order."""

    SUBMITTING = "SUBMITTING"
    SUBMITTED = "SUBMITTED"
    FILLED = "FILLED"
    REJECTED = "REJECTED"
    SKIPPED = "SKIPPED"
    ERROR = "ERROR"


class EtoroAPIError(RuntimeError):
    """Explicit HTTP error raised for non-2xx eToro responses."""

    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        super().__init__(f"eToro HTTP {status_code}: {message}")


@dataclass(frozen=True)
class EtoroOrderResult:
    """Normalized response from eToro order submission or order status lookup."""

    order_id: int | None
    status: EtoroOrderStatus
    position_id: int | None = None
    fill_price: Decimal | None = None
    units: Decimal | None = None
    amount_usd: Decimal | None = None
    error_code: int | None = None
    error_message: str | None = None
    token: str | None = None


def _to_decimal(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    return Decimal(str(val))


class EtoroClient:
    """Synchronous HTTP client for eToro Public API v1 (demo or real mode)."""

    def __init__(
        self,
        api_key: str,
        user_key: str,
        mode: str = "demo",
        timeout: float = 20.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        clean_mode = (mode or "").strip().lower()
        if clean_mode not in VALID_ETORO_MODES:
            raise ValueError(f"Invalid eToro mode '{mode}'; expected one of {sorted(VALID_ETORO_MODES)}")
        self.mode = clean_mode
        self._api_key = (api_key or "").strip()
        self._user_key = (user_key or "").strip()
        self._owns_client = http_client is None
        self._client = http_client if http_client is not None else httpx.Client(timeout=timeout)
        self._instrument_cache: dict[str, int] = dict(STATIC_INSTRUMENT_IDS)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> EtoroClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _headers(self, request_id: str | None = None) -> dict[str, str]:
        return {
            "x-api-key": self._api_key,
            "x-user-key": self._user_key,
            "x-request-id": request_id or str(uuid4()),
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _mode_segment(self) -> str:
        return "demo/" if self.mode == "demo" else ""

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        request_id: str | None = None,
        allow_404: bool = False,
    ) -> tuple[int, Any]:
        url = f"{ETORO_BASE_URL}{path}"
        resp = self._client.request(
            method,
            url,
            headers=self._headers(request_id),
            params=params,
            json=json_body,
        )
        if allow_404 and resp.status_code == 404:
            return 404, resp.text[:240]
        if resp.status_code in (400, 401, 403, 429) or resp.status_code >= 400:
            snippet = " ".join(resp.text.split())[:240]
            raise EtoroAPIError(resp.status_code, snippet)
        try:
            return resp.status_code, resp.json()
        except Exception as exc:
            raise EtoroAPIError(resp.status_code, f"Invalid JSON response: {exc}") from exc

    def get_portfolio(self) -> dict[str, Any]:
        """Fetch account credit (free cash), open positions, and pending orders (fail-closed)."""
        path = f"/trading/info/{self._mode_segment()}portfolio"
        _, payload = self._request_json("GET", path)
        if not isinstance(payload, dict):
            raise EtoroAPIError(200, "Malformed portfolio response: expected JSON object")
        cp = payload.get("clientPortfolio", payload)
        if not isinstance(cp, dict):
            raise EtoroAPIError(200, "Malformed portfolio response: clientPortfolio is not an object")
        credit = _to_decimal(cp.get("credit"))
        if credit is None:
            raise EtoroAPIError(200, "Malformed portfolio response: missing credit")
        positions = cp.get("positions")
        if not isinstance(positions, list):
            raise EtoroAPIError(200, "Malformed portfolio response: missing or non-list positions")
        return {
            "credit": credit,
            "bonus_credit": _to_decimal(cp.get("bonusCredit")) or Decimal("0"),
            "positions": list(positions),
            "orders": list(cp.get("orders") or []),
        }

    def resolve_instrument_id(self, symbol: str) -> int | None:
        """Resolve an exact US equity/ETF symbol to its eToro instrumentID."""
        clean = (symbol or "").strip().upper()
        if not clean:
            return None
        if clean in self._instrument_cache:
            return self._instrument_cache[clean]

        _, payload = self._request_json("GET", "/market-data/search", params={"internalSymbolFull": clean})
        items = payload.get("items") or [] if isinstance(payload, dict) else []
        for item in items:
            sym = str(item.get("internalSymbolFull") or "").strip().upper()
            if sym != clean:
                continue
            if item.get("isDelisted") or not item.get("isCurrentlyTradable") or not item.get("isBuyEnabled"):
                logger.warning("[eToro] Instrument %s exists but is not buyable/tradable", clean)
                return None
            raw_id = item.get("instrumentId") or item.get("internalInstrumentId") or item.get("instrumentID")
            if raw_id is not None:
                iid = int(raw_id)
                self._instrument_cache[clean] = iid
                return iid
        logger.warning("[eToro] No exact tradable instrument found for symbol %s", clean)
        return None

    def open_long_by_amount(
        self,
        *,
        instrument_id: int,
        amount_usd: Decimal,
        request_id: str,
    ) -> EtoroOrderResult:
        """Submit a 1x unleveraged market BUY order sized by USD amount (fractional units)."""
        if amount_usd <= Decimal("0"):
            raise ValueError(f"Order amount must be positive, got {amount_usd}")
        path = f"/trading/execution/{self._mode_segment()}market-open-orders/by-amount"
        body = {
            "InstrumentID": int(instrument_id),
            "IsBuy": True,
            "Leverage": 1,
            "Amount": float(amount_usd.quantize(Decimal("0.01"))),
            "IsNoStopLoss": True,
            "IsNoTakeProfit": True,
        }
        _, payload = self._request_json("POST", path, json_body=body, request_id=request_id)
        order_obj = payload.get("orderForOpen") or {} if isinstance(payload, dict) else {}
        raw_oid = order_obj.get("orderID") or order_obj.get("orderId")
        return EtoroOrderResult(
            order_id=int(raw_oid) if raw_oid is not None else None,
            status=EtoroOrderStatus.SUBMITTED,
            amount_usd=amount_usd,
            token=str(payload.get("token") or "") or None if isinstance(payload, dict) else None,
        )

    def get_order(self, order_id: int) -> EtoroOrderResult:
        """Inspect an order's fill/rejection state; treats immediate 404 as transient SUBMITTED."""
        path = f"/trading/info/{self._mode_segment()}orders/{int(order_id)}"
        status_code, payload = self._request_json("GET", path, allow_404=True)
        if status_code == 404 or not isinstance(payload, dict):
            return EtoroOrderResult(order_id=int(order_id), status=EtoroOrderStatus.SUBMITTED)

        status_id = payload.get("statusID")
        token = str(payload.get("token") or "") or None
        if status_id == _ETORO_STATUS_REJECTED:
            return EtoroOrderResult(
                order_id=int(order_id),
                status=EtoroOrderStatus.REJECTED,
                error_code=int(payload["errorCode"]) if payload.get("errorCode") is not None else None,
                error_message=str(payload.get("errorMessage") or "Rejected by eToro")[:240],
                token=token,
            )

        if status_id == _ETORO_STATUS_FILLED:
            positions = payload.get("positions") or []
            pos = positions[0] if isinstance(positions, list) and positions else {}
            raw_pid = pos.get("positionID") or pos.get("positionId") or payload.get("positionID")
            fill_price = _to_decimal(pos.get("rate") or payload.get("rate"))
            units = _to_decimal(pos.get("units") or payload.get("units"))
            amount_usd = _to_decimal(pos.get("amount") or payload.get("amount"))
            return EtoroOrderResult(
                order_id=int(order_id),
                status=EtoroOrderStatus.FILLED,
                position_id=int(raw_pid) if raw_pid is not None else None,
                fill_price=fill_price,
                units=units,
                amount_usd=amount_usd,
                token=token,
            )

        return EtoroOrderResult(order_id=int(order_id), status=EtoroOrderStatus.SUBMITTED, token=token)

    def close_position(
        self,
        *,
        position_id: int,
        instrument_id: int,
        request_id: str,
        units_to_deduct: Decimal | None = None,
    ) -> EtoroOrderResult:
        """Close a managed eToro position (full close when units_to_deduct is None)."""
        path = f"/trading/execution/{self._mode_segment()}market-close-orders/positions/{int(position_id)}"
        body: dict[str, Any] = {"InstrumentID": int(instrument_id)}
        if units_to_deduct is not None:
            if units_to_deduct <= Decimal("0"):
                raise ValueError(f"units_to_deduct must be positive, got {units_to_deduct}")
            body["UnitsToDeduct"] = float(units_to_deduct.quantize(Decimal("0.000001")))
        _, payload = self._request_json("POST", path, json_body=body, request_id=request_id)
        close_obj = payload.get("orderForClose") or {} if isinstance(payload, dict) else {}
        raw_oid = close_obj.get("orderID") or close_obj.get("orderId")
        return EtoroOrderResult(
            order_id=int(raw_oid) if raw_oid is not None else None,
            status=EtoroOrderStatus.SUBMITTED,
            position_id=int(position_id),
            token=str(payload.get("token") or "") or None if isinstance(payload, dict) else None,
        )
