"""Run instead of the regular assistant briefly, on its reserved loopback port.
Shorten the real single-shop request deadline. Never replace Java or Python replies.
"""
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path

import httpx
import uvicorn
from assistant.runtime.api import app, lifespan
from assistant.test_guide import QUESTION

OUT = Path(os.environ["CH_ACCEPTANCE_DIR"]) / "recovery.json"


async def main():
    armed = False

    async def expire(request):
        nonlocal armed
        if armed and request.url.path == "/api/public/shops/1":
            armed = False
            request.headers["X-Guide-Read-Until-Ms"] = "1700000000000"

    @asynccontextmanager
    async def instrumented(application):
        async with lifespan(application):
            application.state.client.event_hooks["request"].append(expire)
            yield

    app.router.lifespan_context = instrumented
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=18741,
                                           access_log=False, log_level="warning"))
    task = asyncio.create_task(server.serve())
    records = []
    try:
        async with asyncio.timeout(15):
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("助手未启动")
                await asyncio.sleep(.05)
        async with httpx.AsyncClient(trust_env=False, timeout=35) as client:
            for version in (1,2):
                armed = True
                conversation = None
                for port,question in [(18740,QUESTION), (18744,"必须有停车场。")]:
                    result = await client.post(f"http://127.0.0.1:{port}/api/chat",
                        json=dict(version=version, message=question, conversationId=conversation))
                    data = result.raise_for_status().json()
                    trace = data["trace"]
                    records.append(dict(version=version, traceId=trace["id"], status=trace["status"],
                                        instance=trace["instance"], reads=trace["reads"],
                                        shop=data["shopId"], answer=data["answer"]))
                    OUT.write_text(json.dumps(records,ensure_ascii=False,indent=2)+"\n")
                    assert not armed
                    if not conversation:
                        assert trace["status"] == "timeout" and not data["candidates"]
                        assert any(r.get("http")==408 for r in trace["reads"])
                        conversation = data["conversationId"]
                    else:
                        assert conversation == data["conversationId"]
                        assert trace["status"] == "ok" and data["shopId"] == 2
                        assert "2026-06-11" in data["answer"] and "100" in data["answer"]
                        assert any(r["route"]=="public/shops/{id}" and r["status"]=="ok"
                                   for r in trace["reads"])
                print(f"PASS V{version} Java A -> single-shop HTTP 408 -> Java B parking replan")
    finally:
        server.should_exit = True
        await task


if __name__=="__main__":
    if not __debug__ or os.environ.get("CH_RUNTIME_ROOT")!=str(Path.cwd()):
        raise SystemExit("使用 ./demo recovery --yes")
    asyncio.run(main())
