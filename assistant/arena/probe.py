"""Controlled omission using a synthetic provider, V2 action protocol and real Java."""
import asyncio
import json
from unittest.mock import patch

import httpx

from .fixtures import Snapshot
from .runner import STRATEGIES, model_env


async def omission(client):
    from assistant.copilot import execute, Turn
    from assistant.copilot.provider import Reading

    q = "杭州明天下午找抱石馆。"
    results = []
    for strategy in STRATEGIES:
        selections = []

        async def synthetic(self, messages, output, tools=None):
            """Deliberately seek corroboration independent of extracted intent."""
            if not tools:
                return [], Reading(task="search", city="杭州", sport="抱石",
                                   facilities=[], interests=[], windows=[]), {}
            names = {t["function"]["name"] for t in tools}
            info = json.loads(messages[-1]["content"])
            if "find_gyms" in info["当前缺少"]:
                name, params = "find_gyms", {}
            elif "peer_samples" in names and "peer_samples" not in selections:
                name, params = "peer_samples", {"shop": None}
            elif "discover" in names and "peer_samples" in info.get("可发现", []):
                name, params = "discover", {"names": ["peer_samples"]}
            else:
                name, params = "confirm_gym", {"shop": None}
            selections.append(name)
            return [{"function": {"name": name, "arguments": json.dumps(params)}}], None, {}

        # Replace the provider before switching the adapter; no key or remote request.
        with patch("assistant.copilot.provider.Live.request", synthetic), model_env("live", "synthetic"):
            data = (await execute(Turn(message=q, strategy=strategy), client))["data"]
        trace = data["trace"]
        results.append(dict(
            strategy=strategy, status=trace["status"], shop=data["shopId"],
            selections=selections, offered=[r["tools"] for r in trace["model"]],
            phases=[r["phase"] for r in trace["model"]], fallback=trace.get("fallback"),
            schemaBytes=trace["schemaBytes"], messageBytes=sum(r["inputBytes"] for r in trace["model"]),
            reviewInAnswer="有效评价" in data["answer"], tools=trace["calls"], ms=trace["ms"],
        ))
    return dict(simulation="synthetic provider; Java public reads; no provider network call",
                input=q, requestedEvidence="peer_samples", rows=results)


async def main():
    async with httpx.AsyncClient(trust_env=False, timeout=10) as public:
        snap = Snapshot(public)
        await snap.check_seed()
        async with httpx.AsyncClient(transport=httpx.MockTransport(snap.read), trust_env=False) as client:
            result = await omission(client)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
