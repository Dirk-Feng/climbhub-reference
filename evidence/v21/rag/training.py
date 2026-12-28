"""Exercise the actual offline assistant with two fictional, deterministic venues."""

import asyncio
import os
import sys
from pathlib import Path
from unittest.mock import patch

import httpx

from assistant.copilot import Turn, execute
from assistant.rag.guided import FIELDS, library

from .baseline import PROMPTS
from .study import save

BASE = "杭州周三、周五晚上安排两场训练，"
DATES = "杭州，周三周五晚上，抱石，我是V1新手。"
# Each tuple fixes an expected subject, chapter and *specific* relevant action.
# Neither relevance nor topic is inferred from a returned citation ID.
S = ("sloper", "寻找受力方向", "手掌和手指自然贴合圆面")
S2 = ("sloper", "用脚维持接触", "维持脚底压力")
P = ("pinch", "选择接触位置", "拇指能自然贴合")
P2 = ("pinch", "调整身体方向", "改变站脚位置或转髋")
W = ("swap", "并脚交接", "新脚踩到空位")
W2 = ("swap", "安排脚序", "提前换脚")
R = ("pacing", "标记快慢段落", "地面读线")
R2 = ("pacing", "用易线比较", "规划休息")
CASES = [
    [(PROMPTS[0], None), (DATES, [S, S2])],
    [(PROMPTS[1], None), (DATES, [W, W2])],
    [(PROMPTS[2], None), (DATES, [P, P2])],
    [
        (BASE + "第一场练捏点，第二场练换脚。", [P, W]),
        ("第一场改到周日下午，其余不变。", [W, P]),
        ("第二场改练圆包，其他不变。", [W, S]),
    ],
    [(BASE + "第一场练圆包，第二场练冰攀。", [S, None])],
    [(BASE + "想练冰攀。", [None, None])],
    [(BASE + "只练难度攀登，练耐力。", [R, R2])],
    [("杭州周三、周五晚上19:00到19:25安排两场练换脚。", [W, W2])],
]


def venue(i):
    return {
        "id": i,
        "city": "杭州",
        "name": f"课程演示馆{i}",
        "distanceKm": i,
        "facilities": [],
        "minPrice": 50,
        "status": "OPEN",
        "walls": [
            {
                "id": i,
                "sport": "抱石" if i == 1 else "难度",
                "style": "缓板" if i == 1 else "顶绳",
                "name": f"公开墙区{i}",
                "status": "OPEN",
                "lastReset": None,
            }
        ],
    }


def transport(request):
    path = request.url.path
    assert request.method == "GET" and "authorization" not in request.headers
    if path.endswith("clock"):
        return httpx.Response(200, json={"now": "2026-06-10T10:00"})
    if path.endswith("/shops"):
        return httpx.Response(200, json=[venue(1), venue(2)])
    if path.endswith("/reviews"):
        return httpx.Response(200, json={"groups": []})
    return httpx.Response(200, json=venue(int(path.rsplit("/", 1)[1])))


def check(data, expected):
    if expected is None:
        return ["expected_clarification"] if data["plan"] else []
    plan = data["plan"]
    if not plan or len(plan["sessions"]) != len(expected):
        return ["count"]
    by_id = {h["id"]: h for h in data["citations"]}
    errors = []
    for i, (session, want) in enumerate(
        zip(plan["sessions"], expected, strict=True), 1
    ):
        if want is None:
            if (
                session["citationId"]
                or session["supported"]
                or "资料不足" not in session["exercise"]
            ):
                errors.append(f"{i} unsupported")
            continue
        hit = by_id.get(session["citationId"])
        row = library().by_id.get(session["citationId"])
        if not hit or not row or any(hit[k] != row[k] for k in FIELDS):
            errors.append(f"{i} missing-original")
            continue
        doc, title, phrase = want
        if not (
            session["supported"]
            and doc == row["doc_id"]
            and session["topic"] == title == row["section"]
            and phrase in session["exercise"]
            and row["text"] == session["exercise"]
        ):
            errors.append(f"{i} wrong-exercise")
    return errors


async def collect(out):
    samples = []
    with patch.dict(
        os.environ,
        CLIMBHUB_MODEL_MODE="offline",
        CLIMBHUB_RAG_METHOD="lexical",
        CLIMBHUB_JAVA_URL="http://127.0.0.1:18740/api/",
    ):
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(transport)
        ) as client:
            for case, conversation in enumerate(CASES, 1):
                memory = {}
                for step, (message, expected) in enumerate(conversation, 1):
                    reply = await execute(Turn(message=message, memory=memory), client)
                    data = reply["data"]
                    memory = reply["memory"]
                    issues = check(data, expected)
                    samples.append(
                        {
                            "case": case,
                            "turn": step,
                            "message": message,
                            "expected": expected,
                            "errors": issues,
                            "answer": data["answer"],
                            "plan": data["plan"],
                            "citations": data["citations"],
                            "grounding": data["trace"].get("grounding"),
                        }
                    )
                    print(
                        case,
                        step,
                        issues,
                        [x["practice"] for x in data["plan"]["sessions"]][:1]
                        if data["plan"]
                        else data["answer"],
                    )
    save(out / "training.jsonl", samples)


if __name__ == "__main__":
    asyncio.run(collect(Path(sys.argv[1])))
