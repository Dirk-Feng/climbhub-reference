"""Internal FastAPI service. Public access goes through the Java session bridge only."""

import asyncio
import json
from contextlib import aclosing, asynccontextmanager
from time import monotonic
from typing import Annotated

from anyio import CancelScope
import httpx
from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import NaiveDatetime

from .harness import execute
from assistant.copilot.provider import mode
from .schema import Turn
from assistant import copilot

Budget = Annotated[int | None, Header(alias="X-Guide-Budget-Ms", ge=1, le=30000)]
Deadline = Annotated[int | None, Header(alias="X-Guide-Deadline-Ms", ge=1, le=9999999999999)]
BusinessTime = Annotated[NaiveDatetime | None, Header(alias="X-Guide-Now")]


@asynccontextmanager
async def lifespan(app):
    async with httpx.AsyncClient(
        trust_env=False, follow_redirects=False, timeout=16,
        limits=httpx.Limits(max_connections=24, max_keepalive_connections=24),
    ) as client:
        app.state.client = client
        app.state.slots = asyncio.Semaphore(12)
        yield


app = FastAPI(title="ClimbHub 只读找馆助手", lifespan=lifespan, docs_url=None, redoc_url=None)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"message": "输入格式不正确"}, status_code=400)


@app.get("/health")
async def health():
    return {"ok": True, "mode": mode()}


def event(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"


async def outcomes(turn, state, budget_ms=None, deadline_ms=None, now=None):
    started = monotonic()
    queue = asyncio.Queue()
    budget = None if budget_ms is None else budget_ms / 1000
    runner = copilot.execute if isinstance(turn, copilot.Turn) else execute
    task = asyncio.create_task(runner(
        turn, state.client, queue.put_nowait, budget=budget, deadline_ms=deadline_ms, server_now=now,
    ))
    task.add_done_callback(lambda _: queue.put_nowait(None))
    try:
        while True:
            try:
                async with asyncio.timeout(2):
                    stage = await queue.get()
            except TimeoutError:
                # Make a stalled upstream visible to downstream disconnect handling.
                stage = "仍在核对，请稍候"
            if stage is None:
                break
            yield {"type": "progress", "stage": stage}
        result = task.result()
        trace = result["data"]["trace"]
        # No message, coordinates, query string, login token, grant or raw response.
        fields = ("id", "rounds", "httpCalls", "calls", "status", "strategy", "ms",
                  "budgetMs", "clockMs", "clockSource", "retries", "reads")
        print(event({k: trace[k] for k in fields if k in trace}), end="", flush=True)
        if len(trace.get("reads", [])) > 24:
            trace["omittedReads"] = len(trace["reads"]) - 24
            trace["reads"] = trace["reads"][-24:]
            trace["linkedReads"] = trace["linkedReads"][-24:]
        yield result
    finally:
        if not task.done():
            task.cancel()
        with CancelScope(shield=True):
            await asyncio.gather(task, return_exceptions=True)
        if task.cancelled():
            # 断流没有业务终帧。单独记录已确认的任务取消，不能据此推断下游 SQL 已结束。
            print(event({"id": turn.traceId, "strategy": turn.strategy, "status": "cancelled",
                         "ms": round((monotonic() - started) * 1000, 2)}), end="", flush=True)


def busy():
    return JSONResponse({"message": "繁忙"}, status_code=429)


class TurnStream(StreamingResponse):
    """Release the slot after closing the iterator, including failures in ASGI send()."""
    def __init__(self, body, slots):
        super().__init__(body, media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})
        self.slots = slots

    async def __call__(self, scope, receive, send):
        if self.slots.locked():
            return await busy()(scope, receive, send)
        async with self.slots:
            try:
                await super().__call__(scope, receive, send)
            finally:
                with CancelScope(shield=True):
                    await self.body_iterator.aclose()


@app.post("/chat/stream")
async def stream(turn: Turn, request: Request, budget_ms: Budget = None,
                 deadline_ms: Deadline = None, now: BusinessTime = None):
    state = request.app.state
    if state.slots.locked():
        return busy()

    async def body():
        async with aclosing(outcomes(turn, state, budget_ms, deadline_ms, now)) as items:
            async for item in items:
                yield event(item)

    return TurnStream(body(), state.slots)


@app.post("/chat")
async def chat(turn: Turn, request: Request, budget_ms: Budget = None,
                 deadline_ms: Deadline = None, now: BusinessTime = None):
    state = request.app.state
    if state.slots.locked():
        return busy()
    async with state.slots, aclosing(outcomes(turn, state, budget_ms, deadline_ms, now)) as items:
        async for item in items:
            if item["type"] == "result":
                return item["data"]

@app.post("/v2/chat/stream")
async def copilot_stream(turn: copilot.Turn, request: Request, budget_ms: Budget = None,
                         deadline_ms: Deadline = None, now: BusinessTime = None):
    return await stream(turn, request, budget_ms, deadline_ms, now)
