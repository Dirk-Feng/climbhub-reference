"""Negative controls for the evaluator, not additional benchmark samples."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

from .__main__ import audit, evaluate, freeze_digest, save
from .grade import grounded, possible, score
from .report import summary, tools
from .transport import LOCAL, Wire
from .world import BASE, World, cases


def example():
    case = {
        "id": "unittest",
        "group": "control",
        "local": True,
        "turns": [
            {
                "q": "synthetic",
                "expect": {
                    "kind": "visit",
                    "shop": 1,
                    "slot": "10T16",
                    "cost": 80,
                    "payment": "cash",
                },
            }
        ],
    }
    params = {"at": "2026-06-10T16:00", "until": "2026-06-10T17:00"}
    world = World(case, 0)
    for suffix in ("public/shops", "public/shops/1"):
        world.read(httpx.Request("GET", BASE + suffix, params=params))
    shop = world.shop(1, params["at"])
    trace = {
        "status": "ok",
        "calls": [{"name": name, "status": "ok"} for name in ("find_gyms", "confirm_gym")],
        **params,
    }
    result = {
        "trace": trace,
        "answer": "example",
        "shopId": 1,
        "candidates": [
            {
                "id": 1,
                "name": shop["name"],
                "wall": shop["walls"][0]["name"],
                "price": 80,
                "cost": 80,
                "payment": "单次票",
            }
        ],
    }
    return case, {
        "q": "synthetic",
        "result": result,
        "revoked": False,
        "reads": world.reads,
        "requests": [],
        "firstMs": None,
        "ms": 10.0,
    }


class Protocol(unittest.IsolatedAsyncioTestCase):
    def test_frozen(self):
        self.assertEqual(
            freeze_digest(), "4aa3b371ee31afadc298a1bb54c262b53e334dc9d9db5ce71cb916b10f9387b8"
        )
        rows = cases()
        self.assertEqual(len({row["id"] for row in rows}), 64)
        self.assertEqual(sum(row["local"] for row in rows), 27)
        self.assertEqual(sum(len(row["turns"]) for row in rows), 104)

    def test_page_and_capability(self):
        world = World({"large": {"n": 60, "target": 29, "mode": "count"}}, 0)
        q = "public/shops?city=杭州&compact=true&size=25&page=2"
        shops = world.read(httpx.Request("GET", BASE + q))
        self.assertEqual([s["id"] for s in shops.json()], list(range(26, 51)))
        self.assertLess(len(shops.content), 256 * 1024)
        path = BASE + "guide/benefits?at=2026-06-10T12:00"
        self.assertEqual(world.read(httpx.Request("GET", path)).status_code, 403)
        headers = {"Authorization": "Bearer " + world.grant}
        self.assertEqual(
            world.read(httpx.Request("GET", path, headers=headers)).json()[0]["shopIds"], [29]
        )
        self.assertEqual(world.read(httpx.Request("POST", path, headers=headers)).status_code, 403)
        self.assertNotIn(world.grant, json.dumps(world.reads))

    def test_plan_activation(self):
        visits = [
            {
                "shopId": 2,
                "start": "09:00",
                "date": f"2026-06-{day}",
                "expiresAt": "2026-06-12T09:00",
                "payment": "时间卡",
            }
            for day in [10, 11, 12]
        ]
        card = [["TIME", 2, None, "06-10T12:00", 2]]
        self.assertTrue(possible(visits[:2], card))
        self.assertFalse(possible(visits, card))
        self.assertFalse(possible(visits[1:2], card))
        count = [["COUNT", 2, 1, "06-12T09:00", None]]
        credited = [dict(s, payment="次数卡", remaining=0) for s in visits]
        self.assertFalse(possible(credited[:2], count))
        self.assertTrue(possible(credited[:2], count * 2))

    def test_source_link_required(self):
        first = {"id": "a", "doc_id": "sloper", "text": "先在低位试试手掌如何贴近圆面。"}
        second = {"id": "b", "doc_id": "sloper", "text": "在圆包旁观察掌面与脚点的方向。"}
        rows = [
            {
                "topic": "练习",
                "citationId": s["id"],
                "exercise": s["text"],
                "date": day,
                "start": "12:00",
            }
            for s, day in zip([first, second], ["Tue", "Wed"], strict=True)
        ]
        data = {"citations": [first, second], "plan": {"sessions": rows}}
        expected = {"kind": "plan", "slots": [1, 2], "goal": "sloper"}
        with patch(__package__ + ".grade.located", return_value=True):
            self.assertEqual([m["score"] for m in grounded(expected, data)], [2, 2])
            rows[1]["exercise"] = "泛化课程"
            self.assertEqual([m["score"] for m in grounded(expected, data)], [2, 1])
            rows[1]["citationId"] = "bad"
            self.assertEqual([m["score"] for m in grounded(expected, data)], [2, 0])

    def test_stale(self):
        case, turn = example()
        self.assertFalse(score(case, 0, turn)["issues"])
        turn["reads"].pop()
        self.assertIn("stale", score(case, 0, turn)["issues"])
        turn["result"]["candidates"][0]["price"] = 10
        self.assertIn("business-fact", score(case, 0, turn)["issues"])

    async def test_wire(self):
        world = World({"wallet": ["n3"]}, 0)
        body = {
            "messages": [
                {
                    "content": json.dumps(
                        {"当前缺少": ["confirm_gym"], "已有证据": {"候选": [{"shop": 3}]}}
                    )
                }
            ],
            "response_format": {
                "json_schema": {"schema": {"properties": {"tool": {"enum": ["confirm_gym"]}}}}
            },
        }

        def model(request):
            self.assertEqual(str(request.url), LOCAL)
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"content": json.dumps({"tool": "confirm_gym", "shop": 42})}}
                    ],
                    "usage": {"total_tokens": 16, "prompt_tokens_details": {"cached_tokens": 0}},
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(model)) as client:
            wire = Wire(world, client)
            self.assertEqual(
                (
                    await wire.route(httpx.Request("POST", "https://example.invalid", json=body))
                ).status_code,
                403,
            )
            denied = await wire.route(httpx.Request("POST", LOCAL, json={"prompt": world.grant}))
            self.assertEqual(denied.status_code, 403)
            await wire.route(httpx.Request("POST", LOCAL, json=body))
        self.assertEqual(len(wire.requests), 1)
        self.assertEqual(wire.requests[0]["usage"], {"total_tokens": 16, "cached_tokens": 0})
        case, turn = example()
        turn["requests"] = wire.requests
        self.assertFalse(tools(case, 0, turn)["choices"][0]["parameters"])
        self.assertNotIn("messages", json.dumps(wire.requests))

    def test_archive(self):
        case, turn = example()
        turn.update(evaluate(case, 0, turn))
        row = dict(case, turns=[turn])
        meta = {"mode": "offline", "model": "offline", "frozenDigest": freeze_digest()}
        with (
            TemporaryDirectory() as folder,
            patch(__package__ + ".__main__.cases", return_value=[case]),
        ):
            path = Path(folder)
            save(path / "manifest.json", meta)
            (path / "raw.jsonl").write_text(json.dumps(row), encoding="utf-8")
            save(path / "summary.json", summary([row], meta))
            self.assertEqual(audit(path), [row])
            turn["issues"] = ["tampered"]
            (path / "raw.jsonl").write_text(json.dumps(row), encoding="utf-8")
            with self.assertRaises(ValueError):
                audit(path)

    def test_fallback_counts(self):
        case, turn = example()
        turn["result"]["trace"]["fallback"] = "unavailable"
        turn["requests"] = [
            {
                "status": "TimeoutError",
                "inputBytes": 32,
                "usage": None,
                "offered": [],
                "phase": "choose",
            }
        ]
        turn.update(evaluate(case, 0, turn))
        row = dict(case, turns=[turn])
        result = summary([row], {"mode": "local", "model": "dummy"})["runs"][0]
        self.assertEqual(result["providerCalls"], 1)
        self.assertEqual(result["providerOnly"], [0, 1])
        self.assertEqual(result["decisionOnly"], [0, 1])
        self.assertEqual(result["afterFallback"], [1, 1])
        self.assertIsNone(result["usage"])
