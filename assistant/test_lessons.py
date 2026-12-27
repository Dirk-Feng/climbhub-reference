"""Exercise the user-facing artifact against canonical evidence and a mock venue."""

import unittest
from types import SimpleNamespace

from assistant import test_copilot as fixture
from assistant.copilot import answers
from assistant.copilot.coaching import FACETS
from assistant.copilot.lessons import COURSES, reference
from assistant.rag.guided import library

BASE = "杭州，周三、周五晚上安排两场训练，"


class Lessons(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.CopilotTest.asyncSetUp
    ask = fixture.CopilotTest.ask
    serve = fixture.CopilotTest.serve
    shops = fixture.CopilotTest.shops

    def check_plan(self, result, expected):
        data = result["data"]
        self.assertIsNotNone(data["plan"], data["answer"])
        items = data["plan"]["sessions"]
        refs = {r["id"]: r for r in data["citations"]}
        self.assertEqual(len(items), len(expected))
        for item, doc in zip(items, expected, strict=True):
            if doc is None:
                self.assertIsNone(item["citationId"])
                self.assertFalse(item["supported"])
                self.assertIn("资料不足", item["exercise"])
                continue
            hit = refs[item["citationId"]]
            self.assertEqual(hit["doc_id"], doc)
            row = library().by_id[hit["id"]]
            self.assertTrue(item["supported"])
            self.assertEqual(item["topic"], row["section"])
            self.assertEqual(item["exercise"], row["text"])
        return items

    async def test_curriculum_matches_sources(self):
        for prompt, doc in [
            ("想练圆包握持", "sloper"),
            ("专门练捏点", "pinch"),
            ("想练换脚", "swap"),
        ]:
            with self.subTest(prompt=prompt):
                s = self.check_plan(await self.ask(BASE + prompt), [doc, doc])
                self.assertNotEqual(s[0]["topic"], s[1]["topic"])

    async def test_move_and_edit_just_one_visit(self):
        first = await self.ask(BASE + "第一场练捏点，第二场练换脚。")
        start = self.check_plan(first, ["pinch", "swap"])
        moved = await self.ask("第一场改到周日下午，其余不变。", first)
        sessions = self.check_plan(moved, ["swap", "pinch"])
        self.assertEqual(sessions[1]["date"], "2026-06-14")
        self.assertEqual(start[1]["citationId"], sessions[0]["citationId"])
        edit = await self.ask("第二场改练圆包，其他不变。", moved)
        self.check_plan(edit, ["swap", "sloper"])

    async def test_unknown_explicit_skill(self):
        problem = await self.ask(BASE + "想练冰攀")
        self.check_plan(problem, [None, None])
        self.assertFalse(problem["data"]["citations"])
        self.assertEqual(problem["data"]["trace"]["grounding"], "insufficient")

    async def test_clarification_grade_and_edit(self):
        waiting = await self.ask("本周安排两场训练，想练换脚。")
        self.assertEqual(waiting["memory"]["lesson_goals"], ["swap"])
        solved = await self.ask("杭州，周三周五晚上，我是V1新手。", waiting)
        items = self.check_plan(solved, ["swap", "swap"])
        self.assertIn("教练", items[0]["practice"])
        self.assertIn("缓板", items[1]["practice"])

    def test_anchors_and_mcp(self):
        lib = library()
        for key in COURSES:
            for phase in range(5):
                self.assertIsNotNone(lib.chapter(*reference(key, phase, 5, "V2")))
        for doc, section, _ in FACETS:
            self.assertIsNotNone(lib.chapter(doc, section))
        row = lib.chapter("sloper", "寻找受力方向")
        trace = {}
        hits = answers.retrieve(
            "如何练圆包？",
            "knowledge",
            [],
            "",
            SimpleNamespace(trace=trace),
            [dict(row, text="捏造")],
        )
        self.assertEqual(hits[0], row)
        detail = trace["groundingDetail"]
        self.assertEqual(detail["initial"], [])
        self.assertGreaterEqual(detail["additional"], 1)
        self.assertEqual(detail["transport"], "mcp")
