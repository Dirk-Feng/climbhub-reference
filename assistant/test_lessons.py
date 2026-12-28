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

    async def test_conditions_change_the_evidence(self):
        for text, section in [
            ("圆包摸上去全是粉，流汗之后摩擦更差，怎么办？", "管理汗液与浮粉"),
            ("液体镁粉能直接用吗？", "粉袋与液体镁粉"),
            ("岩鞋脱胶怎么处理？", "干燥与护理"),
            ("先在小边热身好不好？", "在墙上逐步加量"),
        ]:
            with self.subTest(text=text):
                result = await self.ask(text)
                self.assertEqual(result["data"]["citations"][0]["section"], section)

    async def test_equipment_coverage_does_not_include_market_statistics(self):
        for text in (
            "攀岩鞋现在市占率有多大？",
            "镁粉出货量有多少？",
            "哪个牌子的岩鞋卖得最好？",
        ):
            with self.subTest(text=text):
                result = await self.ask(text)
                self.assertEqual(result["data"]["citations"], [])
                self.assertEqual(result["data"]["trace"]["grounding"], "insufficient")

    def test_joint_keeps_full_technique_before_memory(self):
        for term in ("摩擦踩点", "抹墙", "蹭墙"):
            hits = answers.retrieve(
                f"杭州明早想找馆，缓板{term}是不是靠鞋底？",
                "joint",
                ["缓板", "踩点"],
                "",
            )
            self.assertEqual(hits[0]["doc_id"], "smear")

    def test_contact_transitions_and_etiquette(self):
        for question, task, sections in [
            (
                "脚点位置偏高，抬腿就失衡，有什么办法？",
                "knowledge",
                ["找中间点", "分两步移重"],
            ),
            ("顶绳同先锋有什么区别？", "knowledge", ["顶绳攀登", "先锋攀登"]),
            (
                "带我选一家店，另外讲讲轮换的礼仪。",
                "joint",
                ["轮流尝试", "检查交叉线路", "把空间留给攀爬者"],
            ),
        ]:
            hits = answers.retrieve(question, task, [], "")
            self.assertEqual([h["section"] for h in hits], sections)
