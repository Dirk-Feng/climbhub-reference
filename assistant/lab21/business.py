"""Offline transport probes. Reuse the exact public contract on either side of a checkout."""

import asyncio
import json
import os

import httpx

from assistant.copilot import Turn, execute


def card(kind, shops, n=2, **updates):
    return {
        "type": kind,
        "key": kind + str(shops[0]),
        "shopIds": shops,
        "remaining": None if kind == "TIME" else n,
        "expiresAt": "2026-07-01T00:00",
    } | updates


def venue(i):
    return {
        "id": i,
        "name": f"练习馆{i}",
        "city": "杭州",
        "distanceKm": i,
        "facilities": [],
        "status": "OPEN",
        "minPrice": 90,
        "walls": [
            {
                "id": i,
                "name": "练习区",
                "style": "缓板",
                "sport": "抱石",
                "status": "OPEN",
                "lastReset": None,
            }
        ],
    }


class Fixture:
    def __init__(self, n, cards=()):
        self.rows = [venue(i + 1) for i in range(n)]
        self.cards = cards
        self.pages = []
        self.reads = 0

    def get(self, request):
        path = request.url.path
        q = request.url.params
        assert ("authorization" in request.headers) == path.endswith("benefits")
        if path.endswith("clock"):
            value = {"now": "2026-06-10T10:00"}
        elif path.endswith("benefits"):
            self.reads += 1
            value = self.cards(q["at"]) if callable(self.cards) else self.cards
        elif path.endswith("/shops"):
            page, size = int(q["page"]), int(q["size"])
            self.pages.append(page)
            value = self.rows[(page - 1) * size : page * size]
            if q.get("facility"):
                value = [
                    s
                    for s in self.rows
                    if set(q["facility"].split(",")) <= set(s["facilities"])
                ][(page - 1) * size : page * size]
        elif path.endswith("/reviews"):
            value = {"groups": []}
        else:
            value = self.rows[int(path.split("/")[-1]) - 1]
        return httpx.Response(200, json=value)

    async def ask(self, message, memory=None, grant=True, **kwargs):
        async with httpx.AsyncClient(transport=httpx.MockTransport(self.get)) as c:
            return await execute(
                Turn(
                    message=message,
                    memory=memory or {},
                    grant="x" * 40 if grant else None,
                    **kwargs,
                ),
                c,
                rag=False,
            )


SINGLE = "杭州明天下午"
PLAN = "杭州周四、周五下午安排两场训练，"
REQUIRE = "只去我的次数卡能用的馆。"


def report(result):
    d, m = result["data"], result["memory"]
    t = d["trace"]
    rows = d["plan"]["sessions"] if d["plan"] else d["candidates"][:1]
    return {
        "status": t["status"],
        "pay": m.get("pay", "off"),
        "kind": m.get("kind", "ANY"),
        "visits": [
            (s.get("shopId", s.get("id")), s["payment"], s["cost"]) for s in rows
        ],
        "scope": t.get("scope"),
        "allocations": t.get("allocations"),
        "answer": d["answer"][:145],
    }


async def probe():
    for prefix in (SINGLE, PLAN):
        for word in ("次卡", "次数卡"):
            message = prefix + REQUIRE.replace("次数卡", word)
            yield dict(
                message=message,
                wallet="TIME",
                **report(await Fixture(1, [card("TIME", [1])]).ask(message)),
            )
        for n in (8, 9, 25, 26, 50, 100, 180, 220):
            for i in sorted({1, 8, min(9, n), n // 2, n}):
                demo = Fixture(n, [card("COUNT", [i])])
                message = prefix + "只去我的次卡能用的馆。"
                data = report(await demo.ask(message))
                yield dict(message=message, n=n, eligible=i, pages=demo.pages, **data)
        for reason in ("closed", "reset", "facility", "price"):
            demo = Fixture(100)
            message = prefix
            for s in demo.rows[:-1]:
                if reason == "closed":
                    s["status"] = "CLOSED"
                if reason == "reset":
                    s["walls"][0]["status"] = "RESET"
            if reason == "facility":
                demo.rows[-1]["facilities"] = ["停车场"]
                message += "必须有停车场"
            if reason == "price":
                demo.rows[-1]["minPrice"] = 30
                message += "单次票不超过40元"
            yield dict(
                message=message,
                n=100,
                eligible=100,
                reason=reason,
                **report(await demo.ask(message)),
            )


async def main():
    os.environ["CLIMBHUB_MODEL_MODE"] = "offline"
    async for data in probe():
        print(json.dumps(data, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
