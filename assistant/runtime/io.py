"""Only typed read-only paths on the reference service, with bounded, cancellable I/O."""

import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from contextvars import ContextVar
from time import monotonic, time_ns
from uuid import uuid4

import httpx

from .schema import Fault


READ_SECONDS, TOOL_SECONDS = 2.0, 3.0
BACKOFF, RETRY_MIN = 0.04, 0.35
_TOOL_END = ContextVar("guide_tool_end", default=float("inf"))


@asynccontextmanager
async def tool_budget(turn_deadline, seconds=TOOL_SECONDS):
    """同批工具各自计时，子任务继承创建时的截止点，排队或重读不重置。"""
    start = monotonic()
    end = min(turn_deadline, start + seconds, _TOOL_END.get())
    if start >= end:
        raise TimeoutError
    token = _TOOL_END.set(end)
    try:
        async with asyncio.timeout(end - start):
            yield
        if monotonic() >= end:
            raise TimeoutError
    finally:
        _TOOL_END.reset(token)


def size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode())


async def together(*coroutines):
    """A failed request must not leave a sibling reading on the shared HTTP pool."""
    tasks = [asyncio.create_task(coro) for coro in coroutines]
    try:
        return await asyncio.gather(*tasks)
    finally:
        pending = [task for task in tasks if not task.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)


async def receive(client, method, url, limit, *, on_headers=None, **kwargs):
    async with client.stream(method, url, **kwargs) as response:
        if on_headers:
            on_headers(response)
        if response.status_code == 408:
            raise Fault("timeout")
        if response.status_code in (401, 403):
            raise Fault("denied")
        if response.status_code == 404:
            raise Fault("conflict")
        if response.status_code in (502, 503, 504):
            raise Fault("unavailable")
        if response.status_code != 200:
            raise Fault("upstream")
        data = bytearray()
        async for block in response.aiter_bytes(16384):
            if len(block) + len(data) > limit:
                raise Fault("too_large")
            data.extend(block)
        return json.loads(data), response.headers


class ReadAttempt:
    """绑定一次传输的追踪信息。HTTPX 事件上下文包含 URL 和凭据，只记录白名单字段。"""

    def __init__(self, path, attempt, started, budget):
        self.started, self.budget = started, budget
        self.record = {
            "route": re.sub(r"/[0-9]+", "/{id}", path), "attempt": attempt + 1,
            "budgetMs": round(budget * 1000, 2), "readId": uuid4().hex, "phase": "pending",
        }

    async def transport_phase(self, name, _info):
        if name.endswith("connect_tcp.started"):
            self.record["phase"] = "connect"
        elif name.endswith("send_request_headers.started"):
            self.record["phase"] = "write"
        elif name.endswith("receive_response_headers.started"):
            self.record["phase"] = "headers"

    def observe(self, response):
        elapsed = monotonic() - self.started
        self.record.update(http=response.status_code, phase="headers", headersMs=round(elapsed * 1000, 2))
        trace = response.headers.get("X-Request-Id", "")
        if re.fullmatch("[a-fA-F0-9-]{36}", trace):
            self.record["trace"] = trace
        instance = response.headers.get("X-Instance")
        if instance in ("18740", "18744"):
            self.record["instance"] = instance
        if elapsed >= self.budget:
            raise TimeoutError
        self.record["phase"] = "body"

    def finish(self, finished):
        elapsed = finished - self.started
        self.record.setdefault("status", "bad_data")
        self.record["ms"] = round(elapsed * 1000, 2)
        if elapsed >= self.budget:
            self.record["overrunMs"] = round((elapsed - self.budget) * 1000, 2)


class Java:
    def __init__(self, client, turn):
        self._client = client
        self._turn = turn
        self._url = os.getenv("CLIMBHUB_JAVA_URL", "http://127.0.0.1:18740/api/")
        if not re.fullmatch(r"http://127\.0\.0\.1:(18740|18744|18749)/api/", self._url):
            raise Fault("configuration")
        self.pass_instance = None
        self.linked = []
        self.requests = self.retries = 0
        self.reads = []
        self.deadline = float("inf")
        self.retried_slow_read = False

    async def get(self, path, *, _page_info=None, **params):
        headers = {"X-Request-Id": self._turn.traceId}
        if path in ("guide/cards", "guide/benefits"):
            if not self._turn.grant or set(params) != {"at"}:
                raise Fault("denied")
            headers["Authorization"] = "Bearer " + self._turn.grant.get_secret_value()
        elif not re.fullmatch(
            r"public/(clock|shops(/\d+(/calendar)?)?|campaigns|products)|shops/\d+/reviews", path
        ):
            raise Fault("denied")
        # Per-request, per-tool and whole-turn limits are nested. A retry cannot restart
        # the tool clock. Include waiting for the pool and reading the response body.
        deadline = min(self.deadline, _TOOL_END.get(), monotonic() + TOOL_SECONDS)
        for attempt in range(2):
            if attempt:
                if deadline - monotonic() < RETRY_MIN:
                    raise Fault("timeout")
                await asyncio.sleep(BACKOFF)
            epoch_ms = time_ns() // 1_000_000
            started = monotonic()
            budget = min(READ_SECONDS, deadline - started)
            if budget <= 0 or (attempt and budget < RETRY_MIN - BACKOFF):
                raise Fault("timeout")
            observation = ReadAttempt(path, attempt, started, budget)
            read = observation.record
            headers.update({"X-Guide-Read-Id": read["readId"],
                            "X-Guide-Read-Until-Ms": str(epoch_ms + int(budget * 1000))})
            self.reads.append(read)
            self.requests += 1
            self.retries += attempt

            finished = None
            try:
                async with asyncio.timeout(budget):
                    data, response = await receive(
                        self._client, "GET", self._url + path, 256 * 1024,
                        timeout=httpx.Timeout(budget, pool=min(0.25, budget), connect=min(0.5, budget)),
                        extensions={"trace": observation.transport_phase},
                        headers=headers, params=params, on_headers=observation.observe,
                    )
                finished = monotonic()
                if finished >= started + budget:
                    raise TimeoutError
                if trace := read.get("trace"):
                    self.linked.append(trace)
                if _page_info is not None and "X-Has-More" in response:
                    more = response["X-Has-More"].lower()
                    if more not in ("true", "false"):
                        raise Fault("conflict")
                    _page_info["more"] = more == "true"
                if path in ("guide/cards", "guide/benefits"):
                    instance = response.get("X-Guide-Instance")
                    if instance in ("18740", "18744"):
                        self.pass_instance = instance
                read.update(status="ok", phase="complete")
                return data
            except asyncio.CancelledError:
                read["status"] = "cancelled"
                raise
            except (httpx.TimeoutException, asyncio.TimeoutError) as exc:
                read["status"] = "timeout"
                if isinstance(exc, httpx.PoolTimeout):
                    read["phase"] = "pool"
                elif isinstance(exc, httpx.ConnectTimeout):
                    read["phase"] = "connect"
                # Only one pre-header public timeout per turn can consume the unused tool budget.
                # No retries of partial responses, pool timeouts or personal reads on this path.
                if (not attempt and not self.retried_slow_read and "http" not in read
                        and isinstance(exc, (httpx.ReadTimeout, asyncio.TimeoutError))
                        and re.fullmatch(r"public/(clock|shops(/\d+)?)", path)
                        and read["phase"] in ("pending", "headers")
                        and deadline - monotonic() >= RETRY_MIN):
                    self.retried_slow_read = True
                    continue
                raise Fault("timeout") from None
            except (httpx.HTTPError, Fault) as exc:
                read["status"] = str(exc) if isinstance(exc, Fault) else "unavailable"
                if read["status"] != "unavailable":
                    raise
                # 仅重试网关瞬时故障或首部前传输中断，不能重放已读取部分数据的请求。
                if attempt or (not isinstance(exc, Fault) and
                               ("http" in read or not isinstance(exc, httpx.TransportError))):
                    raise Fault("unavailable") from None
            finally:
                observation.finish(monotonic() if finished is None else finished)
