"""Public capabilities only. stdio avoids listening sockets and browser credentials."""

import asyncio
from datetime import datetime
from typing import Annotated, Any

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from assistant.rag import search
from assistant.runtime.io import Java
from assistant.runtime.schema import City, Identifier, Memory, Plan, Turn
from assistant.runtime.tools import Evidence

server = FastMCP("ClimbHub Public", log_level="ERROR")
READ = ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
)
Query = Annotated[str, Field(min_length=1, max_length=200)]


def reader(client):
    return Java(client, Turn(message="公开只读查询"))


@server.tool(annotations=READ)
async def knowledge(
    query: Query,
    k: Annotated[int, Field(ge=1, le=5)] = 3,
    previous: Annotated[str, Field(max_length=100)] = "",
) -> dict[str, Any]:
    """检索攀岩教材。返回可追溯章节，不能据此确认营业、价格或票夹。"""
    if not query.strip():
        raise ValueError("请输入检索词")
    return {"citations": await asyncio.to_thread(search, query, k, previous=previous)}


@server.tool(annotations=READ)
async def gyms(
    city: City,
    at: datetime,
    minutes: Annotated[int, Field(ge=1, le=1440)] = 60,
    page: Annotated[int, Field(ge=1, le=8)] = 1,
    size: Annotated[int, Field(ge=1, le=25)] = 25,
    km: Annotated[float, Field(gt=0, le=5000)] | None = None,
) -> dict[str, Any]:
    """按北京时间查询公开场馆及设施、墙区、营业和最低在售单次票价。at 为不带时区的分钟。"""
    if (
        at.tzinfo
        or at.second
        or at.microsecond
        or at.hour * 60 + at.minute + minutes > 1440
    ):
        raise ValueError("需为同一天内的北京时间")
    plan = Plan(
        city=city, km=km, day=at.date(), start=at.hour * 60 + at.minute, minutes=minutes
    )
    async with httpx.AsyncClient(trust_env=False) as client:
        java = reader(client)
        now = datetime.fromisoformat((await java.get("public/clock"))["now"])
        evidence = Evidence(java, plan, now, Memory())
        venues = await evidence.read_page(page, size)
        return {"venues": [v.model_dump(mode="json") for v in venues],
                "hasMore": evidence.more, **plan.window()}


@server.tool(annotations=READ)
async def calendar(
    shop: Identifier, month: Annotated[str, Field(pattern=r"^20\d\d-(0[1-9]|1[0-2])$")]
) -> dict[str, Any]:
    """按公开门店编号和 YYYY-MM 返回当月排班、临时闭馆与换线时段。"""
    async with httpx.AsyncClient(trust_env=False) as client:
        rows = await reader(client).get(f"public/shops/{shop}/calendar", month=month)
        return {
            "calendar": [
                {
                    "date": r["date"],
                    "special": r["special"],
                    "status": r["status"],
                    "hours": r["hours"],
                    "events": [
                        {k: e[k] for k in ("wallId", "start", "end")}
                        for e in r["events"]
                    ],
                }
                for r in rows
            ]
        }


if __name__ == "__main__":
    server.run(transport="stdio")
