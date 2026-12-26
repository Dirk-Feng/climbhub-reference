"""Small, inspectable LangGraph. Durable state is a validated summary, not a graph transcript."""

import asyncio
import json
import os
import re
from datetime import datetime
from time import monotonic
from typing import TypedDict

import httpx
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from assistant.intent import Clarify

from .answer import compose
from .constraints import QUESTIONS, clarification, combine, extract, forbidden
from .io import Java, size
from .policy import SYSTEM, Live, Offline, briefing
from .schema import Fault, Memory, Turn
from .tools import TOOLS, Evidence, definitions

MAX_ROUNDS, MAX_CALLS, MAX_CONTEXT = 6, 8, 24576
FAILURES = {
    "timeout": "查询超时，无法核实最新情况，请稍后重试。",
    "configuration": "请检查模型或本地服务配置。",
    "denied": QUESTIONS["scope"],
    "conflict": "查询时的业务记录不一致，请重新查询最新排期与票价。",
    "limit": "已达到查询预算，未完整核实，暂不推荐。",
}


def ms(start):
    return round((monotonic() - start) * 1000, 2)


def mode():
    return "live" if os.getenv("CLIMBHUB_MODEL_MODE") == "live" else "offline"


class Harness:
    def __init__(self, turn, client, emit, provider=None):
        self.turn = turn
        self.java = Java(client, turn)
        self.provider = provider or (Live(client) if mode() == "live" else Offline())
        self.emit = emit
        self.trace = {
            "id": turn.traceId,
            "strategy": turn.strategy,
            "rounds": 0,
            "calls": [],
            "model": [],
            "schemaBytes": 0,
            "toolCount": 0,
            "status": "ok",
            "excluded": {},
            "evidence": [],
        }
        self.messages = []
        self.plan = turn.memory.plan
        self.facts = None
        self.answer, self.shop, self.cards = "", None, []
        self.repaired = False

    def stop(self, status, answer):
        self.trace["status"] = status
        self.answer = answer
        return "end"

    async def prepare(self):
        if re.search(r"清空条件|重新开始|重来|从头找", self.turn.message):
            self.turn = self.turn.model_copy(update={"memory": Memory(), "history": []})
            self.plan = self.turn.memory.plan
        if re.search(
            r"撤回授权|撤销授权|收回授权|取消授权|不再授权|不授权|禁止查卡|不同意查", self.turn.message
        ):
            self.turn.memory.revoked = True
            self.plan = self.plan.model_copy(update={"card": False})
            return self.stop(
                "clarify", "已停止本对话的权益查询。请同时取消勾选授权。如需再查，勾选后说「重新授权」。"
            )
        if self.turn.grant and re.search("重新授权|再次授权", self.turn.message):
            self.turn.memory.revoked = False
        if refusal := forbidden(self.turn.message):
            return self.stop("clarify", refusal)
        self.emit("整理你的条件与到访时间")
        start = monotonic()
        now = datetime.fromisoformat((await self.java.get("public/clock"))["now"])
        self.trace["clockMs"] = ms(start)
        self.messages = [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": briefing(self.turn, now)},
        ]
        # Live interpretation happens BEFORE the independent deterministic checks, even on unfamiliar phrasing.
        interpretation = None
        if self.provider.mode == "live":
            _, interpretation = await self._decision([], understanding=True)
            if interpretation.intent == "refuse":
                return self.stop("clarify", "只提供找馆与本人授权的只读查询。")
        self.plan = extract(self.turn.history, self.turn.message, now, self.turn.memory)
        if interpretation:
            self.plan = combine(self.plan, interpretation, self.turn)
            if interpretation.intent == "clarify":
                return self.stop("clarify", QUESTIONS[interpretation.missing or "unknown"])
        if question := clarification(self.plan, now):
            return self.stop("clarify", question)
        if self.plan.card and (not self.turn.grant or self.turn.memory.revoked):
            return self.stop("denied", QUESTIONS["scope"])
        self.messages.append(
            {"role": "system", "content": "已绑定的约束与偏好 " + self.plan.model_dump_json()}
        )
        self.trace.update(**self.plan.window(), sport=self.plan.sport)
        self.facts = Evidence(self.java, self.plan, now, self.turn.memory)
        return "choose"

    async def _decision(self, tools, understanding=False):
        if self.trace["rounds"] >= MAX_ROUNDS:
            raise Fault("limit")
        schema = size(tools) if tools else 0
        inputs = size(self.messages)
        if schema + inputs > MAX_CONTEXT:
            raise Fault("limit")
        self.trace["toolCount"] = max(self.trace["toolCount"], len(tools))
        self.trace["schemaBytes"] += schema
        self.trace["rounds"] += 1
        stage = {
            "phase": "understand" if understanding else "choose",
            "inputBytes": inputs,
            "schemaBytes": schema,
            "tools": [t["function"]["name"] for t in tools],
        }
        self.trace["model"].append(stage)
        start = monotonic()
        try:
            if understanding:
                calls, reply, usage = await self.provider.understand(self.messages)
            else:
                calls, reply, usage = await self.provider.choose(self.messages, tools, self.facts)
        finally:
            stage["ms"] = ms(start)
        if self.provider.mode == "live" and usage:
            stage["tokens"] = usage
        if len(calls) + len(self.trace["calls"]) > MAX_CALLS or size(calls) > 4096 or len(calls) > 5:
            raise Fault("limit")
        return calls, reply

    async def choose(self):
        self.exposed = self.facts.available(self.turn.strategy)
        try:
            self.batch, self.proposal = await self._decision(definitions(self.exposed))
        except Fault as exc:
            if str(exc) == "bad_output":
                return self.repair()
            raise
        if not self.batch:
            return "verify"
        self.messages.append({"role": "assistant", "content": None, "tool_calls": self.batch})
        return "tools"

    def repair(self):
        if self.repaired:
            raise Fault("incomplete")
        self.repaired = True
        self.trace["fallback"] = "request_correction"
        self.messages.append(
            {"role": "system", "content": "结构或证据不完整，请补查尚缺的信息，复核所选候选或提出追问。"}
        )
        return "choose"

    async def dispatch(self):
        # Validate the whole batch against the same pre-call state, then run independent I/O.
        jobs = []
        records = []
        for call in self.batch:
            fn = call["function"]
            name = fn["name"]
            entry = {"name": name if name in TOOLS else "unknown", "batch": self.trace["rounds"]}
            self.trace["calls"].append(entry)
            entry["ms"] = 0
            try:
                try:
                    args = json.loads(fn["arguments"])
                except (TypeError, ValueError):
                    raise Fault("bad_arguments") from None
                shop = self.facts.validate(name, args, self.exposed)
                if shop:
                    entry["shopId"] = shop
                jobs.append((entry, name, shop))
            except Fault as exc:
                entry["status"] = str(exc)
                if str(exc) not in ("duplicate", "bad_arguments"):
                    raise
            records.append((entry, call))
        if jobs:
            self.emit(
                "并行核对公开排期和条件"
                if len(jobs) > 1
                else {
                    "find_gyms": "查询公开馆、墙区和票价",
                    "confirm_gym": "复核候选最新安排",
                    "my_passes": "核对本人次卡范围",
                    "calendar": "查询营业日历",
                    "market": "核对活动和货量",
                    "peer_samples": "汇总岩友反馈",
                }[jobs[0][1]]
            )

        async def read(entry, name, shop):
            started = monotonic()
            try:
                value = await asyncio.wait_for(self.facts.fetch(name, shop), timeout=3)
                entry["status"] = "ok"
                return value
            except (asyncio.TimeoutError, httpx.TimeoutException):
                entry["status"] = "timeout"
                raise Fault("timeout") from None
            except Fault as exc:
                entry["status"] = str(exc)
                raise
            finally:
                entry.setdefault("status", "bad_data")
                entry["ms"] = ms(started)

        results = await asyncio.gather(*(read(*job) for job in jobs), return_exceptions=True)
        values = {}
        for (entry, name, shop), result in zip(jobs, results):
            if isinstance(result, BaseException):
                raise result
            self.facts.apply(name, shop, result)
            values[id(entry)] = result
        for entry, call in records:
            name = entry["name"]
            if entry["status"] != "ok":
                payload = {"error": entry["status"]}
                entry["summary"] = "忽略重复请求或纠正参数"
            elif name in ("find_gyms", "my_passes"):
                payload = self.facts.public_summary()
                entry["summary"] = (
                    f"读取 {len(self.facts.venues)} 家公开馆"
                    if name == "find_gyms"
                    else "已核对授权权益"
                )
            else:
                payload = values[id(entry)]
                entry["summary"] = {
                    "confirm_gym": "关键事实一致",
                    "calendar": "已复核当日排期",
                    "market": "已核对在售与活动",
                    "peer_samples": "已核对分组样本",
                }[name]
            entry["bytes"] = size(payload)
            if entry["bytes"] > 3072:
                raise Fault("too_large")
            self.messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                }
            )
        return "choose"

    async def verify(self):
        self.emit("检查推荐依据与限制")
        if (
            not self.proposal
            or self.proposal.decision != "clarify"
            and not self.facts.ready(self.proposal.shopId)
        ):
            return self.repair()
        if (
            self.provider.mode == "live"
            and self.proposal.decision == "recommend"
            and self.proposal.shopId
        ):
            # Provider latency can be material. Revalidate the selected shop just before returning it.
            shop = self.proposal.shopId
            probes = [self.facts.fetch("confirm_gym", shop)]
            if self.plan.card:
                probes.append(self.facts.fetch("my_passes", None))
            started = monotonic()
            verified = await asyncio.wait_for(asyncio.gather(*probes), 3)
            self.trace["finalCheck"] = {"reads": len(probes), "ms": ms(started)}
            if self.plan.card and verified[-1].get(shop) != self.facts.passes.get(shop):
                raise Fault("conflict")
        self.answer, self.shop, self.cards = compose(self.facts, self.proposal, self.trace)
        if self.proposal.decision == "clarify":
            self.trace["status"] = "clarify"
        return "end"

    def result(self, started):
        memory = self.turn.memory.model_copy(deep=True)
        if self.trace["status"] in ("ok", "clarify", "denied"):
            memory.plan = self.plan
            memory.turns += 1
        if self.facts and self.trace["status"] == "ok":
            self.trace["excluded"] = dict(self.facts.excluded)
            memory.previous = [card["id"] for card in self.cards]
            memory.selected = self.shop
            memory.wall = self.facts.pair(self.shop)[1].id if self.shop else None
        self.trace.update(
            ms=ms(started),
            callCount=len(self.trace["calls"]),
            httpCalls=self.java.requests,
            retries=self.java.retries,
            summaryBytes=size(memory.model_dump(mode="json")),
        )
        self.trace["linkedReads"] = self.java.linked
        if self.java.pass_instance:
            self.trace["passInstance"] = self.java.pass_instance
        data = {
            "answer": self.answer,
            "shopId": self.shop,
            "mode": self.provider.mode,
            "trace": self.trace,
            "conditions": self.plan.hints,
            "candidates": self.cards,
        }
        return {"type": "result", "data": data, "memory": memory.model_dump(mode="json")}


class State(TypedDict):
    route: str


def workflow():
    # Graph events contain only routing decisions, not credentials or raw tool results.
    graph = StateGraph(State, context_schema=Harness)
    for name in ("prepare", "choose", "tools", "verify"):

        async def run(state: State, runtime: Runtime[Harness], *, _name=name):
            handler = getattr(runtime.context, "dispatch" if _name == "tools" else _name)
            return {"route": await handler()}

        graph.add_node(name, run)
        graph.add_conditional_edges(
            name,
            lambda state: state["route"],
            {"choose": "choose", "tools": "tools", "verify": "verify", "end": END},
        )
    graph.add_edge(START, "prepare")
    return graph.compile(checkpointer=False)


GRAPH = workflow()


async def execute(turn: Turn, client, emit=lambda _: None, provider=None, budget=None):
    started = monotonic()
    run = Harness(turn, client, emit, provider)
    try:
        with tracing_context(enabled=False):
            await asyncio.wait_for(
                GRAPH.ainvoke({"route": "prepare"}, context=run, config={"recursion_limit": 24}),
                timeout=budget or (25 if run.provider.mode == "live" else 9),
            )
    except Clarify as exc:
        run.stop("clarify", str(exc))
    except (asyncio.TimeoutError, httpx.TimeoutException):
        run.stop("timeout", FAILURES["timeout"])
    except (
        Fault,
        httpx.HTTPError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        RecursionError,
        OverflowError,
    ) as exc:
        reason = str(exc) if isinstance(exc, Fault) else "bad_data"
        run.stop(reason, FAILURES.get(reason, "未取得完整可靠的事实，暂时无法推荐，请稍后再试。"))
    return run.result(started)
