"""Only typed read-only paths on the reference service, with bounded, cancellable I/O."""

import asyncio
import json
import os
import re
from time import monotonic

import httpx

from .schema import Fault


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
        self._retried_slow_read = False

    async def get(self, path, **params):
        headers = {"X-Request-Id": self._turn.traceId}
        if path == "guide/cards":
            if not self._turn.grant or set(params) != {"at"}:
                raise Fault("denied")
            headers["Authorization"] = "Bearer " + self._turn.grant.get_secret_value()
        elif not re.fullmatch(
            r"public/(clock|shops(/\d+(/calendar)?)?|campaigns|products)|shops/\d+/reviews", path
        ):
            raise Fault("denied")
        # Per-request, per-tool and whole-turn limits are nested. A retry cannot restart
        # the tool clock. Include waiting for the pool and reading the response body.
        deadline = min(self.deadline, monotonic() + 3)
        for attempt in range(2):
            if attempt:
                if deadline - monotonic() <= 0.04:
                    raise Fault("timeout")
                await asyncio.sleep(0.04)
            started = monotonic()
            budget = min(2.0, deadline - started)
            if budget <= 0:
                raise Fault("timeout")
            read = {"route": re.sub(r"/[0-9]+", "/{id}", path), "attempt": attempt + 1,
                    "budgetMs": round(budget * 1000, 2)}
            self.reads.append(read)
            self.requests += 1
            self.retries += attempt

            def observe(response):
                read.update(http=response.status_code, headersMs=round((monotonic() - started) * 1000, 2))
                trace = response.headers.get("X-Request-Id", "")
                if re.fullmatch("[a-fA-F0-9-]{36}", trace):
                    read["trace"] = trace
                instance = response.headers.get("X-Instance")
                if instance in ("18740", "18744"):
                    read["instance"] = instance

            try:
                async with asyncio.timeout(budget):
                    data, response = await receive(
                        self._client, "GET", self._url + path, 256 * 1024,
                        headers=headers, params=params, on_headers=observe,
                    )
                if trace := read.get("trace"):
                    self.linked.append(trace)
                if path == "guide/cards":
                    instance = response.get("X-Guide-Instance")
                    if instance in ("18740", "18744"):
                        self.pass_instance = instance
                read["status"] = "ok"
                return data
            except asyncio.CancelledError:
                read["status"] = "cancelled"
                raise
            except (httpx.TimeoutException, asyncio.TimeoutError) as exc:
                read["status"] = "timeout"
                # Only one pre-header public timeout per turn can consume the unused tool budget.
                # No retries of partial responses, pool timeouts or personal reads on this path.
                if (not attempt and not self._retried_slow_read and "http" not in read
                        and isinstance(exc, (httpx.ReadTimeout, asyncio.TimeoutError))
                        and re.fullmatch(r"public/(clock|shops(/\d+)?)", path)
                        and deadline - monotonic() >= 0.35):
                    self._retried_slow_read = True
                    continue
                raise Fault("timeout") from None
            except (httpx.HTTPError, Fault) as exc:
                read["status"] = str(exc) if isinstance(exc, Fault) else "unavailable"
                if read["status"] != "unavailable":
                    raise
                if attempt:
                    raise Fault("unavailable") from None
            finally:
                read.setdefault("status", "bad_data")
                read["ms"] = round((monotonic() - started) * 1000, 2)
