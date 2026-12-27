"""Only typed read-only paths on the reference service, with bounded, cancellable I/O."""

import asyncio
import json
import os
import re

import httpx

from .schema import Fault


def size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode())


async def receive(client, method, url, limit, **kwargs):
    async with client.stream(method, url, **kwargs) as response:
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

    async def get(self, path, **params):
        headers = {"X-Request-Id": self._turn.traceId}
        if path in ("guide/cards", "guide/benefits"):
            if not self._turn.grant or set(params) != {"at"}:
                raise Fault("denied")
            headers["Authorization"] = "Bearer " + self._turn.grant.get_secret_value()
        elif not re.fullmatch(
            r"public/(clock|shops(/\d+(/calendar)?)?|campaigns|products)|shops/\d+/reviews", path
        ):
            raise Fault("denied")
        for attempt in range(2):
            try:
                self.requests += 1
                data, response = await asyncio.wait_for(
                    receive(
                        self._client, "GET", self._url + path, 256 * 1024, headers=headers, params=params
                    ),
                    2.0,
                )
                if trace := response.get("X-Request-Id"):
                    if re.fullmatch("[a-fA-F0-9-]{36}", trace):
                        self.linked.append(trace)
                if path in ("guide/cards", "guide/benefits"):
                    instance = response.get("X-Guide-Instance")
                    if instance in ("18740", "18744"):
                        self.pass_instance = instance
                return data
            except (httpx.TimeoutException, asyncio.TimeoutError):
                raise Fault("timeout") from None
            except (httpx.HTTPError, Fault) as exc:
                if isinstance(exc, Fault) and str(exc) != "unavailable":
                    raise
                if attempt:
                    raise Fault("unavailable") from None
                self.retries += 1
                await asyncio.sleep(0.04)
