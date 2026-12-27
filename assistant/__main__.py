"""Run the local guide, exercise the new runtime, or replay the frozen v1 behavior."""

import asyncio
import json
import sys

import httpx
import uvicorn

from .runtime.harness import execute
from .runtime.policy import Live, Offline
from .runtime.schema import Turn

QUESTION = "我在杭州，抱石 V3，明天下午想练静态平衡，预算 100 元以内，最近换过线更好。只推荐一家。"


async def probe(kind):
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=15) as client:
        return (
            await execute(
                Turn(message=QUESTION), client, provider=Live(client) if kind == "live" else Offline()
            )
        )["data"]


if __name__ == "__main__":
    if len(sys.argv) == 1:
        uvicorn.run(
            "assistant.runtime.api:app",
            host="127.0.0.1",
            port=18741,
            access_log=False,
            log_level="warning",
        )
    elif sys.argv[1:] in (["smoke"], ["live"], ["baseline"]):
        if sys.argv[1] == "baseline":
            from .guide import chat
            from .model import Offline as Baseline

            result = chat(QUESTION, model=Baseline())
        else:
            result = asyncio.run(probe(sys.argv[1]))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(0 if result["shopId"] and result["trace"]["status"] == "ok" else 1)
    else:
        sys.exit("Usage: python3 -m assistant [smoke|live|baseline]")
