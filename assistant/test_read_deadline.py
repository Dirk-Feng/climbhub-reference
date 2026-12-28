"""Deterministic offline coverage for deadlines across the bridge, tool and transport."""

import asyncio
from contextlib import asynccontextmanager
import json
import unittest
from unittest.mock import patch

import httpx

from assistant.runtime.api import app
from assistant.runtime.io import Java, tool_budget
from assistant.runtime.schema import Fault, Turn
from assistant.test_runtime import QUESTION, SECRET, Synthetic


class ReadDeadlines(unittest.IsolatedAsyncioTestCase):
    async def bridge(self, headers, path="/chat"):
        # 这里比较接口内容，不采集宿主机耗时。每个内存应答消耗固定的模拟时间，
        # 让旧时钟与新时钟使用相同的调度条件。超时边界由下面的迟到首部、正文测试覆盖。
        backend = Synthetic()
        loop = asyncio.get_running_loop()
        epoch = loop.time()

        def clock():
            return epoch + 0.01 * len(backend.hits)

        async with (
            httpx.AsyncClient(transport=httpx.MockTransport(backend)) as java,
            httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as client,
            self.state(java),
        ):
            with (patch.object(loop, "time", clock),
                  patch("assistant.runtime.harness.monotonic", clock),
                  patch("assistant.runtime.io.monotonic", clock)):
                response = await client.post(path, headers=headers, json={"message": QUESTION})
        return backend.hits, response

    @staticmethod
    @asynccontextmanager
    async def state(java):
        with (patch.object(app.state, "client", java, create=True),
              patch.object(app.state, "slots", asyncio.Semaphore(1), create=True)):
            yield

    async def test_bridge_clock_saves_one_read_but_keeps_fresh_confirmation(self):
        old, previous = await self.bridge({})
        hits, response = await self.bridge({"X-Guide-Now": "2026-06-10T10:00"}, "/chat/stream")
        data = json.loads(response.text.splitlines()[-1])["data"]
        self.assertEqual("ok", data["trace"]["status"])
        self.assertEqual("ok", previous.json()["trace"]["status"])
        self.assertEqual([10, 10], [r["ms"] for r in data["trace"]["reads"]])
        self.assertEqual("bridge", data["trace"]["clockSource"])
        self.assertEqual("http", previous.json()["trace"]["clockSource"])
        self.assertEqual(["public/clock", *hits], old)
        self.assertEqual(["public/shops", "public/shops/90"], hits)
        for field in ["answer", "shopId", "candidates", "conditions"]:
            self.assertEqual(previous.json()[field], data[field])
        hits, invalid = await self.bridge({"X-Guide-Now": "2026-06-10T10:00:00Z"})
        self.assertEqual(400, invalid.status_code)
        self.assertEqual([], hits)

    async def test_expired_absolute_budget_cannot_restart_on_entry(self):
        hits, response = await self.bridge({
            "X-Guide-Budget-Ms": "8000",
            "X-Guide-Deadline-Ms": "1700000000000",
        })
        self.assertEqual(200, response.status_code)
        trace = response.json()["trace"]
        self.assertEqual("timeout", trace["status"])
        self.assertEqual(0, trace["budgetMs"])
        self.assertEqual([], hits)
        hits, response = await self.bridge({
            "X-Guide-Budget-Ms": "8000",
            "X-Guide-Deadline-Ms": "9999999999999",
        })
        self.assertEqual(8000, response.json()["trace"]["budgetMs"])

    async def test_late_body_cannot_be_used_if_timer_was_not_scheduled(self):
        clock = [0]

        class Delayed(httpx.AsyncByteStream):
            async def __aiter__(self):
                clock[0] = 3.140
                yield b"[]"

        async def late(request):
            self.assertEqual(2.0, request.extensions["timeout"]["read"])
            self.assertEqual(0.25, request.extensions["timeout"]["pool"])
            self.assertEqual(0.5, request.extensions["timeout"]["connect"])
            self.assertRegex(request.headers["X-Guide-Read-Id"], r"^[a-f0-9]{32}$")
            self.assertEqual("1700000002000", request.headers["X-Guide-Read-Until-Ms"])
            return httpx.Response(200, stream=Delayed())

        async with httpx.AsyncClient(transport=httpx.MockTransport(late)) as client:
            java = Java(client, Turn(message=QUESTION))
            with (patch("assistant.runtime.io.monotonic", lambda: clock[0]),
                  patch("assistant.runtime.io.time_ns", return_value=1700000000000000000),
                  self.assertRaisesRegex(Fault, "timeout")):
                await java.get("public/shops")
        self.assertEqual(1, java.requests)
        self.assertEqual(0, java.retries)
        read, = java.reads
        self.assertEqual((200, "body", "timeout", 1140), (read["http"], read["phase"], read["status"], read["overrunMs"]))

    async def test_late_headers_stop_before_reading_body(self):
        clock = [0]
        closed = asyncio.Event()

        class Body(httpx.AsyncByteStream):
            async def __aiter__(self):
                raise AssertionError("unexpected body read")
                yield b"[]"

            async def aclose(self):
                closed.set()

        async def backend(request):
            clock[0] += 2
            return httpx.Response(200, stream=Body())

        async with httpx.AsyncClient(transport=httpx.MockTransport(backend)) as client:
            java = Java(client, Turn(message=QUESTION))
            with (patch("assistant.runtime.io.monotonic", lambda: clock[0]),
                  self.assertRaisesRegex(Fault, "timeout")):
                await java.get("public/shops")
        self.assertTrue(closed.is_set())
        self.assertEqual(1, java.requests)
        self.assertEqual("headers", java.reads[0]["phase"])

    async def test_children_inherit_remaining_tool_time_without_leaking_into_next_call(self):
        clock = [0]

        async def backend(request):
            return httpx.Response(200, json=[])

        async with httpx.AsyncClient(transport=httpx.MockTransport(backend)) as client:
            java = Java(client, Turn(message=QUESTION))
            with patch("assistant.runtime.io.monotonic", lambda: clock[0]):
                async with tool_budget(float("inf")):
                    clock[0] = 2.75
                    await asyncio.create_task(java.get("public/shops"))
                await java.get("public/shops")
        self.assertEqual([250, 2000], [r["budgetMs"] for r in java.reads])
        self.assertNotEqual(java.reads[0]["readId"], java.reads[1]["readId"])

    async def test_partial_response_closed_without_replay(self):
        closed = asyncio.Event()

        class Interrupted(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b"["
                raise httpx.ReadError(SECRET)

            async def aclose(self):
                closed.set()

        async def backend(request):
            return httpx.Response(200, stream=Interrupted())

        async with httpx.AsyncClient(transport=httpx.MockTransport(backend)) as client:
            java = Java(client, Turn(message=QUESTION))
            with self.assertRaisesRegex(Fault, "unavailable"):
                await java.get("public/shops")
        self.assertTrue(closed.is_set())
        self.assertEqual(1, java.requests)
        self.assertEqual("body", java.reads[0]["phase"])
        self.assertNotIn(SECRET, str(java.reads))

    async def test_pool_connect_and_expired_remote_read_are_not_retried(self):
        for failure, phase in [(httpx.PoolTimeout, "pool"), (httpx.ConnectTimeout, "connect"), (None, "body")]:
            async def backend(request):
                if failure:
                    raise failure(SECRET)
                return httpx.Response(408)

            async with httpx.AsyncClient(transport=httpx.MockTransport(backend)) as client:
                java = Java(client, Turn(message=QUESTION))
                with self.assertRaisesRegex(Fault, "timeout"):
                    await java.get("public/shops")
            self.assertEqual(1, java.requests)
            self.assertEqual(phase, java.reads[0]["phase"])
            self.assertNotIn(SECRET, str(java.reads))
