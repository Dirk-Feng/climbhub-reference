"""Independent SDK client. Compare decoded structured content to direct calls."""

import asyncio
import json
import os
import sys
from datetime import datetime
from time import perf_counter

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import mcp_server as direct


async def main():
    env = {
        k: v
        for k, v in os.environ.items()
        if k in {"CLIMBHUB_JAVA_URL", "CLIMBHUB_RAG_METHOD"}
    }
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "assistant.mcp_server"], env=env
    )
    start = perf_counter()
    async with (
        stdio_client(params) as (read, write),
        ClientSession(read, write) as session,
    ):
        hello = await session.initialize()
        tools = (await session.list_tools()).tools
        assert {t.name for t in tools} == {"knowledge", "gyms", "calendar"}
        result = {
            "protocol": hello.protocolVersion,
            "startupMs": round((perf_counter() - start) * 1000, 2),
            "tools": {},
        }
        for tool in tools:
            assert tool.annotations.readOnlyHint and tool.outputSchema
            inputs = tool.inputSchema["properties"]
            assert "grant" not in inputs and "token" not in inputs
            valid, bad = {
                "knowledge": (
                    {"query": "缓板脚法", "k": 2},
                    {"query": "攀岩", "k": 20},
                ),
                "gyms": (
                    {"city": "杭州", "at": "2026-06-11T15:00"},
                    {"city": "杭州", "at": "bad-date"},
                ),
                "calendar": (
                    {"shop": 1, "month": "2026-06"},
                    {"shop": -1, "month": "2026-06"},
                ),
            }[tool.name]
            assert set(valid) <= inputs.keys()
            started = perf_counter()
            got = await session.call_tool(tool.name, valid)
            elapsed = perf_counter() - started
            assert not got.isError and got.structuredContent
            before = perf_counter()
            args = valid.copy()
            if tool.name == "gyms":
                args["at"] = datetime.fromisoformat(args["at"])
            expected = await getattr(direct, tool.name)(**args)
            direct_elapsed = perf_counter() - before
            assert got.structuredContent == expected
            assert (await session.call_tool(tool.name, bad)).isError
            result["tools"][tool.name] = {
                "properties": list(inputs),
                "equal": True,
                "invalidRejected": True,
                "directMs": round(direct_elapsed * 1000, 2),
                "stdioMs": round(elapsed * 1000, 2),
            }
        assert (await session.call_tool("my_passes", {})).isError
        result["privateRejected"] = True
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("请开启 Python 断言")
    asyncio.run(main())
