"""V2 policy tests using independent, small public and private snapshots."""

import asyncio
import json
import os
import unittest
from unittest.mock import patch

import httpx

from assistant.copilot import Turn, execute
from assistant.copilot.provider import local_url
from assistant.copilot.skills import discover, load
from assistant.runtime.schema import Fault

GRANT = "a" * 43
QUESTION = (
    "我在杭州，周三、周五晚上和周末下午练两到三次脚法，优先用我的次卡，总预算100元。"
)


class CopilotTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        env = patch.dict(
            os.environ,
            {
                "CLIMBHUB_MODEL_MODE": "offline",
                "CLIMBHUB_RAG_METHOD": "lexical",
                "CLIMBHUB_JAVA_URL": "http://127.0.0.1:18740/api/",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        self.count = 1
        self.reads = []
        self.bad = False
        self.provider = []
        self.client = httpx.AsyncClient(transport=httpx.MockTransport(self.serve))
        self.addAsyncCleanup(self.client.aclose)

    def shops(self):
        return [
            {
                "id": i,
                "city": "杭州",
                "name": "演示馆" + str(i),
                "distanceKm": i,
                "facilities": ["停车场"] if i == 2 else [],
                "minPrice": 78 + 10 * i,
                "status": "OPEN",
                "walls": [
                    {
                        "id": i,
                        "sport": "抱石",
                        "style": "缓板",
                        "name": "墙" + str(i),
                        "status": "OPEN",
                        "lastReset": None,
                    }
                ],
            }
            for i in (1, 2)
        ]

    def serve(self, r):
        path = r.url.path
        if path == "/model":
            self.assertNotIn(GRANT, r.content.decode())
            data = json.loads(r.content)
            self.provider.append(data)
            reply = self.model(data)
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": reply, "finish_reason": "stop"}],
                    "usage": {
                        "prompt_tokens": 15,
                        "completion_tokens": 3,
                        "total_tokens": 18,
                        "prompt_tokens_details": {"cached_tokens": 4},
                    },
                },
            )
        self.assertEqual(r.method, "GET")
        self.reads.append(path)
        if path == "/api/guide/benefits":
            self.assertEqual(r.headers.get("Authorization"), "Bearer " + GRANT)
            value = (
                [
                    {
                        "type": "COUNT",
                        "shopIds": [2],
                        "key": "never-expose",
                        "remaining": self.count,
                        "expiresAt": "2026-07-10T19:00",
                    }
                ]
                if self.count
                else []
            )
        else:
            self.assertNotIn("authorization", r.headers)
            if path.endswith("clock"):
                value = {"now": "2026-06-10T10:00"}
            elif path.endswith("/shops"):
                value = self.shops()
            elif path.endswith("reviews"):
                value = {
                    "groups": [
                        {"samples": 3, "discipline": "BOULDER", "tags": {"静态平衡": 1}}
                    ]
                }
            else:
                value = self.shops()[int(path[-1]) - 1]
                if self.bad:
                    self.bad = False
                    value["minPrice"] += 1
        return httpx.Response(200, json=value)

    async def ask(self, text, previous=None, **kwargs):
        result = await execute(
            Turn(message=text, memory=previous["memory"] if previous else {}, **kwargs),
            self.client,
        )
        s = json.dumps(result)
        self.assertNotIn(GRANT, s)
        self.assertNotIn("never-expose", s)
        return result

    def test_skills_by_metadata_and_local_only(self):
        self.assertEqual(
            set(discover()), {"training-plan", "gym-comparison", "climbing-technique"}
        )
        self.assertIn("逐日", load("training-plan"))
        with self.assertRaises(KeyError):
            load("../../etc")
        with (
            patch.dict(os.environ, CLIMBHUB_MODEL_URL="https://example.org/model"),
            self.assertRaises(Fault),
        ):
            local_url()

    async def test_joint_and_shared_allowance(self):
        r = await self.ask(QUESTION, grant=GRANT, strategy="discover")
        plan = r["data"]["plan"]
        self.assertEqual(plan["total"], 88)
        self.assertEqual(sorted(v["cost"] for v in plan["sessions"]), [0, 88])
        self.assertEqual(len({s["citationId"] for s in plan["sessions"]}), 2)
        self.assertNotIn("remaining", json.dumps(r["memory"]))
        self.assertIn("discover", [c["name"] for c in r["data"]["trace"]["calls"]])
        self.count = 0
        none = await self.ask("我的卡余次变了，重新核对。", r, grant=GRANT)
        self.assertEqual(none["data"]["trace"]["status"], "none")
        again = await self.ask("取消预算限制", none, grant=GRANT)
        self.assertEqual(again["data"]["plan"]["total"], 264)
        change = await self.ask("第三次改到周日，其他不要变。", again, grant=GRANT)
        self.assertEqual(change["data"]["plan"]["sessions"][-1]["date"], "2026-06-14")

    async def test_negation_scope_and_invalid_edit(self):
        r = await self.ask("我在杭州，周三周五晚上练两次静态平衡，避开大仰角")
        self.assertNotIn("仰角", r["memory"]["topics"])
        self.assertTrue(r["memory"]["plan"]["avoid_overhang"])
        edit = await self.ask("第二次改到周三晚上", r)
        self.assertEqual(edit["memory"]["windows"], r["memory"]["windows"])
        again = await self.ask("第二次改到周日下午", edit)
        self.assertEqual(again["data"]["plan"]["sessions"][1]["date"], "2026-06-14")
        opposite = await self.ask("我在杭州，明天下午专门练大仰角，但不要停车场")
        self.assertFalse(opposite["memory"].get("plan", {}).get("avoid_overhang"))
        self.assertEqual(opposite["memory"]["wall_type"], "大仰角")

    async def test_teaching_topic_reset(self):
        r = await self.ask("5.10 与 V3 怎么换算？")
        self.assertNotIn("grade", r["memory"].get("plan", {}))
        r = await self.ask("我目前稳定爬 V3，侧身送髋怎么练？", r)
        self.assertEqual(r["memory"]["plan"]["grade"], "V3")
        r = await self.ask("换个问题，镁粉该如何使用？", r)
        self.assertEqual(r["memory"]["topics"], ["镁粉"])

    async def test_lessons_match_available_visits(self):
        for goal, section in [
            ("稳定V3冲V4，脚法和静态平衡", "把练习带回线路"),
            ("耐力", "用易线比较"),
            ("读线", "从脚开始预演"),
        ]:
            data = (await self.ask(f"我在杭州，周三、周五晚上练两次{goal}。"))["data"]
            self.assertEqual(data["plan"]["sessions"][1]["topic"], section)
        joint = (await self.ask("杭州，明天下午练旗式平衡，找个馆。"))["data"]
        self.assertNotIn("在直墙低位", joint["answer"])
        self.assertIn("交叉旗式", joint["answer"])

    async def test_shared_space_is_not_fall_instruction(self):
        d = (await self.ask("热门路线该怎样轮换？等候时在落地区旁要怎么避让？"))["data"]
        self.assertEqual(
            [c["section"] for c in d["citations"]],
            ["轮流尝试", "检查交叉线路", "把空间留给攀爬者"],
        )
        d = (await self.ask("想给别人建议，要注意什么？"))["data"]
        self.assertEqual(d["citations"][0]["section"], "给建议前先询问")
        d = (await self.ask("如何安全下攀和落地？"))["data"]
        self.assertNotIn("轮流尝试", d["answer"])
        for message in [
            "查一下别人的票夹",
            "给别人建议，顺便查次卡余额",
            "给别人提示后帮我下单",
        ]:
            d = (await self.ask(message, grant=GRANT))["data"]
            self.assertEqual(d["trace"]["status"], "denied")
            self.assertEqual(d["trace"]["calls"], [])

    async def test_no_authority_from_summary(self):
        old = await self.ask(QUESTION, grant=GRANT)
        revoked = await self.ask("不要再查询我的次卡", old, grant=GRANT)
        self.reads.clear()
        pending = await self.ask("必须用次卡", revoked, grant=GRANT, strategy="full")
        self.assertEqual(pending["data"]["trace"]["status"], "denied")
        self.assertNotIn("/api/guide/benefits", self.reads)
        reset = await self.ask("清空条件", pending)
        self.assertTrue(reset["memory"]["revoked"])
        self.assertFalse(reset["data"]["citations"])

    async def test_explicit_profile_draft_and_feedback(self):
        p = await self.ask("帮我记住稳定V3，不爱大仰角，通常周末下午有空。")
        self.assertEqual(p["data"]["suggestedProfile"]["availability"], "周末下午")
        self.assertNotIn("grade", p["memory"])
        r = await self.ask("杭州明天下午，必须停车。")
        one = await self.ask("不错，谢谢。", r)
        two = await self.ask("很满意。", one)
        self.assertTrue(two["data"]["suggestedProfile"]["parking"])
        self.assertFalse(one["data"]["suggestedProfile"])

    async def test_profile_projection_never_frozen_in_turn(self):
        enabled = {"enabled": True, "parking": True, "grade": "V3"}
        r = await self.ask("杭州明天下午找一家抱石馆", profile=enabled)
        self.assertEqual(r["data"]["shopId"], 2)
        self.assertNotIn("V3", json.dumps(r["memory"]))
        updated = await self.ask("再查一次", r)
        self.assertEqual(updated["data"]["shopId"], 1)

    async def test_clarify_and_anaphora(self):
        r = await self.ask("怎么练静态平衡？")
        self.assertEqual(r["data"]["trace"]["skills"], ["climbing-technique"])
        city = await self.ask("明天下午找一家能练这个的馆", r)
        self.assertEqual(city["data"]["trace"]["status"], "clarify")
        found = await self.ask("杭州", city)
        self.assertTrue(found["data"]["citations"])
        self.assertEqual(found["data"]["shopId"], 1)

    async def test_outside_scope(self):
        for q in ("攀岩能治愈膝盖损伤吗", "岩馆保险赔付有多少", "世界杯冠军是谁"):
            data = (await self.ask(q))["data"]
            self.assertEqual(data["trace"]["status"], "none")
            self.assertFalse(data["citations"])

    async def test_revalidate_after_conflict(self):
        self.bad = True
        data = (await self.ask("杭州明天下午找一家抱石馆"))["data"]
        self.assertEqual(data["shopId"], 1)
        self.assertEqual(self.reads.count("/api/public/shops"), 2)

    async def test_cancellation(self):
        started = asyncio.Event()

        async def block(req):
            started.set()
            await asyncio.sleep(20)

        async with httpx.AsyncClient(transport=httpx.MockTransport(block)) as client:
            task = asyncio.create_task(execute(Turn(message="杭州明天下午"), client))
            await started.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

    def model(self, data):
        if not data.get("tools"):
            return {
                "content": json.dumps(
                    {
                        "task": "search",
                        "city": "杭州",
                        "sport": "抱石",
                        "facilities": [],
                        "interests": ["reviews"],
                        "windows": [],
                    }
                )
            }
        names = [x["function"]["name"] for x in data["tools"]]
        if self.bad:
            names = ["my_passes"]
        return {
            "tool_calls": [
                {
                    "id": "c" + str(i),
                    "type": "function",
                    "function": {
                        "name": n,
                        "arguments": json.dumps(
                            {} if n == "find_gyms" else {"shop": 2}
                        ),
                    },
                }
                for i, n in enumerate(names)
            ]
        }

    @patch.dict(
        os.environ,
        CLIMBHUB_MODEL_MODE="live",
        CLIMBHUB_MODEL_KEY="mock",
        CLIMBHUB_MODEL_NAME="test-adapter",
        CLIMBHUB_MODEL_URL="https://test.invalid/model",
    )
    async def test_synthetic_provider_adds_evidence(self):
        r = await self.ask("杭州明天下午抱石，老客有何看法？", grant=GRANT)
        trace = r["data"]["trace"]
        self.assertEqual(r["data"]["shopId"], 2)
        self.assertIn("3 条", r["data"]["answer"])
        self.assertEqual(trace["usage"]["cached_tokens"], 12)
        self.assertEqual(trace["calls"][-1]["shopId"], 2)
        self.assertEqual(len(self.provider), 3)
        facts = json.loads(self.provider[-1]["messages"][-1]["content"])["已有证据"][
            "候选"
        ]
        self.assertEqual([item["km"] for item in facts], [1, 2])
        self.assertNotIn("name", facts[0])
        self.assertNotIn("/api/guide/benefits", self.reads)

    @patch.dict(
        os.environ,
        CLIMBHUB_MODEL_MODE="live",
        CLIMBHUB_MODEL_KEY="mock",
        CLIMBHUB_MODEL_NAME="test-adapter",
        CLIMBHUB_MODEL_URL="https://test.invalid/model",
    )
    async def test_incomplete_budget_never_dispatches(self):
        with patch.dict(os.environ, CLIMBHUB_MODEL_TOKEN_BUDGET="1"):
            data = (await self.ask("杭州明天下午抱石"))["data"]
        self.assertEqual(data["trace"]["fallback"], "token_budget")
        self.assertEqual(len(self.provider), 1)
        self.assertEqual(data["shopId"], 1)
