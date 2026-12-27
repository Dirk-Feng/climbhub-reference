"""Paired long-turn context + public MCP observations. All user facts are synthetic."""

import argparse
import asyncio
import json
import os
from unittest.mock import patch

import httpx

from assistant.copilot import Turn, execute
from assistant.lab21.business import Fixture, card, report

DIALOGUE = [
    "杭州明天下午找抱石馆，必须有淋浴，单次票不超过100元",
    "希望有咖啡",
    "看看上一家",
    "换一家",
    "只用次数卡",
    "改用时间卡",
    "取消用卡条件",
    "票价放宽到110元",
    "取消预算限制",
    "优先用我的次卡",
    "杭州周四和周五晚上练两场换脚，总预算120元",
    "第二场挪到周六下午，其他不变",
    "只用次数卡",
    "改成优先用次数卡",
    "额外总预算改为80元",
    "总预算改成100元",
    "换脚时怎么避免踩空？",
    "回到原来的计划，第一场改到周三晚上",
    "取消用卡条件",
    "取消预算限制",
    "必须有停车场",
    "不用停车场了",
    "改用时间卡",
    "按原计划重新查询",
    "撤销授权",
    "只用我的次卡",
    "取消用卡条件",
    "重查一次",
]


async def conversation(context):
    f = Fixture(3, [card("COUNT", [1], 1), card("TIME", [3])])
    f.rows[0]["facilities"] = ["咖啡", "淋浴"]
    f.rows[1]["facilities"] = ["停车场", "淋浴"]
    f.rows[2]["facilities"] = ["淋浴"]
    profile = {"enabled": True, "parking": True, "budget": 85}
    memory = {}
    for i, text in enumerate(DIALOGUE, 1):
        if i == 24:
            f.rows[2]["status"] = "CLOSED"
        before = f.reads
        async with httpx.AsyncClient(transport=httpx.MockTransport(f.get)) as client:
            r = await execute(
                Turn(
                    message=text,
                    history=DIALOGUE[max(0, i - 7) : i - 1],
                    memory=memory,
                    profile=profile,
                    grant="x" * 40 if i <= 25 else None,
                ),
                client,
                context=context,
            )
        memory = r["memory"]
        d = r["data"]
        trace = d["trace"]
        yield dict(
            context=context,
            turn=i,
            q=text,
            bytes=trace["contextBytes"],
            memoryBytes=trace["summaryBytes"],
            read=f.reads - before,
            conditions=d["conditions"],
            memory=memory,
            **report(r),
        )


async def transports():
    tests = [
        "怎么用拇指练捏点？",
        "杭州明天下午找抱石馆，看看营业日历",
        "杭州周四和周五下午两场换脚训练",
    ]
    async with httpx.AsyncClient(trust_env=False) as client:
        for q in tests:
            for method in ["direct", "mcp"]:
                with patch.dict(os.environ, CLIMBHUB_PUBLIC_TOOLS=method):
                    r = await execute(Turn(message=q), client)
                    data = r["data"]
                    yield {
                        "question": q,
                        "transport": method,
                        "trace": data["trace"],
                        "answer": data["answer"],
                        "plan": data["plan"],
                        "candidates": data["candidates"],
                        "sources": [s["id"] for s in data["citations"]],
                    }


async def main(mode):
    os.environ.update(
        CLIMBHUB_MODEL_MODE="offline",
        CLIMBHUB_RAG_METHOD="lexical",
        CLIMBHUB_PUBLIC_TOOLS="direct",
    )
    for stream in (
        [transports()]
        if mode == "transport"
        else [conversation(c) for c in ["recent", "mixed", "summary", "selective"]]
    ):
        async for row in stream:
            print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["transport", "conversation"])
    asyncio.run(main(parser.parse_args().mode))
