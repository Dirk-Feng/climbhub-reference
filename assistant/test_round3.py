"""Additional transition and protocol tests independent of the frozen HTTP benchmarks."""
import unittest
from datetime import datetime

from assistant.intent import Clarify
from assistant.runtime.constraints import extract
from assistant.runtime.schema import Memory

NOW = datetime(2026, 6, 10, 10)


def plan(*turns):
    memory = Memory()
    for text in turns:
        memory.plan = extract([], text, NOW, memory)
        memory.turns += 1
    return memory.plan


class Revisions(unittest.TestCase):
    def test_numeric_slots_are_disjoint_and_order_independent(self):
        for statement in (
            "杭州明早九点抱石两个小时离我三公里以内预算五十元",
            "杭州明早九点预算50元离我3000米以内练两小时抱石",
            "杭州，明早 09:00–11:00，抱石，离我三千米以内，票价 50 元以下",
        ):
            with self.subTest(statement=statement):
                p = plan(statement)
                self.assertEqual(("杭州", 540, 120, "抱石", 3, 50),
                                 (p.city, p.start, p.minutes, p.sport, p.km, p.budget))

    def test_duration_and_grade_are_not_currency(self):
        p = plan("杭州明天下午V3爬两小时以内", "后天晚上七点")
        self.assertEqual(("V3", None, 1140, 120), (p.grade, p.budget, p.start, p.minutes))
        p = plan("杭州明天下午三点抱石", "我打算爬九十分钟")
        self.assertEqual(90, p.minutes)

    def test_hard_and_soft_limits_are_distinct(self):
        p = plan("杭州明天下午最多一百块，最好八十以内")
        self.assertEqual((100, 80), (p.budget, p.prefer_budget))
        self.assertEqual(88, plan("杭州明天票价低于88.5元").budget)
        self.assertEqual(87, plan("杭州明天票价低于八十八块").budget)
        self.assertEqual(88, plan("杭州明天票价不超过八十八元").budget)
        self.assertIsNone(plan("杭州明天最好低于一百元").budget)

    def test_local_modality_and_cancellation(self):
        p = plan("杭州明天停车场最好有，没有也可以，必须有租鞋和储物柜")
        self.assertEqual(["停车场"], p.prefer_facilities)
        self.assertCountEqual(["租鞋", "储物柜"], p.facilities)
        p = plan("杭州明天停车场最好有", "停车场是必须的但不用租鞋了")
        self.assertEqual(["停车场"], p.facilities)
        self.assertEqual([], p.prefer_facilities)
        p = plan("杭州明天杭州中心3公里以内必须停车预算一百元",
                 "之前说的距离不用管了，预算还是一百")
        self.assertEqual(("杭州", None, ["停车场"], 100),
                         (p.city, p.km, p.facilities, p.budget))

    def test_corrections_dont_drop_other_slots(self):
        p = plan("杭州明天下午三点想爬两个小时预算90元必须能停车",
                 "那改成后天下午呢？", "预算不是九十，是八十五元")
        self.assertEqual(("2026-06-12", 900, 120, 85, ["停车场"]),
                         (str(p.day), p.start, p.minutes, p.budget, p.facilities))
        p = plan("杭州明天预算100元停车", "预算保留，不用停车了")
        self.assertEqual((100, []), (p.budget, p.facilities))

    def test_public_feedback_followup_keeps_the_city(self):
        for question in ("大家怎么说", "岩友都怎么看", "想听听其他人的看法"):
            p = plan("我在杭州，明天抱石", question)
            self.assertEqual("杭州", p.city)
            self.assertIn("reviews", p.preferences)

    def test_local_quantity_corrections_and_preference_scope(self):
        self.assertEqual(120, plan("杭州明天预算一二零").budget)
        self.assertEqual(5, plan("杭州明天预算5.5 元").budget)
        self.assertEqual(90, plan("杭州明天预算八十改到九十").budget)
        p = plan("杭州明天最好能停车预算100元")
        self.assertEqual((["停车场"], 100, None), (p.prefer_facilities, p.budget, p.prefer_budget))
        p = plan("杭州明天必须停车最好八十以内")
        self.assertEqual((["停车场"], None, 80), (p.facilities, p.budget, p.prefer_budget))

    def test_conflicts_need_clarification(self):
        for phrase in ("预算50到100元", "预算80元或120元", "预算-1元", "低于0元",
                       "上午9点到11点要练3小时", "上午9点或下午4点", "3公里或5公里以内", "3-5公里", "预算不低于100元"):
            with self.subTest(phrase=phrase), self.assertRaises(Clarify):
                plan("杭州明天抱石" + phrase)
