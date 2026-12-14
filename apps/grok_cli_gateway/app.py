"""FastAPI surface: an OpenAI-compatible face over the Grok CLI.

Only two shapes exist here on purpose — a chat completion (JSON or SSE) and a
model list — because that is all the free-llm proxy speaks.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import time
import uuid
from typing import Any, Literal

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from apps.grok_cli_gateway import runner
from apps.grok_cli_gateway.prompt import PromptError, flatten
from apps.grok_cli_gateway.runner import Delta, GatewayError, RunResult
from apps.grok_cli_gateway.settings import EFFORT_LEVELS, Settings

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


class Message(BaseModel):
    model_config = ConfigDict(extra="allow")

    role: Literal["system", "user", "assistant", "tool", "function"] = "user"
    content: str | list[dict[str, Any]] | None = None


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    model: str = ""
    messages: list[Message] = Field(default_factory=list)
    stream: bool = False
    n: int | None = 1
    tools: list[dict[str, Any]] | None = None
    tool_choice: Any | None = None
    reasoning_effort: str | None = None


def _chunk(
    completion_id: str,
    created: int,
    model: str,
    delta: dict[str, Any],
    finish_reason: str | None,
    usage: dict[str, Any] | None = None,
) -> str:
    payload: dict[str, Any] = {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [
            {"index": 0, "delta": delta, "finish_reason": finish_reason}
        ],
    }
    if usage is not None:
        payload["usage"] = usage
    return f"data: {json.dumps(payload, separators=(',', ':'))}\n\n"


def _error_frame(message: str, code: str, status: int) -> str:
    payload = {"error": {"message": message, "type": "grok_cli_gateway", "code": code, "status": status}}
    return f"data: {json.dumps(payload, separators=(',', ':'))}\n\n"



class Gateway:
    """State and behaviour behind the routes: no FastAPI wiring here."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.semaphore = asyncio.Semaphore(settings.max_concurrent)
        self.models_cache: dict[str, Any] = {"fetched_at": 0.0, "models": []}
        self.models_lock = asyncio.Lock()

    # ---- request guards -------------------------------------------------

    def require_token(self, authorization: str | None) -> None:
        presented = ""
        if authorization and authorization.lower().startswith("bearer "):
            presented = authorization[7:].strip()
        # Constant-time compare, and no hint about which half failed.
        if not presented or not secrets.compare_digest(presented, self.settings.token):
            raise HTTPException(status_code=401, detail="invalid or missing bearer token")

    def resolve_model(self, requested: str) -> str:
        name = (requested or "").strip()
        if name in {"", "auto", "default"}:
            name = self.settings.default_model
        if name not in self.settings.model_allowlist:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"model {name!r} is not served by this gateway; "
                    f"allowed: {', '.join(self.settings.model_allowlist)}"
                ),
            )
        return name

    def validate(self, request: ChatRequest) -> None:
        if not request.messages:
            raise HTTPException(status_code=400, detail="messages must not be empty")
        if request.tools or request.tool_choice is not None:
            # Silently dropping tools would produce a plausible-looking answer
            # with none of the requested behaviour.
            raise HTTPException(
                status_code=400,
                detail="tool calling is not supported by the Grok CLI gateway",
            )
        if request.n not in (None, 1):
            raise HTTPException(status_code=400, detail="n > 1 is not supported")
        if request.reasoning_effort is not None:
            effort = request.reasoning_effort.strip().lower()
            if effort not in EFFORT_LEVELS:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"reasoning_effort {request.reasoning_effort!r} is not supported; "
                        f"allowed: {', '.join(EFFORT_LEVELS)}"
                    ),
                )
            request.reasoning_effort = effort

    # ---- model catalogue ------------------------------------------------

    async def models(self, refresh: bool = False) -> list[str]:
        async with self.models_lock:
            cache = self.models_cache
            fresh = (time.monotonic() - cache["fetched_at"]) < self.settings.models_ttl_seconds
            if cache["models"] and fresh and not refresh:
                return list(cache["models"])
            found = await runner.available_models(self.settings)
            self.models_cache = {"fetched_at": time.monotonic(), "models": found}
            return list(found)

    async def list_models(
        self, refresh: bool = False, authorization: str | None = Header(default=None)
    ) -> dict[str, Any]:
        self.require_token(authorization)
        ids = await self.models(refresh=refresh)
        created = int(time.time())
        return {
            "object": "list",
            "data": [
                {
                    "id": model_id,
                    "object": "model",
                    "created": created,
                    "owned_by": "grok-build-cli",
                }
                for model_id in ids
            ],
        }

    # ---- completions ----------------------------------------------------

    async def chat_completions(
        self, request: ChatRequest, authorization: str | None = Header(default=None)
    ) -> Any:
        self.require_token(authorization)
        self.validate(request)
        model = self.resolve_model(request.model)
        # Flatten before any response starts: a rejected prompt (image part,
        # empty conversation, oversized) must be a 400, not a 200 whose body is
        # silently empty because the error fired after the headers.
        prompt = flatten(request.messages, max_chars=self.settings.max_prompt_chars)

        if not request.stream:
            try:
                await asyncio.wait_for(
                    self.semaphore.acquire(), timeout=self.settings.queue_timeout_seconds
                )
            except TimeoutError as exc:
                raise HTTPException(
                    status_code=429, detail="gateway is saturated"
                ) from exc
            try:
                return await self._collect(prompt, model, request.reasoning_effort)
            finally:
                self.semaphore.release()

        # Fast refusal before committing to a 200 stream; the generator also
        # waits for the slot, but that wait can only report itself as an error
        # frame because the headers are already gone.
        if self.semaphore.locked():
            raise HTTPException(status_code=429, detail="gateway is saturated")

        return StreamingResponse(
            self._sse(prompt, model, request.reasoning_effort),
            media_type="text/event-stream",
            headers=SSE_HEADERS,
        )

    async def _collect(
        self, prompt: str, model: str, effort: str | None
    ) -> dict[str, Any]:
        message = ""
        thinking = ""
        result: RunResult | None = None
        async for item in runner.run(self.settings, model, prompt, effort):
            if isinstance(item, Delta):
                if item.kind == "text":
                    message += item.text
                else:
                    thinking += item.text
            else:
                result = item
        if result is None:
            raise GatewayError(502, "grok cli returned no result", "empty_response")
        content: dict[str, Any] = {"role": "assistant", "content": message or result.text}
        if thinking or result.thinking:
            content["reasoning"] = thinking or result.thinking
        return {
            "id": f"chatcmpl-{uuid.uuid4().hex}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": result.model or model,
            "choices": [
                {"index": 0, "message": content, "finish_reason": result.finish_reason}
            ],
            "usage": result.usage.as_openai(),
        }

    async def _sse(self, prompt: str, model: str, effort: str | None):
        # The permit is taken here, not in the handler: if the client vanishes
        # before the generator is iterated, Starlette never runs this function,
        # and a permit acquired outside would stay held until a restart.
        try:
            await asyncio.wait_for(
                self.semaphore.acquire(), timeout=self.settings.queue_timeout_seconds
            )
        except TimeoutError:
            yield _error_frame("gateway is saturated", "gateway_saturated", 429)
            return
        completion_id = f"chatcmpl-{uuid.uuid4().hex}"
        created = int(time.time())
        try:
            yield _chunk(
                completion_id, created, model, {"role": "assistant", "content": ""}, None
            )
            try:
                async for item in runner.run(self.settings, model, prompt, effort):
                    if isinstance(item, Delta):
                        delta = {"content": item.text}
                        if item.kind != "text":
                            delta = {"reasoning": item.text}
                        yield _chunk(completion_id, created, model, delta, None)
                    else:
                        yield _chunk(
                            completion_id,
                            created,
                            item.model or model,
                            {},
                            item.finish_reason,
                            usage=item.usage.as_openai(),
                        )
                # No [DONE] after a failure frame: a done marker would tell the
                # proxy the stream ended cleanly, so a quota error would be
                # booked as truncation instead of a provider cooldown.
            except GatewayError as exc:
                # Headers are already out; the caller learns about failure as an
                # error frame rather than a status code.
                yield _error_frame(exc.message, exc.code, exc.status)
                return
            yield "data: [DONE]\n\n"
        finally:
            self.semaphore.release()

    # ---- health and error rendering -------------------------------------

    async def health(self) -> dict[str, Any]:
        return {"status": "ok", "max_concurrent": self.settings.max_concurrent}


async def _gateway_error_handler(request: Request, exc: GatewayError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status,
        content={
            "error": {
                "message": exc.message,
                "type": "grok_cli_gateway",
                "code": exc.code,
            }
        },
    )


async def _prompt_error_handler(request: Request, exc: PromptError) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={
            "error": {
                "message": str(exc),
                "type": "invalid_request_error",
                "code": "bad_prompt",
            }
        },
    )


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="Grok CLI Gateway", version="0.1.0")
    gateway = Gateway(settings)
    app.state.gateway = gateway
    app.add_exception_handler(GatewayError, _gateway_error_handler)
    app.add_exception_handler(PromptError, _prompt_error_handler)
    app.get("/health")(gateway.health)
    app.get("/v1/models")(gateway.list_models)
    app.post("/v1/chat/completions")(gateway.chat_completions)
    return app
