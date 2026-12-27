"""Measure actual HTTP requests, including canceled model calls. Never persist prompts."""

import asyncio
import json
from time import perf_counter

import httpx

from .world import BASE

LOCAL = "http://127.0.0.1:18748/v1/chat/completions"
TOOLS = {
    "knowledge",
    "find_gyms",
    "confirm_gym",
    "my_passes",
    "peer_samples",
    "market",
    "calendar",
    "discover",
}


def ms(start):
    return round((perf_counter() - start) * 1000, 2)


def envelope(payload):
    schema = payload.get("response_format", {}).get("json_schema", {})
    options = schema.get("schema", {}).get("properties", {}).get("tool", {}).get("enum", [])
    info = {}
    for message in reversed(payload.get("messages", [])):
        try:
            obj = json.loads(message["content"])
        except (KeyError, TypeError, ValueError):
            continue
        if isinstance(obj, dict) and "已有证据" in obj:
            info = obj
            break
    context = info.get("已有证据", {})
    return {
        "phase": "choose" if options else "other",
        "offered": [n for n in options if n in TOOLS],
        "pending": [n for n in info.get("当前缺少", []) if n in TOOLS],
        "candidates": [v["shop"] for v in context.get("候选", []) if type(v.get("shop")) is int],
        "temperature": payload.get("temperature"),
        "maxTokens": payload.get("max_tokens"),
    }


def measured_response(record, data):
    usage = data.get("usage") or {}
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    if cached is not None:
        usage["cached_tokens"] = cached
    record["usage"] = {
        name: usage[name]
        for name in ("prompt_tokens", "completion_tokens", "total_tokens", "cached_tokens")
        if type(usage.get(name)) is int and usage[name] >= 0
    } or None
    if record["phase"] != "choose":
        return
    message = data["choices"][0]["message"]
    action = json.loads(message["content"])
    name = action.get("tool")
    shop = action.get("shop")
    record["tool"] = name if name in TOOLS else "invalid"
    record["shop"] = shop if type(shop) is int or shop is None else "invalid"
    query = action.get("query")
    query_valid = query is None or (
        isinstance(query, str) and len(query) <= 120 and (not query or name == "knowledge")
    )
    record["queryLength"] = len(query) if isinstance(query, str) else None
    record["shapeOK"] = set(action) - {"query"} == {"tool", "shop"} and query_valid


class Wire:
    def __init__(self, world, local=None):
        self.world, self.local = world, local
        self.requests = []
        self.start = perf_counter()

    async def route(self, request):
        if str(request.url).startswith(BASE):
            return self.world.read(request)
        if (
            not self.local
            or str(request.url) != LOCAL
            or request.method != "POST"
            or request.headers.get("authorization")
            or self.world.grant
            and self.world.grant.encode() in request.content
        ):
            return httpx.Response(403)
        started = perf_counter()
        record = dict(
            envelope(json.loads(request.content)),
            inputBytes=len(request.content),
            startedMs=ms(self.start),
            status="pending",
            usage=None,
        )
        self.requests.append(record)
        try:
            async with self.local.stream(
                "POST", LOCAL, content=request.content, headers={"Content-Type": "application/json"}
            ) as reply:
                record["status"] = reply.status_code
                content = bytearray()
                async for part in reply.aiter_bytes(16384):
                    content.extend(part)
                    if len(content) > 65536:
                        break
            record["receivedMs"] = ms(self.start)
            if reply.status_code == 200:
                try:
                    measured_response(record, json.loads(content))
                except (KeyError, ValueError, TypeError, IndexError, AttributeError):
                    record["unparsed"] = True
            return httpx.Response(reply.status_code, content=bytes(content))
        except (httpx.HTTPError, asyncio.CancelledError) as ex:
            record["status"] = type(ex).__name__
            raise
        finally:
            record["ms"] = ms(started)
