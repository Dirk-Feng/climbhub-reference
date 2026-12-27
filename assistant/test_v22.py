"""V2.2 integration contracts. Synthetic reads are separate from the frozen suites."""

import asyncio
from datetime import datetime
import json
import unittest
from unittest.mock import patch

import httpx

from assistant import copilot
from assistant.lab21.business import Fixture, PLAN, SINGLE, card
from assistant.runtime import harness
from assistant.runtime.api import app
from assistant.runtime.schema import Turn
from assistant.test_guide import QUESTION
from assistant.test_runtime import SECRET, Synthetic


class Recovery(unittest.IsolatedAsyncioTestCase):
    async def ask(self, version, message, memory=None, *, timeout=False):
        backend = Synthetic()
        if timeout:
            backend.special["public/shops/90"] = httpx.Response(408)
        async with httpx.AsyncClient(transport=httpx.MockTransport(backend)) as client:
            kwargs = dict(message=message, memory=memory or {})
            if version == 1:
                result = await harness.execute(Turn(**kwargs), client)
            else:
                result = await copilot.execute(copilot.Turn(**kwargs), client, rag=False)
        if timeout:
            self.assertEqual(1, backend.hits.count("public/shops/90"))
        return result

    async def test_timeout_keeps_only_user_constraints_then_rechecks(self):
        for version in (1, 2):
            with self.subTest(version=version):
                failed = await self.ask(version, QUESTION, timeout=True)
                self.assertEqual("timeout", failed["data"]["trace"]["status"])
                self.assertFalse(failed["data"]["candidates"])
                memory = failed["recovery"]
                self.assertFalse(memory.keys() & {"pay", "previous", "wall", "selected", "opted_in",
                                                 "previous_plan", "quoted_total", "grant"})
                for question, day, budget in [
                    ("必须有停车场。", "2026-06-11", 100),
                    ("预算改为80元。", "2026-06-11", 80),
                    ("改到后天下午。", "2026-06-12", 100),
                ]:
                    fixed = await self.ask(version, question, memory)
                    self.assertEqual(90, fixed["data"]["shopId"])
                    plan = fixed["memory"]["plan"]
                    self.assertEqual(("杭州", "V3", day, budget),
                                     (plan["city"], plan["grade"], plan["day"], plan["budget"]))
                    self.assertEqual(["public/clock", "public/shops", "public/shops/{id}"],
                                     [r["route"] for r in fixed["data"]["trace"]["reads"]])
                parking = await self.ask(version, "必须有停车场。", memory)
                self.assertEqual(["停车场"], parking["memory"]["plan"]["facilities"])
                remove = await self.ask(version, "取消停车要求。", parking["memory"])
                self.assertFalse(remove["memory"]["plan"].get("facilities"))
                self.assertEqual(100, remove["memory"]["plan"]["budget"])
                clear = await self.ask(version, "清空全部条件。", memory)
                self.assertFalse(clear["memory"].get("plan", {}).get("city"))
                fresh = await self.ask(version, "必须有停车场。")
                self.assertEqual("clarify", fresh["data"]["trace"]["status"])

    async def test_wallet_filter_is_an_intent_not_a_grant(self):
        v1 = Synthetic()
        v1.special["public/shops/90"] = httpx.Response(408)
        async with httpx.AsyncClient(transport=httpx.MockTransport(v1)) as client:
            first = await harness.execute(Turn(message=QUESTION + "只去我现有次卡能用的馆。",grant=SECRET),client)
            self.assertEqual("timeout", first["data"]["trace"]["status"])
            memory = first["recovery"]
            self.assertTrue(memory["plan"]["card"])
            v1.special.clear()
            v1.hits.clear()
            denied = await harness.execute(Turn(message="还要停车场",memory=memory),client)
            self.assertEqual("denied", denied["data"]["trace"]["status"])
            self.assertNotIn("guide/cards",v1.hits)
            again = await harness.execute(Turn(message="还要停车场",memory=memory,grant=SECRET),client)
            self.assertEqual(90,again["data"]["shopId"])
            self.assertIn("guide/cards",v1.hits)

        f = Fixture(1,[card("COUNT",[1])])
        f.rows[0]["facilities"] = ["停车场"]
        get = f.get
        f.get = lambda req: httpx.Response(408) if req.url.path.endswith("/shops/1") else get(req)
        first = await f.ask("杭州明天下午练抱石，只使用次数卡。")
        self.assertEqual("timeout",first["data"]["trace"]["status"])
        memory = first["recovery"]
        self.assertEqual(("required","COUNT"),(memory["pay"],memory["kind"]))
        self.assertNotIn("opted_in",memory)
        f.get = get
        reads = f.reads
        denied = await f.ask("必须有停车场",memory,grant=False)
        self.assertEqual("denied",denied["data"]["trace"]["status"])
        self.assertEqual(reads,f.reads)
        again = await f.ask("必须有停车场",memory,grant=True)
        self.assertEqual(1,again["data"]["candidates"][0]["remaining"])
        self.assertGreater(f.reads,reads)

    async def test_city_is_default_only_and_cannot_grant_access(self):
        f = Fixture(1, [card("COUNT", [1])])
        profile = {"enabled": True, "city": "杭州", "budget": 100}
        result = await f.ask("明天下午想找馆", grant=False, profile=profile)
        self.assertEqual(1, result["data"]["shopId"])
        self.assertFalse(result["memory"].get("plan", {}).get("city"))
        after = await f.ask("再查一次", result["memory"], grant=False)
        self.assertEqual("clarify", after["data"]["trace"]["status"])
        self.assertEqual(0, f.reads)
        draft = await f.ask("记住我常驻杭州，抱石V3")
        self.assertEqual("杭州", draft["data"]["suggestedProfile"]["city"])
        override = await f.ask(SINGLE, grant=False, profile=profile | {"city": "南京"})
        self.assertEqual("杭州", override["memory"]["plan"]["city"])

    async def test_revoke_clears_personal_plan_references(self):
        f = Fixture(2, [card("COUNT", [2])])
        prior = await f.ask(PLAN + "优先用我的次卡")
        self.assertTrue(prior["memory"]["previous_plan"])
        reads = f.reads
        revoked = await f.ask("撤销查询本人票卡的授权", prior["memory"])
        self.assertTrue(revoked["memory"]["revoked"])
        self.assertFalse(revoked["memory"].keys() & {"pay", "previous_plan", "quoted_total"})
        public = await f.ask("按原计划再排一次", revoked["memory"])
        self.assertEqual(reads, f.reads)
        self.assertTrue(all(s["cost"] == 90 for s in public["data"]["plan"]["sessions"]))


class Contract(unittest.IsolatedAsyncioTestCase):
    async def test_paging_header_is_per_date_and_distinguishes_full_last_page(self):
        for n in (25, 26, 200, 201):
            with self.subTest(n=n):
                f = Fixture(n)
                f.rows[-1]["facilities"] = ["停车场"]
                get = f.get

                def catalog(req):
                    result = get(req)
                    if req.url.path.endswith("/shops"):
                        self.assertEqual("true", req.url.params["compact"])
                        more = int(req.url.params["page"]) * 25 < n
                        result.headers["X-Has-More"] = str(more).lower()
                    return result

                f.get = catalog
                data = (await f.ask(PLAN + "必须有停车场"))["data"]
                scope = data["trace"]["scope"]
                self.assertEqual(n > 200, scope["truncated"])
                self.assertEqual([min(n, 200)] * 2, [d["scanned"] for d in scope["days"]])
                self.assertEqual([min((n + 24) // 25, 8)] * 2, [d["pages"] for d in scope["days"]])
                if n <= 200:
                    self.assertEqual([n, n], [v["shopId"] for v in data["plan"]["sessions"]])
                else:
                    self.assertEqual("partial", data["trace"]["status"])
                    self.assertIn("无法判断", data["answer"])
                    self.assertIsNone(data["plan"])

    async def test_v2_bridge_uses_server_clock_and_expiry(self):
        backend = Synthetic()
        headers = {"X-Guide-Now": "2026-06-10T10:00", "X-Guide-Budget-Ms": "7000"}
        async with (
            httpx.AsyncClient(transport=httpx.MockTransport(backend)) as java,
            httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as client,
        ):
            with (
                patch.object(app.state, "client", java, create=True),
                patch.object(app.state, "slots", asyncio.Semaphore(1), create=True),
            ):
                for expired in (True, False):
                    if expired:
                        headers["X-Guide-Deadline-Ms"] = "1700000000000"
                    else:
                        del headers["X-Guide-Deadline-Ms"]
                    response = await client.post("/v2/chat/stream", json={"message": SINGLE}, headers=headers)
                    trace = json.loads(response.text.splitlines()[-1])["data"]["trace"]
                    self.assertEqual("timeout" if expired else "ok", trace["status"])
                    self.assertEqual(0 if expired else 7000, trace["budgetMs"])
                    self.assertEqual([] if expired else ["public/shops", "public/shops/90"], backend.hits)
                    self.assertFalse(app.state.slots.locked())

    async def test_v2_cancellation_drains_reads(self):
        started = asyncio.Event()
        cancelled = asyncio.Event()

        async def stall(req):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        async with httpx.AsyncClient(transport=httpx.MockTransport(stall)) as client:
            task = asyncio.create_task(copilot.execute(copilot.Turn(message=SINGLE), client,
                                                       server_now=datetime(2026, 6, 10)))
            await asyncio.wait_for(started.wait(), 2)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertTrue(cancelled.is_set())
