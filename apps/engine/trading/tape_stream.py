"""Lightweight Server-Sent Events (SSE) broadcaster and tape updater.

Runs a pure asyncio HTTP/SSE server streaming rolling 1-minute candlestick bars
and lightweight technicals to connected frontend clients, and updates the database
tape snapshot without running heavy LLM inference loops.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlparse

from core.config import AUTO_MODEL, logger
from trading.live_intraday_agent import calculate_technical_snapshot

DEFAULT_STREAM_TICKER = "SPY"


def normalize_stream_ticker(raw: str | None) -> str:
    """Normalize ticker aliases (BTC, BTCUSD, BTC/USD) to canonical stream channel keys."""
    clean = (raw or "").strip().upper()
    if clean in {"BTC", "BTCUSD", "BTC-USD", "BTC/USD"}:
        return "BTC/USD"
    return clean or DEFAULT_STREAM_TICKER


class TapeBroadcaster:
    """In-memory pub/sub broker for multi-ticker active candlestick bars and technicals."""

    def __init__(self) -> None:
        self._channels: dict[str, dict[str, Any]] = {}
        self._subscribers_by_ticker: dict[str, set[asyncio.Queue[str]]] = {}
        self.loop_health: dict[str, dict[str, Any]] = {}
        self._ensure_channel(DEFAULT_STREAM_TICKER)

    def _ensure_channel(self, ticker: str) -> dict[str, Any]:
        key = normalize_stream_ticker(ticker)
        if key not in self._channels:
            self._channels[key] = {
                "latest_bars": [],
                "latest_technicals": {},
                "latest_agent_state": None,
                "last_updated": "",
            }
            self._subscribers_by_ticker[key] = set()
        return self._channels[key]

    @property
    def latest_bars(self) -> list[dict[str, Any]]:
        return self._ensure_channel(DEFAULT_STREAM_TICKER)["latest_bars"]

    @latest_bars.setter
    def latest_bars(self, value: list[dict[str, Any]]) -> None:
        self._ensure_channel(DEFAULT_STREAM_TICKER)["latest_bars"] = value

    @property
    def latest_technicals(self) -> dict[str, Any]:
        return self._ensure_channel(DEFAULT_STREAM_TICKER)["latest_technicals"]

    @latest_technicals.setter
    def latest_technicals(self, value: dict[str, Any]) -> None:
        self._ensure_channel(DEFAULT_STREAM_TICKER)["latest_technicals"] = value

    @property
    def latest_agent_state(self) -> dict[str, Any] | None:
        return self._ensure_channel(DEFAULT_STREAM_TICKER)["latest_agent_state"]

    @latest_agent_state.setter
    def latest_agent_state(self, value: dict[str, Any] | None) -> None:
        self._ensure_channel(DEFAULT_STREAM_TICKER)["latest_agent_state"] = value

    @property
    def last_updated(self) -> str:
        return self._ensure_channel(DEFAULT_STREAM_TICKER)["last_updated"]

    @last_updated.setter
    def last_updated(self, value: str) -> None:
        self._ensure_channel(DEFAULT_STREAM_TICKER)["last_updated"] = value

    def get_latest_bars(self, ticker: str = DEFAULT_STREAM_TICKER) -> list[dict[str, Any]]:
        return self._ensure_channel(ticker)["latest_bars"]

    def record_loop_ok(self, lane: str, interval_seconds: float | None = None) -> None:
        """Record a successful iteration timestamp for a background loop."""
        prev = self.loop_health.get(lane) or {}
        entry: dict[str, Any] = {
            "last_ok_at": datetime.now(UTC).isoformat(),
            "last_error_at": prev.get("last_error_at"),
            "consecutive_failures": 0,
        }
        if interval_seconds is not None:
            entry["interval_seconds"] = float(interval_seconds)
        elif "interval_seconds" in prev:
            entry["interval_seconds"] = prev["interval_seconds"]
        self.loop_health[lane] = entry

    def record_loop_error(self, lane: str, error_type: str, interval_seconds: float | None = None) -> None:
        """Record a failed iteration with sanitized error class (never raw exception text)."""
        prev = self.loop_health.get(lane) or {}
        entry: dict[str, Any] = {
            "last_ok_at": prev.get("last_ok_at"),
            "last_error_at": datetime.now(UTC).isoformat(),
            "consecutive_failures": int(prev.get("consecutive_failures") or 0) + 1,
            "last_error_type": str(error_type)[:64],
        }
        if interval_seconds is not None:
            entry["interval_seconds"] = float(interval_seconds)
        elif "interval_seconds" in prev:
            entry["interval_seconds"] = prev["interval_seconds"]
        self.loop_health[lane] = entry

    def is_loop_stale(self, entry: dict[str, Any], now_utc: datetime | None = None) -> bool:
        """Return True when a loop with a registered interval exceeded 2x cadence + 60s."""
        last_ok = entry.get("last_ok_at")
        interval = entry.get("interval_seconds")
        if not last_ok or not interval:
            return False
        try:
            last_dt = datetime.fromisoformat(str(last_ok).replace("Z", "+00:00"))
        except ValueError:
            return False
        now_dt = now_utc or datetime.now(UTC)
        age = (now_dt - last_dt).total_seconds()
        return age > max(float(interval) * 2.0, float(interval) + 60.0)

    @property
    def client_count(self) -> int:
        return sum(len(subs) for subs in self._subscribers_by_ticker.values())

    def subscribe(self, ticker: str = DEFAULT_STREAM_TICKER) -> asyncio.Queue[str]:
        key = normalize_stream_ticker(ticker)
        self._ensure_channel(key)
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
        self._subscribers_by_ticker[key].add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[str], ticker: str | None = None) -> None:
        if ticker is not None:
            key = normalize_stream_ticker(ticker)
            self._subscribers_by_ticker.get(key, set()).discard(q)
            return
        for subs in self._subscribers_by_ticker.values():
            subs.discard(q)

    def get_snapshot_payload(self, ticker: str = DEFAULT_STREAM_TICKER) -> dict[str, Any]:
        key = normalize_stream_ticker(ticker)
        ch = self._ensure_channel(key)
        return {
            "ticker": key,
            "bars": ch["latest_bars"],
            "technicals": ch["latest_technicals"],
            "agent_state": ch["latest_agent_state"],
            "updated_at": ch["last_updated"] or datetime.now(UTC).isoformat(),
        }

    def publish_bars(
        self,
        bars: list[dict[str, Any]],
        technicals: dict[str, Any] | None = None,
        ticker: str = DEFAULT_STREAM_TICKER,
    ) -> None:
        """Update in-memory state and fan out delta to active subscriber queues."""
        if not bars:
            return

        key = normalize_stream_ticker(ticker)
        ch = self._ensure_channel(key)
        ch["latest_bars"] = bars[-60:]
        ch["latest_technicals"] = technicals or calculate_technical_snapshot(ch["latest_bars"])
        ch["last_updated"] = datetime.now(UTC).isoformat()

        latest_bar = ch["latest_bars"][-1]
        delta_payload = {
            "ticker": key,
            "bar": latest_bar,
            "technicals": ch["latest_technicals"],
            "updated_at": ch["last_updated"],
        }
        event_msg = f"event: bar\ndata: {json.dumps(delta_payload)}\n\n"

        for q in list(self._subscribers_by_ticker.get(key, set())):
            try:
                q.put_nowait(event_msg)
            except asyncio.QueueFull:
                logger.warning("Subscriber queue full; dropping frame")

    def publish_agent_turn(self, agent_data: dict[str, Any], ticker: str = DEFAULT_STREAM_TICKER) -> None:
        """Update in-memory agent state and fan out agent_turn event to subscribers."""
        if not agent_data:
            return

        key = normalize_stream_ticker(ticker)
        ch = self._ensure_channel(key)
        ch["latest_agent_state"] = agent_data
        ch["last_updated"] = datetime.now(UTC).isoformat()

        event_payload = {
            "ticker": key,
            "agent_state": agent_data,
            "updated_at": ch["last_updated"],
        }
        event_msg = f"event: agent_turn\ndata: {json.dumps(event_payload)}\n\n"

        for q in list(self._subscribers_by_ticker.get(key, set())):
            try:
                q.put_nowait(event_msg)
            except asyncio.QueueFull:
                logger.warning("Subscriber queue full; dropping frame")


async def seed_broadcaster_from_db(
    sb_client: Any,
    broadcaster: TapeBroadcaster,
    ticker: str = DEFAULT_STREAM_TICKER,
    owner_id: str | None = None,
) -> bool:
    """Pre-seed broadcaster with the latest recorded market tape and agent state from DB."""
    if not sb_client:
        return False
    norm_ticker = normalize_stream_ticker(ticker)

    def _sync_fetch() -> bool:
        try:
            q = (
                sb_client.table("market_feeling")
                .select(
                    "id, trades_summary, market_direction, sentiment_label, confidence_score, why_explanation, model_used, created_at, ticker, owner_id"
                )
                .eq("ticker", norm_ticker)
            )
            if owner_id:
                q = q.eq("owner_id", owner_id)
            res = q.order("created_at", desc=True).limit(5).execute()
            rows = res.data or []
            if not rows:
                return False

            target_row = None
            for r in rows:
                summary = r.get("trades_summary") or {}
                if summary.get("bars"):
                    target_row = r
                    break
            if not target_row:
                target_row = rows[0]

            row = target_row
            summary = row.get("trades_summary") or {}
            bars = summary.get("bars") or []
            if bars:
                broadcaster.publish_bars(bars, technicals=summary.get("technicals"), ticker=norm_ticker)

            agent_state = {
                "ticker": norm_ticker,
                "owner_id": row.get("owner_id")
                or owner_id
                or ("live-btc-trader" if norm_ticker == "BTC/USD" else "live-spy-trader"),
                "action": summary.get("action") or "HOLD",
                "conviction": int(row.get("confidence_score") or summary.get("conviction") or 50),
                "thought": row.get("why_explanation") or summary.get("thought") or "",
                "marketDirection": row.get("market_direction") or "NEUTRAL",
                "sentimentLabel": row.get("sentiment_label") or "Active Surveillance",
                "modelUsed": row.get("model_used") or AUTO_MODEL,
                "lastUpdated": row.get("created_at"),
                "technicals": summary.get("technicals")
                or broadcaster._ensure_channel(norm_ticker)["latest_technicals"],
                "portfolio": summary.get("portfolio"),
                "jevStance": summary.get("jev_stance"),
            }
            broadcaster.publish_agent_turn(agent_state, ticker=norm_ticker)
            return True

        except Exception:
            logger.exception("Failed to seed broadcaster from database for %s", norm_ticker)
            return False

    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _sync_fetch)


async def update_latest_tape_in_db(
    sb_client: Any,
    bars: list[dict[str, Any]],
    ticker: str = DEFAULT_STREAM_TICKER,
    owner_id: str | None = None,
) -> bool:
    """Update newest market_feeling row for ticker with fresh bars and technicals."""
    if not sb_client or not bars:
        return False
    norm_ticker = normalize_stream_ticker(ticker)

    def _sync_update() -> bool:
        try:
            q = sb_client.table("market_feeling").select("id, trades_summary").eq("ticker", norm_ticker)
            if owner_id:
                q = q.eq("owner_id", owner_id)
            res = q.order("created_at", desc=True).limit(1).execute()
            if not res.data:
                return False

            row = res.data[0]
            row_id = row.get("id")
            if not row_id:
                return False

            summary = row.get("trades_summary") or {}
            summary["bars"] = bars[-60:]
            summary["bars_count"] = len(summary["bars"])
            summary["technicals"] = calculate_technical_snapshot(summary["bars"])

            sb_client.table("market_feeling").update(
                {
                    "trades_summary": summary,
                    "updated_at": datetime.now(UTC).isoformat(),
                }
            ).eq("id", row_id).execute()
            return True
        except Exception:
            logger.exception("Failed to update latest tape in market_feeling for %s", norm_ticker)
            return False

    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _sync_update)


class TapeHttpServer:
    """Pure asyncio HTTP/1.1 and SSE server running on a single TCP port."""

    def __init__(self, broadcaster: TapeBroadcaster) -> None:
        self.broadcaster = broadcaster

    async def _handle_stream(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        ticker: str = DEFAULT_STREAM_TICKER,
    ) -> None:
        norm_ticker = normalize_stream_ticker(ticker)
        sse_headers = (
            b"HTTP/1.1 200 OK\r\n"
            b"Content-Type: text/event-stream\r\n"
            b"Cache-Control: no-cache, no-transform\r\n"
            b"Connection: keep-alive\r\n"
            b"Access-Control-Allow-Origin: *\r\n"
            b"X-Accel-Buffering: no\r\n\r\n"
        )
        writer.write(sse_headers)
        await writer.drain()

        queue = self.broadcaster.subscribe(ticker=norm_ticker)
        try:
            snapshot = self.broadcaster.get_snapshot_payload(ticker=norm_ticker)
            initial_event = f"event: snapshot\ndata: {json.dumps(snapshot)}\n\n".encode()
            writer.write(initial_event)
            await writer.drain()

            while not reader.at_eof():
                read_task = asyncio.create_task(reader.read(1))
                queue_task = asyncio.create_task(queue.get())
                done, pending = await asyncio.wait(
                    [read_task, queue_task],
                    timeout=15.0,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()

                if read_task in done:
                    break
                if queue_task in done:
                    msg = queue_task.result()
                    writer.write(msg.encode("utf-8"))
                    await writer.drain()
                elif not done:
                    writer.write(b": ping\n\n")
                    await writer.drain()
        except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError):
            pass
        finally:
            self.broadcaster.unsubscribe(queue, ticker=norm_ticker)
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                logger.debug("Error closing SSE stream writer", exc_info=True)

    async def _handle_health(self, writer: asyncio.StreamWriter) -> None:
        now_utc = datetime.now(UTC)
        has_failures = any(
            int(entry.get("consecutive_failures") or 0) > 0 or self.broadcaster.is_loop_stale(entry, now_utc)
            for entry in self.broadcaster.loop_health.values()
        )
        body = json.dumps(
            {
                "status": "degraded" if has_failures else "ok",
                "clients": self.broadcaster.client_count,
                "bars_count": len(self.broadcaster.latest_bars),
                "btc_bars_count": len(self.broadcaster.get_latest_bars("BTC/USD")),
                "loops": self.broadcaster.loop_health,
            }
        ).encode("utf-8")
        resp = (
            b"HTTP/1.1 200 OK\r\n"
            b"Content-Type: application/json\r\n"
            b"Access-Control-Allow-Origin: *\r\n"
            b"Content-Length: " + str(len(body)).encode("ascii") + b"\r\n\r\n" + body
        )
        writer.write(resp)
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    HEADER_READ_TIMEOUT_SECONDS = 10.0
    MAX_HEADER_LINES = 64

    async def handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            deadline = asyncio.get_running_loop().time() + self.HEADER_READ_TIMEOUT_SECONDS

            def _remaining() -> float:
                return deadline - asyncio.get_running_loop().time()

            try:
                request_line = await asyncio.wait_for(reader.readline(), timeout=max(0.0, _remaining()))
            except TimeoutError:
                writer.close()
                await writer.wait_closed()
                return
            if not request_line:
                writer.close()
                await writer.wait_closed()
                return

            line_str = request_line.decode("iso-8859-1", errors="replace").strip()
            parts = line_str.split()
            if len(parts) < 2:
                writer.close()
                await writer.wait_closed()
                return

            method, path = parts[0].upper(), parts[1]

            header_lines = 0
            while True:
                remaining = _remaining()
                if remaining <= 0 or header_lines > self.MAX_HEADER_LINES:
                    writer.close()
                    await writer.wait_closed()
                    return
                try:
                    h = await asyncio.wait_for(reader.readline(), timeout=remaining)
                except TimeoutError:
                    writer.close()
                    await writer.wait_closed()
                    return
                if not h or h in (b"\r\n", b"\n"):
                    break
                header_lines += 1

            if method == "OPTIONS":
                cors_response = (
                    b"HTTP/1.1 204 No Content\r\n"
                    b"Access-Control-Allow-Origin: *\r\n"
                    b"Access-Control-Allow-Methods: GET, OPTIONS\r\n"
                    b"Access-Control-Allow-Headers: *\r\n"
                    b"Content-Length: 0\r\n\r\n"
                )
                writer.write(cors_response)
                await writer.drain()
                writer.close()
                await writer.wait_closed()
                return

            parsed_url = urlparse(path)
            route = parsed_url.path
            if route == "/api/tape/health":
                await self._handle_health(writer)
                return

            if route.startswith("/api/tape/stream"):
                qs = parse_qs(parsed_url.query)
                req_ticker = (qs.get("ticker") or [DEFAULT_STREAM_TICKER])[0]
                await self._handle_stream(reader, writer, ticker=req_ticker)
                return

            not_found = b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n"
            writer.write(not_found)
            await writer.drain()
            writer.close()
            await writer.wait_closed()
        except Exception:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass


async def start_tape_server(
    broadcaster: TapeBroadcaster,
    host: str = "0.0.0.0",
    port: int = 8090,
) -> tuple[asyncio.Server, int]:
    """Start the lightweight SSE server and return the server instance and bound port."""
    server_handler = TapeHttpServer(broadcaster)
    server = await asyncio.start_server(server_handler.handle_client, host, port)
    sockets = server.sockets
    bound_port = sockets[0].getsockname()[1] if sockets else port
    return server, bound_port
