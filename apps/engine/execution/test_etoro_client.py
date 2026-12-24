"""Hermetic unit tests for execution.etoro_client (zero network sockets)."""

from __future__ import annotations

import json
from decimal import Decimal

import httpx
import pytest

from execution.etoro_client import (
    STATIC_INSTRUMENT_IDS,
    EtoroAPIError,
    EtoroClient,
    EtoroOrderStatus,
)


def _make_client(handler, mode: str = "demo") -> EtoroClient:
    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(transport=transport)
    return EtoroClient(
        api_key="pub-test-key",
        user_key="priv-test-key",
        mode=mode,
        http_client=http_client,
    )


def test_invalid_mode_raises():
    with pytest.raises(ValueError, match="mode"):
        EtoroClient(api_key="a", user_key="b", mode="paper")


def test_get_portfolio_routes_demo_vs_real_and_sends_auth_headers():
    seen: list[tuple[str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), dict(request.headers)))
        return httpx.Response(
            200,
            json={
                "clientPortfolio": {
                    "credit": 3110.39,
                    "positions": [{"positionID": 999001, "instrumentID": 1001, "amount": 500.0}],
                    "orders": [],
                }
            },
        )

    demo_client = _make_client(handler, mode="demo")
    snap_demo = demo_client.get_portfolio()
    assert snap_demo["credit"] == Decimal("3110.39")
    assert len(snap_demo["positions"]) == 1

    real_client = _make_client(handler, mode="real")
    real_client.get_portfolio()

    assert seen[0][0].endswith("/api/v1/trading/info/demo/portfolio")
    assert seen[1][0].endswith("/api/v1/trading/info/portfolio")
    assert seen[0][1]["x-api-key"] == "pub-test-key"
    assert seen[0][1]["x-user-key"] == "priv-test-key"
    assert len(seen[0][1]["x-request-id"]) == 36


def test_open_long_by_amount_payload_and_response():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content.decode())
        captured["req_id"] = request.headers.get("x-request-id")
        return httpx.Response(
            200,
            json={
                "orderForOpen": {
                    "instrumentID": 1001,
                    "amount": 250.0,
                    "isBuy": True,
                    "leverage": 1,
                    "orderID": 402282026,
                    "statusID": 1,
                },
                "token": "76c11645-cd18-4d32-8ca8-560f2426ef7f",
            },
        )

    client = _make_client(handler, mode="demo")
    res = client.open_long_by_amount(
        instrument_id=1001,
        amount_usd=Decimal("250.00"),
        request_id="6f67b773-6963-48d3-92cc-026ecfdd0813",
    )
    assert captured["url"].endswith("/api/v1/trading/execution/demo/market-open-orders/by-amount")
    assert captured["req_id"] == "6f67b773-6963-48d3-92cc-026ecfdd0813"
    assert captured["body"] == {
        "InstrumentID": 1001,
        "IsBuy": True,
        "Leverage": 1,
        "Amount": 250.0,
        "IsNoStopLoss": True,
        "IsNoTakeProfit": True,
    }
    assert res.order_id == 402282026
    assert res.status == EtoroOrderStatus.SUBMITTED


def test_open_long_rejects_non_positive_amount():
    client = _make_client(lambda req: httpx.Response(200, json={}), mode="demo")
    with pytest.raises(ValueError, match="amount"):
        client.open_long_by_amount(instrument_id=1001, amount_usd=Decimal("0"), request_id="abc")


def test_get_order_parses_filled_rejected_and_transient_404():
    responses = [
        # 1. Transient 404 right after order submission (observed live on SH)
        httpx.Response(404, json="Order was not found for OrderID=402282030"),
        # 2. Filled with positionID, units, rate (exact live wire shape)
        httpx.Response(
            200,
            json={
                "orderID": 402282026,
                "statusID": 3,
                "errorCode": 0,
                "instrumentID": 1001,
                "amount": 100.0,
                "units": 0.290258,
                "positions": [
                    {
                        "positionID": 3660861464,
                        "rate": 344.51,
                        "units": 0.290258,
                        "amount": 100.0,
                        "isOpen": True,
                    }
                ],
            },
        ),
        # 3. Rejected by eToro (errorCode 797 CFD block)
        httpx.Response(
            200,
            json={
                "orderID": 402272872,
                "statusID": 4,
                "errorCode": 797,
                "errorMessage": "User is blocked from CFD - opening position.",
                "instrumentID": 3000,
                "amount": 100.0,
                "units": 0.0,
            },
        ),
    ]
    idx = {"i": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        resp = responses[idx["i"]]
        idx["i"] += 1
        return resp

    client = _make_client(handler, mode="demo")

    pending = client.get_order(402282030)
    assert pending.status == EtoroOrderStatus.SUBMITTED
    assert pending.position_id is None

    filled = client.get_order(402282026)
    assert filled.status == EtoroOrderStatus.FILLED
    assert filled.position_id == 3660861464
    assert filled.fill_price == Decimal("344.51")
    assert filled.units == Decimal("0.290258")

    rejected = client.get_order(402272872)
    assert rejected.status == EtoroOrderStatus.REJECTED
    assert rejected.error_code == 797
    assert "blocked from CFD" in (rejected.error_message or "")


def test_close_position_full_and_partial_payloads():
    bodies: list[tuple[str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append((str(request.url), json.loads(request.content.decode())))
        return httpx.Response(
            200,
            json={
                "orderForClose": {"positionID": 3660861464, "instrumentID": 1001, "orderID": 402272871, "statusID": 1}
            },
        )

    client = _make_client(handler, mode="real")
    full = client.close_position(position_id=3660861464, instrument_id=1001, request_id="r1")
    assert full.order_id == 402272871
    assert bodies[0][0].endswith("/api/v1/trading/execution/market-close-orders/positions/3660861464")
    assert bodies[0][1] == {"InstrumentID": 1001}

    client.close_position(
        position_id=3660861464,
        instrument_id=1001,
        request_id="r2",
        units_to_deduct=Decimal("0.125"),
    )
    assert bodies[1][1] == {"InstrumentID": 1001, "UnitsToDeduct": 0.125}


def test_resolve_instrument_id_static_and_search_and_untradable():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        sym = request.url.params.get("internalSymbolFull")
        if sym == "AVGO":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "instrumentId": 4236,
                            "internalSymbolFull": "AVGO",
                            "isCurrentlyTradable": True,
                            "isBuyEnabled": True,
                            "isDelisted": False,
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "instrumentId": 9999,
                        "internalSymbolFull": "DEAD",
                        "isCurrentlyTradable": False,
                        "isBuyEnabled": False,
                        "isDelisted": True,
                    }
                ]
            },
        )

    client = _make_client(handler, mode="demo")
    # Static fast-path does not hit network
    assert client.resolve_instrument_id("SPY") == STATIC_INSTRUMENT_IDS["SPY"]
    assert client.resolve_instrument_id("SH") == STATIC_INSTRUMENT_IDS["SH"]
    assert calls["n"] == 0

    # Dynamic lookup + process cache
    assert client.resolve_instrument_id("AVGO") == 4236
    assert client.resolve_instrument_id("AVGO") == 4236
    assert calls["n"] == 1

    # Untradable returns None
    assert client.resolve_instrument_id("DEAD") is None


@pytest.mark.parametrize("code", [400, 401, 403, 429])
def test_explicit_http_error_handling(code: int):
    client = _make_client(lambda req: httpx.Response(code, text="error body"), mode="demo")
    with pytest.raises(EtoroAPIError) as exc_info:
        client.get_portfolio()
    assert exc_info.value.status_code == code


@pytest.mark.parametrize(
    "bad_body",
    [
        "null",
        "[]",
        "{}",
        '{"clientPortfolio": null}',
        '{"clientPortfolio": {}}',
        '{"clientPortfolio": {"credit": 100.0}}',
        '{"clientPortfolio": {"credit": 100.0, "positions": null}}',
        '{"clientPortfolio": {"positions": []}}',
    ],
)
def test_get_portfolio_fails_closed_on_malformed_200_payload(bad_body: str):
    client = _make_client(
        lambda req: httpx.Response(200, text=bad_body, headers={"content-type": "application/json"}),
        mode="demo",
    )
    with pytest.raises(EtoroAPIError, match="Malformed portfolio response"):
        client.get_portfolio()
