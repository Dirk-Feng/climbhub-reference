"""M0 reproductions. Both assertions use the frozen v1 user question and conditions."""

import unittest
from datetime import datetime

from assistant.runtime.constraints import extract
from assistant.runtime.schema import Memory
from assistant.test_guide import QUESTION


class Conditions(unittest.TestCase):
    def test_parking_addition_does_not_change_city(self):
        plan = extract([QUESTION], "必须有停车场。", datetime(2026, 6, 10, 10))
        self.assertEqual("杭州", plan.city)
        self.assertIn("停车场", plan.facilities)

    def test_distance_needs_reference(self):
        plan = extract(
            [QUESTION, "必须有停车场。"], "必须在离我 1 公里以内。", datetime(2026, 6, 10, 10)
        )
        self.assertEqual("杭州", plan.city)
        self.assertIn("停车场", plan.facilities)
        self.assertEqual(1, plan.km)
        self.assertIsNone(plan.origin)

    def test_numeric_edits_preserve_city_and_reference(self):
        now = datetime(2026, 6, 10, 10)
        initial = extract([QUESTION, "必须停车，离我1公里内"], "以杭州中心为参考点", now)
        memory = Memory(plan=initial, turns=3)
        for text, km, price in (
            ("放宽到三公里。", 3, 100),
            ("扩大到3km", 3, 100),
            ("半径 2500 米", 2.5, 100),
            ("上限改为2千米", 2, 100),
            ("放宽到98元", 1, 98),
            ("只看3公里内", 3, 100),
        ):
            with self.subTest(text=text):
                plan = extract([], text, now, memory)
                self.assertEqual(
                    ("杭州", "杭州中心", km, price, ["停车场"]),
                    (plan.city, plan.origin, plan.km, plan.budget, plan.facilities),
                )
        changed = extract([], "换到南京，半径 3 公里", now, memory)
        self.assertEqual(("南京", None, 3), (changed.city, changed.origin, changed.km))
