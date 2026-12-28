"""Offline ASGI, task lifetime and deadline tests. No live server or credentials."""

import asyncio
from contextlib import aclosing
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import httpx

from assistant.runtime import api
from assistant.runtime.harness import execute
from assistant.runtime.io import Java
from assistant.runtime.schema import Fault, Turn
from assistant.runtime.tools import Evidence, TOOLS, definitions
from assistant.test_runtime import QUESTION, SECRET, Synthetic


class BridgeStability(unittest.IsolatedAsyncioTestCase):
    def test_static_schemas_preserve_order_and_isolate_provider_mutations(self):
        functions = [item["function"] for item in definitions(TOOLS)]
        self.assertEqual(list(TOOLS), [item["name"] for item in functions])
        for item in functions:
            args = TOOLS[item["name"]][0]
            self.assertEqual({"required": [], **args.model_json_schema()}, item["parameters"])
        functions[0]["parameters"].clear()
        restricted = definitions({"find_gyms"})
        self.assertEqual(1, len(restricted))
        self.assertTrue(restricted[0]["function"]["parameters"])

    async def test_transient_retry_is_bounded_and_log_has_no_capability(self):
        seen = []

        async def backend(request):
            seen.append(request.headers["Authorization"])
            if len(seen) == 1:
                return httpx.Response(503)
            return httpx.Response(200, json=[])

        async with httpx.AsyncClient(transport=httpx.MockTransport(backend)) as client:
            java = Java(client, Turn(message=QUESTION, grant=SECRET))
            self.assertEqual([], await java.get("guide/cards", at="2026-06-11T15:00"))
        self.assertEqual(["Bearer " + SECRET] * 2, seen)
        self.assertEqual([503, 200], [read["http"] for read in java.reads])
        self.assertEqual(["unavailable", "ok"], [read["status"] for read in java.reads])
        self.assertEqual(1, java.retries)
        self.assertTrue(all(0 < r["budgetMs"] <= 2000 for r in java.reads))
        self.assertNotIn(SECRET, json.dumps(java.reads))
        self.assertNotIn("2026-06-11", json.dumps(java.reads))

    async def test_one_public_timeout_can_only_spend_remaining_tool_budget(self):
        calls = []

        async def backend(request):
            calls.append(request.url.path)
            if len(calls) == 2:
                return httpx.Response(200, json=[])
            raise httpx.ReadTimeout(SECRET)

        async with httpx.AsyncClient(transport=httpx.MockTransport(backend)) as client:
            java = Java(client, Turn(message=QUESTION, grant=SECRET))
            with patch("assistant.runtime.io.monotonic", side_effect=[0, 0, 2, 2, 2, 2.04, 2.08, 2.08]):
                self.assertEqual([], await java.get("public/shops"))
            self.assertEqual(960, java.reads[1]["budgetMs"])
            with self.assertRaisesRegex(Fault, "timeout"):
                await java.get("public/shops/1")
            self.assertEqual(1, java.retries)
            private = Java(client, Turn(message=QUESTION, grant=SECRET))
            with self.assertRaisesRegex(Fault, "timeout"):
                await private.get("guide/cards", at="2026-06-11T15:00")
            self.assertEqual(0, private.retries)
            self.assertEqual(4, len(calls))
            self.assertNotIn(SECRET, json.dumps(java.reads + private.reads))

    async def test_exception_cancels_market_sibling_and_waits_for_cleanup(self):
        started, finished = asyncio.Event(), asyncio.Event()

        class Catalog:
            async def get(self, path, **params):
                if path == "public/products":
                    await started.wait()
                    raise Fault("denied")
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    await asyncio.sleep(0)
                    finished.set()

        evidence = Evidence(Catalog(), SimpleNamespace(window=dict), None, None)
        evidence.ranked = [(SimpleNamespace(id=1), None)]
        with self.assertRaisesRegex(Fault, "denied"):
            await evidence.fetch("market", 1)
        self.assertTrue(finished.is_set())

    async def test_stream_send_failure_cancels_worker_and_returns_seat(self):
        finished = asyncio.Event()
        state = SimpleNamespace(slots=asyncio.Semaphore(1), client=None)
        request = SimpleNamespace(app=SimpleNamespace(state=state))

        async def stall(turn, client, emit, **kwargs):
            try:
                emit("查询")
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(0)
                finished.set()

        async def fail_send(msg):
            if msg["type"] == "http.response.body":
                raise RuntimeError("disconnect")

        with patch.object(api, "execute", stall):
            stream = await api.stream(Turn(message=QUESTION), request, None)
            with self.assertRaisesRegex(RuntimeError, "disconnect"):
                await stream({"type": "http", "asgi": {"spec_version": "2.4"}}, None, fail_send)
        self.assertTrue(finished.is_set())
        self.assertFalse(state.slots.locked())

    async def test_asgi_disconnect_while_waiting_for_another_stage(self):
        sent, finished = asyncio.Event(), asyncio.Event()
        state = SimpleNamespace(slots=asyncio.Semaphore(1), client=None)
        request = SimpleNamespace(app=SimpleNamespace(state=state))

        async def stall(turn, client, emit, **kwargs):
            try:
                emit("查询")
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(0)
                finished.set()

        async def send(msg):
            if msg["type"] == "http.response.body":
                sent.set()

        async def receive():
            await sent.wait()
            return {"type": "http.disconnect"}

        with patch.object(api, "execute", stall):
            stream = await api.stream(Turn(message=QUESTION), request, None)
            await stream({"type": "http", "asgi": {"spec_version": "2.3"}}, receive, send)
        self.assertTrue(finished.is_set())
        self.assertFalse(state.slots.locked())

    async def test_total_budget_cancels_inflight_read_and_returns_degraded(self):
        backend = Synthetic()
        cancelled = asyncio.Event()
        # Use the same clock for the event loop deadline and the two budget readers.
        # Advance past 400 ms only after the transport starts. An overloaded host
        # can otherwise spend the entire test budget before entering the mock.
        loop = asyncio.get_running_loop()
        real_time = loop.time
        initial = real_time()
        resumed = None

        def clock():
            if resumed is None:
                return initial
            return initial + 0.401 + (real_time() - resumed)

        async def wait_clock():
            nonlocal resumed
            resumed = real_time()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        backend.special["public/clock"] = wait_clock
        async with httpx.AsyncClient(transport=httpx.MockTransport(backend)) as client:
            turn = Turn(message=QUESTION, grant=SECRET)
            state = SimpleNamespace(client=client)
            with (
                patch.object(loop, "time", clock),
                patch("assistant.runtime.harness.monotonic", clock),
                patch("assistant.runtime.io.monotonic", clock),
            ):
                async with aclosing(api.outcomes(turn, state, 400)) as results:
                    result = [item async for item in results][-1]
        self.assertEqual(400, result["data"]["trace"]["budgetMs"])
        self.assertTrue(cancelled.is_set())
        self.assertEqual("timeout", result["data"]["trace"]["status"])
        self.assertIsNone(result["data"]["shopId"])
        self.assertEqual(0, result["memory"]["turns"])
        self.assertNotIn(SECRET, str(result))
        self.assertEqual(["public/clock"], backend.hits)

    async def test_budget_exhausted_before_graph_never_sends_a_read(self):
        backend = Synthetic()
        async with httpx.AsyncClient(transport=httpx.MockTransport(backend)) as client:
            # An already exhausted upstream deadline must not start a background call.
            result = await execute(Turn(message=QUESTION, grant=SECRET), client, budget=0)
        trace = result["data"]["trace"]
        self.assertEqual("timeout", trace["status"])
        self.assertEqual([], backend.hits)
        self.assertEqual([], trace["reads"])
        self.assertEqual(0, trace["httpCalls"])
        self.assertEqual(0, result["memory"]["turns"])
        self.assertIsNone(result["data"]["shopId"])
        self.assertNotIn(SECRET, str(result))

    async def test_full_admission_rejects_non_stream_too(self):
        state = SimpleNamespace(slots=asyncio.Semaphore(1))
        request = SimpleNamespace(app=SimpleNamespace(state=state))
        async with state.slots:
            for route in (api.chat, api.stream):
                response = await route(Turn(message=QUESTION), request, None)
                self.assertEqual(429, response.status_code)

    async def test_upstream_cannot_raise_task_ceiling(self):
        backend = Synthetic()
        async with httpx.AsyncClient(transport=httpx.MockTransport(backend)) as client:
            result = await execute(Turn(message=QUESTION), client, budget=120)
        trace = result["data"]["trace"]
        self.assertEqual("ok", trace["status"])
        self.assertEqual(9000, trace["budgetMs"])
        self.assertEqual(len(trace["reads"]), trace["httpCalls"])
        self.assertEqual("public/shops/{id}", trace["reads"][-1]["route"])
