"""Optional process boundary for three public reads. No authority or client input selects a server."""

import asyncio
import os
import re
import sys
from contextlib import asynccontextmanager
from datetime import datetime
from time import monotonic

from assistant.runtime.harness import ms
from assistant.runtime.io import size
from assistant.runtime.schema import Fault

PUBLIC = {"gyms", "calendar", "knowledge"}


class RemoteReads:
    def __init__(self, java, session, trace):
        self.java = java
        self.session = session
        self.trace = trace

    async def call(self, name, **params):
        if name not in PUBLIC:
            raise Fault("denied")
        start = monotonic()
        item = {"tool": name, "ok": False}
        self.trace["requests"].append(item)
        try:
            async with asyncio.timeout(7):
                response = await self.session.call_tool(name, params)
            if response.isError or not isinstance(response.structuredContent, dict):
                raise Fault("mcp_response")
            data = response.structuredContent
            item["bytes"] = size(data)
            if item["bytes"] > 262144:
                raise Fault("too_large")
            item["ok"] = True
            return data
        finally:
            item["ms"] = ms(start)

    async def get(self, path, **params):
        if path == "public/shops":
            at = datetime.fromisoformat(params["at"])
            minutes = int(
                (datetime.fromisoformat(params["until"]) - at).total_seconds() / 60
            )
            page = await self.call(
                "gyms",
                city=params["city"],
                at=params["at"],
                minutes=minutes,
                page=params["page"],
                size=params["size"],
                km=params.get("km"),
            )
            if any(page.get(k) != params[k] for k in ("at", "until")):
                raise Fault("conflict")
            if type(page.get("hasMore")) is bool and "_page_info" in params:
                params["_page_info"]["more"] = page["hasMore"]
            return page["venues"]
        if match := re.fullmatch(r"public/shops/(\d+)/calendar", path):
            return (
                await self.call("calendar", shop=int(match[1]), month=params["month"])
            )["calendar"]
        # Confirmation is always a separate read against Java. Personal reads never
        # enter this object, even when the user opts in.
        if not re.fullmatch(
            r"public/(shops/\d+|products|campaigns)|shops/\d+/reviews", path
        ):
            raise Fault("denied")
        return await self.java.get(path, **params)


@asynccontextmanager
async def public_reads(java, trace):
    transport = os.getenv("CLIMBHUB_PUBLIC_TOOLS", "direct")
    trace["transport"] = transport
    if transport == "direct":
        yield java
        return
    if transport != "mcp":
        raise Fault("configuration")
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except ImportError as e:
        raise Fault("mcp_unavailable") from e
    start = monotonic()
    env = {
        k: v
        for k, v in os.environ.items()
        if k in {"CLIMBHUB_JAVA_URL", "CLIMBHUB_RAG_METHOD"}
    }
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "assistant.mcp_server"], env=env
    )
    # Exit the AnyIO session in the same task which created it. Propagate the
    # application failure only after closing both task groups.
    failure = None
    try:
        async with (
            stdio_client(params) as (read, write),
            ClientSession(read, write) as session,
        ):
            hello = await session.initialize()
            listing = (await session.list_tools()).tools
            if {t.name for t in listing} != PUBLIC or not all(
                t.annotations and t.annotations.readOnlyHint and t.outputSchema
                for t in listing
            ):
                raise Fault("mcp_catalog")
            trace["mcp"] = {
                "protocol": hello.protocolVersion,
                "tools": sorted(PUBLIC),
                "startupMs": ms(start),
                "requests": [],
            }
            try:
                yield RemoteReads(java, session, trace["mcp"])
            except Exception as error:  # noqa: BLE001 - re-raised unchanged after the SDK exits
                failure = error
    except (OSError, ExceptionGroup) as exc:
        raise Fault("mcp_unavailable") from exc
    if failure is not None:
        raise failure
