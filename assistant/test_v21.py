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


class DialogueEdits(IsolatedAsyncioTestCase):
    async def test_public_retry_and_permission_boundary(self):
        import httpx

        f = Fixture(2)
        response = f.get
        attempts = []

        def fail_once(r):
            if r.url.path.endswith("/shops"):
                attempts.append(1)
                if len(attempts) == 1:
                    raise httpx.ReadTimeout("offline timeout probe")
            return response(r)

        f.get = fail_once
        v = (await f.ask(SINGLE + "比较两家岩馆的票价"))["data"]
        self.assertEqual(v["trace"]["retryReason"], "public_timeout")
        self.assertEqual(len(v["candidates"]), 2)
        for actor in ("队友", "同伴", "家人", "搭子"):
            refusal = await f.ask(SINGLE + "查" + actor + "的月卡")
            self.assertEqual(report(refusal)["status"], "denied")
        self.assertFalse(f.reads)

    async def test_negative_and_reverse_payment_edits(self):
        f = Fixture(2, [card("TIME", [2]), card("COUNT", [1])])
        m = (await f.ask(SINGLE + "只去计次卡能刷的"))["memory"]
        v = await f.ask("改成只能用月卡", m)
        self.assertEqual(report(v)["visits"], [(2, "时间卡", 0)])
        v = await f.ask("取消必须用卡的限制，按单次票查", v["memory"])
        self.assertEqual(report(v)["visits"], [(1, "单次票", 90)])
        v = await f.ask("撤销查询本人票卡的授权", v["memory"])
        self.assertTrue(v["memory"]["revoked"])

    async def test_schedule_intent_and_cost(self):
        f = Fixture(2)
        v = await f.ask("杭州周四周五下午各练一场，合计不高于180")
        self.assertEqual(len(report(v)["visits"]), 2)
        for text in ["按原计划再排一次", "重查一次", "第一场不动，第二场挪到周日晚上"]:
            v = await f.ask(text, v["memory"])
            self.assertEqual(len(report(v)["visits"]), 2)
        self.assertEqual(
            [s["date"] for s in v["data"]["plan"]["sessions"]],
            ["2026-06-11", "2026-06-14"],
        )
        self.assertEqual(v["data"]["plan"]["budget"], 180)

    async def test_budget_and_facility_corrections(self):
        f = Fixture(2)
        f.rows[0]["facilities"] = ["停车场"]
        f.rows[1]["facilities"] = ["租鞋"]
        first = await f.ask(SINGLE + "租鞋，票价不能高于100元")
        second = await f.ask("不要租鞋了，只要停车，预算压到90", first["memory"])
        self.assertEqual(second["data"]["shopId"], 1)
        third = await f.ask("上限降成80", second["memory"])
        self.assertEqual(report(third)["status"], "none")

    async def test_zero_outlay_is_not_zero_ticket_price(self):
        f = Fixture(3, [card("COUNT", [2])])
        f.rows[1]["minPrice"] = 126
        got = await f.ask(SINGLE + "优先用次卡，额外预算0元")
        self.assertEqual([v["id"] for v in got["data"]["candidates"]], [2])
        self.assertEqual(report(got)["visits"], [(2, "次卡", 0)])
        got = await f.ask("取消预算限制，改为单次票不超过90元", got["memory"])
        self.assertEqual(report(got)["visits"], [(1, "单次票", 90)])
        got = await f.ask(SINGLE + "优先用次卡，实在不行单次票不超85")
        self.assertEqual(report(got)["visits"], [(2, "次卡", 0)])
        self.assertEqual(len(got["data"]["candidates"]), 1)

    async def test_wrong_wallet_shape_does_not_blame_user(self):
        f = Fixture(1, [card("COUNT", [1], "unknown")])
        result = await f.ask(SINGLE + "只用我的次数卡")
        self.assertEqual(result["data"]["trace"]["failure"], "bad_data")
        self.assertEqual(report(result)["status"], "error")
        self.assertFalse(report(result)["visits"])

    @patch.dict(
        "os.environ",
        CLIMBHUB_MODEL_MODE="local",
        CLIMBHUB_MODEL_URL="http://127.0.0.1:18748/v1/chat/completions",
    )
    async def test_invalid_model_action_still_charged(self):
        import httpx

        f = Fixture(1)
        get = f.get

        def respond(r):
            if r.method == "POST":
                return httpx.Response(
                    200,
                    json={
                        "usage": {"total_tokens": 42},
                        "choices": [{"message": {"content": "{"}}],
                    },
                )
            return get(r)

        f.get = respond
        t = (await f.ask(SINGLE + "找馆"))["data"]["trace"]
        self.assertEqual(t["usage"]["total_tokens"], 42)
        self.assertEqual(t["decisionSource"], "fallback")

    async def test_keep_requirements_can_still_change_venue(self):
        f = Fixture(2)
        f.rows[0]["minPrice"] = 75
        f.rows[1]["facilities"] = ["停车场"]
        first = await f.ask(PLAN + "总预算160元")
        self.assertEqual(first["data"]["plan"]["total"], 150)
        none = await f.ask("两场都要停车场", first["memory"])
        self.assertIsNone(none["data"]["plan"])
        final = await f.ask("改成总预算190元，其余要求不变", none["memory"])
        self.assertEqual(report(final)["visits"], [(2, "单次票", 90)] * 2)

    @patch.dict(
        "os.environ",
        CLIMBHUB_MODEL_MODE="local",
        CLIMBHUB_PUBLIC_TOOLS="direct",
        CLIMBHUB_MODEL_URL="http://127.0.0.1:18748/v1/chat/completions",
    )
    async def test_followup_schema_uses_the_actual_selected_shop(self):
        """A prior model selection locks later evidence to that same shop."""
        import json

        import httpx

        f = Fixture(2)
        get = f.get
        menus = []

        def respond(r):
            if r.method != "POST":
                return get(r)
            schema = json.loads(r.content)["response_format"]["json_schema"]["schema"]
            shops = schema["properties"]["shop"]["enum"]
            menus.append(shops)
            action = [
                {"tool": "find_gyms", "shop": None},
                {"tool": "confirm_gym", "shop": 2},
                {"tool": "peer_samples", "shop": shops[-1]},
            ][len(menus) - 1]
            return httpx.Response(
                200, json={"choices": [{"message": {"content": json.dumps(action)}}]}
            )

        f.get = respond
        d = (await f.ask(SINGLE + "找抱石馆，想听岩友评价"))["data"]
        self.assertEqual(menus, [[None], [None, 1, 2], [None, 2]])
        self.assertNotIn("fallback", d["trace"])
        self.assertEqual(d["shopId"], 2)
        self.assertEqual([c.get("shopId") for c in d["trace"]["calls"]], [None, 2, 2])
