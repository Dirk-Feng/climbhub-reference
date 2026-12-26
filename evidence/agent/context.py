"""Public, deterministic probes for information loss. No model endpoint and no login."""
import asyncio
import json
from datetime import datetime

import httpx
from pydantic import TypeAdapter

from assistant.runtime.constraints import extract
from assistant.runtime.harness import execute
from assistant.runtime.io import Java, size
from assistant.runtime.policy import Offline, tool
from assistant.runtime.schema import Memory, Turn
from assistant.runtime.tools import Evidence, Venue
from evidence.agent.cases import CASES


class ExtraRead(Offline):
    """A synthetic planner wants extra corroboration even if the extractor missed a cue."""

    async def choose(self, messages, definitions, evidence):
        calls, reply, usage = await super().choose(messages, definitions, evidence)
        available = {item["function"]["name"] for item in definitions}
        if calls and evidence.ranked and "peer_samples" in available:
            calls.append(tool("peer_samples", {"id": evidence.ranked[0][0].id}))
        return calls, reply, usage


async def probe(client):
    message = "杭州明天下午抱石，想听听大家怎么说"
    java = Java(client, Turn(message=message))
    clock = await java.get("public/clock")
    assert clock["fixed"] and clock["now"].startswith("2026-06-10T10:00")
    now = datetime.fromisoformat(clock["now"])
    plan = extract([], message, now)
    raw = await java.get("public/shops", city=plan.city, page=1, size=25, **plan.window())
    facts = Evidence(java, plan, now, Memory())
    facts.apply("find_gyms", None, TypeAdapter(list[Venue]).validate_python(raw))
    summary = facts.public_summary()
    assert summary["ranked"] and "reviews" in plan.preferences
    original = {row["id"]: row for row in raw}
    for item in summary["ranked"]:
        row = original[item["id"]]
        assert item["price"] == row["minPrice"] and item["km"] == row["distanceKm"]
    disclosure = {
        "publicPageBytes": size(raw), "summaryBytes": size(summary),
        "rawRows": len(raw), "retainedCandidates": len(summary["ranked"]),
        "priceAndDistancePreserved": True,
        "facilityLabelsBefore": sum(len(original[r["id"]]["facilities"]) for r in summary["ranked"]),
        "facilityLabelsAfter": sum(len(r["facilities"]) for r in summary["ranked"]),
    }
    # Control the missing interest explicitly. The normal input should improve as
    # language coverage grows, without removing the tool-discovery stress test.
    stages = {}
    for treatment, query, provider in (
        ("normal", message, Offline()),
        ("omittedCue", message.partition("，")[0], ExtraRead()),
    ):
        stages[treatment] = {}
        for strategy in ("dynamic", "full"):
            result = await execute(Turn(message=query, strategy=strategy), client, provider=provider)
            data = result["data"]
            assert data["shopId"] and data["trace"]["status"] == "ok"
            stages[treatment][strategy] = {
                "input": query, "shop": data["shopId"], "evidenceForFeedback": "有效评价" in data["answer"],
                "schemaBytes": data["trace"]["schemaBytes"],
                "tools": [t["name"] for t in data["trace"]["calls"]],
            }
            assert stages[treatment][strategy]["evidenceForFeedback"] == (
                treatment == "normal" or strategy == "full"
            )

    turns = next(case.turns for case in CASES if case.name == "summary-over-six")
    memory = {}
    for question in turns[:-1]:
        memory = (await execute(Turn(message=question, memory=memory), client, provider=Offline()))["memory"]
    context = {}
    for mode, state in (("recentOnly", {"history": list(turns[-7:-1])}), ("summary", {"memory": memory})):
        result = await execute(Turn(message=turns[-1], **state), client, provider=Offline())
        data = result["data"]
        context[mode] = {"stateBytes": size(state), "shop": data["shopId"], "conditions": data["conditions"]}
    assert context["summary"]["shop"] == 2 and context["recentOnly"]["shop"] != 2
    return {"mode": "offline, synthetic optional tool decision, real Java", "projection": disclosure,
            "question": message, "optionalTool": stages, "history": context}


if __name__ == "__main__":
    async def main():
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=10) as client:
            print(json.dumps(await probe(client), ensure_ascii=False, indent=2))

    if not __debug__:
        raise SystemExit("Assertions required")
    asyncio.run(main())
