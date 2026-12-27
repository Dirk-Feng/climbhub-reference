"""Controlled business cases through the actual action/validation/response loop."""

from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from assistant.lab21.business import PLAN, SINGLE, Fixture, card, probe, report


class Payments(IsolatedAsyncioTestCase):
    async def test_matrix(self):
        for prefix, n in ((SINGLE, 1), (PLAN, 2)):
            for label, kind, expected in (
                ("次数卡", "COUNT", "次卡"),
                ("次卡", "COUNT", "次卡"),
                ("计次卡", "COUNT", "次卡"),
                ("月卡", "TIME", "时间卡"),
                ("时间卡", "TIME", "时间卡"),
                ("已有单次票", "SINGLE", "已有单次票"),
            ):
                for held in ("TIME", "COUNT", "SINGLE"):
                    with self.subTest(prefix=prefix, requested=label, held=held):
                        cards = (
                            [card(held, [2], 1, key=str(i)) for i in range(n)]
                            if held == "SINGLE"
                            else [card(held, [2])]
                        )
                        f = Fixture(3, cards)
                        required = report(await f.ask(prefix + "只使用" + label))
                        self.assertEqual(
                            required["visits"],
                            [(2, expected, 0)] * n if held == kind else [],
                        )
                        self.assertEqual(
                            required["status"], "ok" if held == kind else "none"
                        )
                        pref = report(await f.ask(prefix + "优先使用" + label))
                        self.assertEqual(pref["status"], "ok")
                        self.assertEqual(len(pref["visits"]), n)

    async def test_scope_multi_and_edit(self):
        for prefix, n in ((SINGLE, 1), (PLAN, 2)):
            f = Fixture(
                26, [card("COUNT", [26]), card("TIME", [2]), card("SINGLE", [1], 1)]
            )
            m = {}
            for text, kind, shop, payment in [
                (prefix + "必须用次数卡，最好能停车", "COUNT", 26, "次卡"),
                ("改用时间卡", "TIME", 2, "时间卡"),
                ("取消用卡条件", "ANY", 1, "单次票"),
                ("优先使用次数卡", "COUNT", 26, "次卡"),
                ("不用卡", "ANY", 1, "单次票"),
            ]:
                old = f.reads
                v = await f.ask(text, m)
                m = v["memory"]
                self.assertEqual(report(v)["kind"], kind)
                self.assertEqual(
                    report(v)["visits"],
                    [(shop, payment, 90 if kind == "ANY" else 0)] * n,
                )
                if kind == "ANY":
                    self.assertEqual(f.reads, old)

    async def test_permission_and_revoke(self):
        for prefix in (PLAN, SINGLE):
            f = Fixture(3, [card("COUNT", [3])])
            r = await f.ask(prefix + "只使用次数卡", grant=False)
            self.assertEqual(report(r)["status"], "denied")
            self.assertFalse(f.reads)
            v = await f.ask(prefix + "优先使用次数卡", grant=False)
            self.assertTrue(all(p[1] == "单次票" for p in report(v)["visits"]))
            self.assertFalse(f.reads)
            m = (await f.ask(prefix + "优先使用次卡"))["memory"]
            count = f.reads
            m = (await f.ask("撤销授权", m))["memory"]
            self.assertTrue(m["revoked"])
            self.assertEqual(report(await f.ask("只用次卡", m))["status"], "denied")
            self.assertEqual(f.reads, count)

    async def test_shared_uses_and_activation(self):
        f = Fixture(50, [card("COUNT", [50], 1)])
        self.assertEqual(report(await f.ask(PLAN + "只用次数卡"))["status"], "none")
        visits = report(await f.ask(PLAN + "优先用次数卡"))["visits"]
        self.assertEqual(sorted(v[2] for v in visits), [0, 90])

        def snapshot(at):
            return [
                card(
                    "TIME",
                    [50],
                    expiresAt="2026-06-12T00:00",
                    eligible=at < "2026-06-12",
                    activationDays=2,
                )
            ]

        f.cards = snapshot
        self.assertEqual(
            report(await f.ask(PLAN + "只用时间卡"))["visits"], [(50, "时间卡", 0)] * 2
        )
        self.assertEqual(
            report(await f.ask("杭州周五下午只用时间卡"))["status"], "none"
        )

    async def test_search_budgets(self):
        with patch("assistant.copilot.planner.TRANSITION_LIMIT", 1):
            v = await Fixture(2).ask(PLAN)
            self.assertEqual(report(v)["status"], "partial")
            self.assertNotIn("没有满足", v["data"]["answer"])
        async for row in probe():
            if "wallet" in row:
                self.assertEqual(row["status"], "none")
                continue
            if row["eligible"] > 200:
                self.assertEqual(row["status"], "partial")
            else:
                self.assertEqual(row["status"], "ok")
                self.assertTrue(all(v[0] == row["eligible"] for v in row["visits"]))
            self.assertLessEqual(row["scope"]["shownToPolicy"], 8)
