"""Paired skills on/off. Uses synthetic Java and either no provider or a real loopback server."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from unittest.mock import patch

import httpx

from assistant.arena21.transport import envelope, measured_response
from assistant.copilot import Turn, execute
from assistant.lab21.business import Fixture, card

# Target = task, mandatory tool set, optional technical source, preferred shop.
CASES = [
    ("并脚换脚时大脚点怎么选？", "knowledge", {"knowledge"}, "swap", None),
    (
        "杭州明天下午想练抱石，最好能停车，想听岩友评价。",
        "search",
        {"find_gyms", "confirm_gym", "peer_samples"},
        None,
        2,
    ),
    (
        "杭州周四和周五下午练两场捏点，优先使用我的次卡，新增总预算90元",
        "plan",
        {"knowledge", "find_gyms", "my_passes", "confirm_gym"},
        "pinch",
        None,
    ),
    (
        "杭州明天下午想找抱石馆练圆包握持，最好停车，顺便教我该怎么练。",
        "joint",
        {"find_gyms", "knowledge", "confirm_gym"},
        "sloper",
        2,
    ),
]


async def paired(model, output):
    with (
        output.open("x") as stream,
        patch.dict(
            os.environ,
            CLIMBHUB_MODEL_MODE=model,
            CLIMBHUB_RAG_METHOD="lexical",
            CLIMBHUB_PUBLIC_TOOLS="direct",
            CLIMBHUB_MODEL_URL="http://127.0.0.1:18748/v1/chat/completions",
        ),
    ):
        async with httpx.AsyncClient(timeout=20, trust_env=False) as server:
            for i, (q, task, needs, doc, shop) in enumerate(CASES):
                for enabled in (True, False) if i % 2 else (False, True):
                    f = Fixture(2, [card("COUNT", [1], 1)])
                    f.rows[1]["facilities"] = ["停车场"]

                    requests = []

                    async def wire(request, fixture=f, records=requests):
                        if request.url.path.startswith("/api/"):
                            return fixture.get(request)
                        assert str(request.url) == os.environ["CLIMBHUB_MODEL_URL"]
                        payload = json.loads(request.content)
                        record = envelope(payload)
                        record["shopsAllowed"] = payload["response_format"][
                            "json_schema"
                        ]["schema"]["properties"]["shop"]["enum"]
                        records.append(record)
                        response = await server.post(str(request.url), json=payload)
                        record["status"] = response.status_code
                        if response.status_code == 200:
                            try:
                                measured_response(record, response.json())
                            except (
                                ValueError,
                                TypeError,
                                KeyError,
                                IndexError,
                                AttributeError,
                            ):
                                record["unparsed"] = True
                        return response

                    with patch.dict(
                        os.environ, CLIMBHUB_SKILLS="on" if enabled else "off"
                    ):
                        async with httpx.AsyncClient(
                            transport=httpx.MockTransport(wire)
                        ) as client:
                            r = await execute(
                                Turn(
                                    message=q,
                                    grant="y" * 42 if "my_passes" in needs else None,
                                ),
                                client,
                            )
                    data = r["data"]
                    t = data["trace"]
                    actions = [c["name"] for c in t["calls"] if c["status"] == "ok"]
                    cited = [s["doc_id"] for s in data["citations"]]
                    plan = data["plan"]
                    ok = (
                        t["status"] == "ok"
                        and t["task"] == task
                        and needs <= set(actions)
                        and (not doc or doc in cited)
                        and (not shop or data["shopId"] == shop)
                        and (
                            task != "plan"
                            or plan
                            and plan["total"] == 90
                            and len(plan["sessions"]) == 2
                            and all(
                                (s.get("citationId") or "").startswith("pinch-")
                                for s in plan["sessions"]
                            )
                        )
                    )
                    item = {
                        "question": q,
                        "mode": model,
                        "enabled": enabled,
                        "skills": t["skills"],
                        "expected": sorted(needs),
                        "actions": actions,
                        "extra": len(actions) - len(set(actions) & needs),
                        "docs": cited,
                        "chosen": data["shopId"],
                        "passed": bool(ok),
                        "answer": data["answer"],
                        "plan": plan,
                        "status": t["status"],
                        "fallback": t.get("fallback"),
                        "ms": t["ms"],
                        "contextBytes": t["contextBytes"],
                        "stages": t["model"],
                        "requests": requests,
                        "usage": t.get("usage"),
                    }
                    print(json.dumps(item, ensure_ascii=False), file=stream, flush=True)
                    print(
                        task,
                        model,
                        enabled,
                        bool(ok),
                        t.get("fallback"),
                        t["ms"],
                        flush=True,
                    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=("offline", "local"), default="offline")
    p.add_argument("output", type=Path)
    args = p.parse_args()
    asyncio.run(paired(args.mode, args.output))
