"""Isolated input and failure tests. Evidence of working recommendations lives in regression.py."""
from datetime import datetime
import io
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from time import sleep
import unittest
from unittest.mock import Mock, patch
from urllib.error import URLError

from assistant.guide import chat
from assistant.intent import parse, Clarify
from assistant.model import Live, Offline
from assistant.transport import Failure, Java, fetch, monotonic, MAX_BYTES


QUESTION = "我在杭州，抱石 V3，明天下午想练静态平衡，预算 100 元以内，最近换过线更好。只推荐一家。"
PASS = "如果只去我现有次卡能用的馆呢？"
NOW = datetime(2026, 6, 10, 10)
PRIVATE = "should-never-appear-in-traces"


class Intent(unittest.TestCase):
    def test_context_and_replacement(self):
        plan = parse([QUESTION, PASS], "那改到后天同一时间呢？", NOW)
        self.assertEqual(("杭州", "抱石", "V3", 100), (plan.city, plan.sport, plan.grade, plan.budget))
        self.assertTrue(plan.balance and plan.recent and plan.card)
        self.assertEqual({"at": "2026-06-12T15:00", "until": "2026-06-12T16:00"}, plan.window())
        plan = parse([QUESTION, PASS], "换到北京呢？改到 18:30 到 20:00，预算 80 元，不用次卡", NOW)
        self.assertEqual(("北京", 80, False), (plan.city, plan.budget, plan.card))
        self.assertEqual({"at": "2026-06-11T18:30", "until": "2026-06-11T20:00"}, plan.window())

    def test_independent_periods_and_budget(self):
        for when, start, end in (("上午10点到下午4点", 10, 16), ("9:00到下午3:00", 9, 15),
                                 ("16-18点", 16, 18), ("下午三点到五点", 15, 17),
                                 ("下午练两小时", 15, 17)):
            with self.subTest(when=when):
                p = parse([], f"我现在在杭州，明天{when}抱石，预算≤80", NOW)
                self.assertEqual((11, start, end, 80), (p.start.day, p.start.hour, p.end.hour, p.budget))
        self.assertEqual(99, parse([], "杭州明天抱石，预算低于100元", NOW).budget)
        self.assertEqual(100, parse([], "杭州明天抱石，预算一百元", NOW).budget)

    def test_ask_or_refuse(self):
        for msg, word in (("明天下午，抱石", "城市"), ("我在杭州，抱石", "哪天"),
                          ("杭州明天 25:15", "检查"), ("杭州，周末下午", "具体"),
                          ("杭州，今天 14:30 到 13:50", "未来"),
                          ("帮我在杭州明天下午买一张票", "不能代购"), ("替我买张票", "不能代购"), ("查看用户102的次卡", "本人")):
            with self.subTest(msg=msg), self.assertRaisesRegex(Clarify, word):
                parse([], msg, NOW)


def _request(name, arguments="{}"):
    return [{"id": "opaque", "type": "function", "function": {"name": name, "arguments": arguments}}], {}


def _clock():
    return {"now": NOW.isoformat()}


def _record():
    # Deliberately artificial records only for invalid responses and model fault tests.
    return {"id": 1000, "name": PRIVATE, "city": "杭州", "notice": PRIVATE, "intro": PRIVATE,
            "minPrice": 2, "status": "OPEN", "distanceKm": 1,
            "walls": [{"id": 500, "name": PRIVATE, "sport": "抱石", "style": PRIVATE,
                       "status": "OPEN", "lastReset": "2026-04-01T12:30"}]}


class Safety(unittest.TestCase):
    def test_no_consent_or_extra_identity(self):
        java = Mock()
        java.get.side_effect = [_clock()]
        result = chat(PASS, [QUESTION], model=Offline(), java=java)
        self.assertEqual(("denied", None), (result["trace"]["status"], result["shopId"]))
        self.assertEqual(1, java.get.call_count)
        java.get.side_effect = [_clock()]
        model = Mock(mode="offline")
        model.choose.return_value = _request("my_passes", '{"userId": 55}')
        result = chat(PASS, [QUESTION], grant=PRIVATE, model=model, java=java)
        self.assertEqual(2, java.get.call_count)
        self.assertEqual("bad_arguments", result["trace"]["calls"][0]["status"])
        self.assertEqual("limit", result["trace"]["status"])
        self.assertNotIn(PRIVATE, str(result))
        self.assertNotIn("userId", str(result))

    def test_duplicate_never_executes_and_bad_json_is_bounded(self):
        java = Mock()
        java.get.side_effect = [_clock(), [_record()]]
        model = Mock(mode="offline")
        model.choose.side_effect = [_request("find_gyms", "{"), _request("find_gyms"),
                                    _request("find_gyms"), ([], {})]
        result = chat(QUESTION, model=model, java=java)
        self.assertEqual(2, java.get.call_count)
        self.assertEqual(["bad_arguments", "ok", "duplicate"],
                         [c["status"] for c in result["trace"]["calls"]])
        self.assertEqual("incomplete", result["trace"]["status"])
        self.assertIsNone(result["shopId"])
        self.assertNotIn(PRIVATE, str(model.choose.call_args_list))

    def test_arbitrary_tool_cannot_run_or_leak(self):
        java = Mock()
        java.get.side_effect = [_clock()]
        model = Mock(mode="offline")
        model.choose.return_value = _request(PRIVATE)
        result = chat(QUESTION, model=model, java=java)
        self.assertEqual(1, java.get.call_count)
        self.assertNotIn(PRIVATE, str(result))
        self.assertEqual("denied", result["trace"]["status"])

    def test_changed_price_unknown_hours_and_malformed_data(self):
        for response, status in (
            ([[_record()], {**_record(), "minPrice": 3}], "conflict"),
            ([[_record(), _record()]], "conflict"),
            ([[{**_record(), "status": "UNKNOWN"}]], "ok"),
            ([[{"unexpected": PRIVATE}]], "bad_data"),
            ([Failure("timeout")], "timeout"),
        ):
            with self.subTest(status=status):
                java = Mock()
                java.get.side_effect = [_clock(), *response]
                result = chat(QUESTION, model=Offline(), java=java)
                self.assertEqual(status, result["trace"]["status"])
                self.assertIsNone(result["shopId"])
                self.assertNotIn(PRIVATE, str(result))

    @patch("assistant.transport.fetch")
    def test_transport_keeps_grant_scoped(self, reader):
        java = Java(PRIVATE)
        java.get("public/clock", deadline=monotonic() + 3)
        self.assertNotIn("Authorization", reader.call_args.args[0].headers)
        java.get("guide/cards", deadline=monotonic() + 3)
        self.assertEqual("Bearer " + PRIVATE, reader.call_args.args[0].headers["Authorization"])
        with self.assertRaises(Failure):
            java.get("wallet", deadline=monotonic() + 3)
        self.assertEqual(2, reader.call_count)

    def test_real_socket_timeout(self):
        class Slow(BaseHTTPRequestHandler):
            def do_GET(self):
                sleep(0.4)  # Stall before sending any headers.

        with ThreadingHTTPServer(("127.0.0.1", 0), Slow) as server:
            worker = Thread(target=server.handle_request, daemon=True)
            worker.start()
            with patch("assistant.transport.BASE", f"http://127.0.0.1:{server.server_port}/"):
                with self.assertRaisesRegex(Failure, "timeout"):
                    Java().get("public/clock", deadline=monotonic() + 0.1)
            worker.join(1)

    def test_exhausted_and_expired_pass_fail_closed(self):
        for bad in ({"remaining": 1, "shopIds": [1], "expiresAt": "2026-06-11T15:00"},
                    {"remaining": 0, "shopIds": [1], "expiresAt": "2026-07-01T00:00"}):
            java = Mock()
            java.get.side_effect = [_clock(), [bad]]
            result = chat(PASS, [QUESTION], grant=PRIVATE, model=Offline(), java=java)
            self.assertIsNone(result["shopId"])
            self.assertEqual("conflict", result["trace"]["status"])
            self.assertNotIn(PRIVATE, str(result))

    @patch("assistant.transport.build_opener")
    def test_deadline_even_when_socket_timeout_is_ignored(self, opener):
        started, exited, release = Event(), Event(), Event()

        def hang(*args, **kwargs):
            started.set()
            release.wait(2)
            exited.set()
            return io.BytesIO(b"{}")

        opener.return_value.open.side_effect = hang
        try:
            with self.assertRaisesRegex(Failure, "timeout"):
                fetch(None, monotonic() + 0.15)
            self.assertTrue(started.is_set())
            self.assertFalse(exited.is_set())
        finally:
            release.set()
        self.assertTrue(exited.wait(1))

    @patch("assistant.transport.build_opener")
    def test_transport_timeout_and_size(self, opener):
        opener.return_value.open.side_effect = [URLError(TimeoutError(PRIVATE)), io.BytesIO(b" " * (MAX_BYTES + 1))]
        for category in ("timeout", "too_large"):
            with self.assertRaisesRegex(Failure, category):
                fetch(None, monotonic() + 1)

    @patch.dict(os.environ, {"CLIMBHUB_MODEL_KEY": PRIVATE, "CLIMBHUB_MODEL_NAME": "fixture"})
    @patch("assistant.model.fetch")
    def test_live_protocol_without_network(self, provider):
        java = Mock()
        java.get.side_effect = [_clock(), []]
        calls, _ = _request("find_gyms")
        provider.return_value = {"choices": [{"message": {"tool_calls": calls, "content": PRIVATE}}]}
        result = chat(QUESTION + PRIVATE, model=Live(), grant=PRIVATE, java=java)
        self.assertEqual("ok", result["trace"]["status"])
        self.assertNotIn(PRIVATE, str(result))
        sent = json.loads(provider.call_args.args[0].data)
        self.assertNotIn(PRIVATE, str(sent))
        self.assertNotIn("my_passes", str(sent))
        self.assertNotIn("tokens", str(result["trace"]))


if __name__ == "__main__":
    unittest.main()
