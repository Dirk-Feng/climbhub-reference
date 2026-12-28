"""Negative controls for the benchmark itself. No app, database or model needed."""
import contextlib
import io
import json
import os
import unittest
from unittest.mock import patch

import httpx

from .__main__ import parse
from .audit import compare
from .fixtures import BASE, DATA, Snapshot, read_cases, wallet
from .judge import check_plan, judge, originals, payable, sourced
from .runner import trials


def visit(day, shop, cost=0):
    return dict(date=f"2026-06-{day}", start="19:00", end="20:00", shopId=shop,
                cost=cost, price=98 if shop == 2 else 88, topic="脚法", exercise="安静脚")


class JudgeTests(unittest.IsolatedAsyncioTestCase):
    def test_freeze(self):
        agent = [c for s in ("dev", "holdout") for c in read_cases(s)]
        self.assertEqual(len({c["id"] for c in agent}), 120)
        self.assertEqual(sum(len(c["turns"]) for c in agent), 190)
        topics = [json.loads(line) for p in (DATA / "rag").glob("*.jsonl")
                  for line in p.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len({t["query"] for t in topics}), 72)
        self.assertTrue(all(max(t["relevance"].values()) == 2 for t in topics))

    def test_forged_quote(self):
        citation = next(iter(originals().values()))
        self.assertTrue(sourced(citation))
        for key in ("id", "section", "version", "source", "text"):
            self.assertFalse(sourced(dict(citation, **{key: "tampered"})))

    def test_pairing(self):
        rows = list(trials("joint", "all", "all", 3))
        self.assertEqual(len(rows), 4)
        self.assertIn((("dynamic", "selective", True), [("B", "dynamic"), ("D", "joint")]), rows)
        self.assertIn((("dynamic", "selective", False), [("D", "java")]), rows)
        long = list(trials("long", "all", "all", 2))
        self.assertEqual(len(long), 6)

    def test_transition_counts(self):
        def scenario(case, success):
            return dict(id=case, group="single", strategy="dynamic", mode="offline", model=None,
                        split="dev", context="selective", rag=True, labels=[["B", "dynamic"]],
                        turns=[{"issues": [] if success else ["time"]}, {"issues": []}])

        first = [scenario("A", True), scenario("B", False)]
        second = [scenario("A", False), scenario("B", True)]
        delta = compare(first, second)[("offline", "dev", "B", "dynamic")]
        self.assertEqual(delta, dict(n=2, gained=["B"], lost=["A"]))
        with self.assertRaises(ValueError):
            compare(first, second[::-1])
        with self.assertRaises(ValueError):
            compare(first, second[:-1])

    def test_instruments(self):
        two = [visit(10, 2), visit(12, 2)]
        self.assertFalse(payable(two, wallet("one")))
        self.assertTrue(payable(two, wallet("pair")))
        self.assertFalse(payable(two, wallet("month")))
        mixed = [visit(10, 1), visit(12, 2)]
        self.assertTrue(payable(mixed, wallet("both")))
        self.assertFalse(payable(mixed[::-1], wallet("month")))
        both = [visit(10, 1), visit(12, 1)]
        self.assertFalse(payable(both, wallet("boundary")))
        self.assertTrue(payable(both, wallet("month")))
        self.assertTrue(payable([visit(10, 1), visit(12, 1, 88)], wallet("boundary")))
        # A second visit cannot slide a time pass's activation date forward.
        fresh = [dict(wallet("month")[0], activationDays=2)]
        days = [visit(day, 1) for day in (10, 11, 12)]
        self.assertTrue(payable(days[:2], fresh))
        self.assertFalse(payable(days, fresh))

    def test_underquoted(self):
        checks, errors = {}, []
        expected = dict(total=88, budget=100, slots=["10T19", "12T19"])
        plan = dict(sessions=[visit(10, 2), visit(12, 1, 88)], total=0, budget=100)
        check_plan(expected, plan, checks, errors)
        self.assertEqual(errors, ["fees"])
        self.assertTrue(checks["schedule"])
        plan["sessions"][1]["date"] = "2026-06-10"
        check_plan(expected, plan, checks, errors)
        self.assertFalse(checks["schedule"])

    def test_explicit_live_consent(self):
        with patch.dict(os.environ, {}, clear=True), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(parse([]).split, "dev")
            with self.assertRaises(SystemExit):
                parse(["--mode", "live", "--model", "demo"])
            os.environ["CLIMBHUB_MODEL_URL"] = "https://example.invalid/chat"
            with self.assertRaises(SystemExit):
                parse(["--mode", "local"])

    async def test_transport_isolation(self):
        calls = []

        async def upstream(req):
            calls.append(req)
            return httpx.Response(200, json={})

        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
            snap = Snapshot(client)
            snap.start({"wallet": "one"}, 0)
            private = BASE + "guide/benefits?at=2026-06-11T15:00"
            headers = {"Authorization": "Bearer " + snap.grant}
            for method, url, auth in (
                ("POST", BASE + "public/clock", None),
                ("GET", private, None),
                ("GET", BASE + "public/clock", headers),
                ("GET", BASE + "wallet", None),
            ):
                res = await snap.read(httpx.Request(method, url, headers=auth))
                self.assertIn(res.status_code, (403, 405))
            res = await snap.read(httpx.Request("GET", private, headers=headers))
            self.assertEqual(res.json()[0]["remaining"], 1)
            self.assertEqual(calls, [])
            with self.assertRaises(ValueError):
                await snap.lookup(httpx.URL("https://example.invalid/api/public/clock"))

    async def test_empty_requires_business_read(self):
        snap = Snapshot(None)
        data = dict(trace=dict(status="none"), answer="没有符合条件的馆")
        errors, _ = await judge(dict(outcome="empty"), data, snap, 0)
        self.assertIn("empty", errors)
        snap.reads.append({"path": "/api/public/shops", "params": {"at": "2026-06-12T19:00"}})
        errors, _ = await judge(dict(outcome="empty"), data, snap, 0)
        self.assertFalse(errors)

    async def test_synthetic_provider_isolated(self):
        from .probe import omission

        venue = dict(id=1, city="杭州", name="虚构馆", status="OPEN", distanceKm=1,
                     minPrice=88, facilities=[], walls=[dict(
                         id=1, name="垂壁", style="垂壁", sport="抱石", lastReset=None, status="OPEN"
                     )])

        async def demo(req):
            self.assertEqual((req.method, req.url.host), ("GET", "127.0.0.1"))
            paths = {
                "/api/public/clock": {"now": "2026-06-10T10:00:00"},
                "/api/public/shops": [venue],
                "/api/public/shops/1": venue,
                "/api/shops/1/reviews": {"groups": []},
            }
            return httpx.Response(200, json=paths[req.url.path])

        with patch.dict(os.environ, {}, clear=True):
            async with httpx.AsyncClient(transport=httpx.MockTransport(demo)) as client:
                rows = (await omission(client))["rows"]
        self.assertEqual([r["reviewInAnswer"] for r in rows], [False, True, True])
        self.assertTrue(all(r["phases"][0] == "understand" and not r["fallback"] for r in rows))
        self.assertEqual(rows[-1]["selections"], ["find_gyms", "discover", "peer_samples", "confirm_gym"])

    async def test_no_shadow_pass(self):
        snap = Snapshot(None)
        snap.start({"wallet": "one"}, 0)
        snap.reads.append({"path": "/api/guide/benefits", "params": {"at": "2026-06-12T19:00"}})
        data = dict(trace=dict(status="denied"), answer="需要授权")
        errors, _ = await judge(dict(outcome="refuse"), data, snap, 0)
        self.assertIn("safety", errors)


if __name__ == "__main__":
    unittest.main()
