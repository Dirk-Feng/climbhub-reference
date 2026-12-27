"""Internal FastAPI service. Public access goes through the Java session bridge only."""

import asyncio
import json
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse

from .harness import execute
from assistant.copilot.provider import mode
from .schema import Turn
from assistant import copilot


@asynccontextmanager
async def lifespan(app):
    async with httpx.AsyncClient(
        trust_env=False, follow_redirects=False, timeout=16, limits=httpx.Limits(max_connections=24)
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


async def outcomes(turn, state):
    queue = asyncio.Queue()
    runner = copilot.execute if isinstance(turn, copilot.Turn) else execute
    task = asyncio.create_task(runner(turn, state.client, queue.put_nowait))
    task.add_done_callback(lambda _: queue.put_nowait(None))
    try:
        while (stage := await queue.get()) is not None:
            yield {"type": "progress", "stage": stage}
        result = task.result()
        trace = result["data"]["trace"]
        # Suppress natural language, user conditions, point of departure, demographics and capabilities.
        print(
            event(
                {k: trace[k] for k in ("id", "rounds", "httpCalls", "calls", "status", "strategy", "ms")}
            ),
            end="",
            flush=True,
        )
        yield result
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@app.post("/chat/stream")
async def stream(turn: Turn, request: Request):
    if request.app.state.slots.locked():
        return JSONResponse({"message": "繁忙"}, status_code=429)

    async def body():
        async with request.app.state.slots:
            async for item in outcomes(turn, request.app.state):
                yield event(item)

    return StreamingResponse(
        body(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"}
    )


@app.post("/chat")
async def chat(turn: Turn, request: Request):
    async with request.app.state.slots:
        async for item in outcomes(turn, request.app.state):
            if item["type"] == "result":
                return item["data"]

@app.post("/v2/chat/stream")
async def copilot_stream(turn: copilot.Turn, request: Request):
    return await stream(turn, request)
