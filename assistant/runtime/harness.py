"""Small, inspectable LangGraph. Durable state is a validated summary, not a graph transcript."""

import asyncio
import json
import os
import re
from datetime import datetime
from time import monotonic, time_ns
from typing import TypedDict

import httpx
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from assistant.intent import Clarify

from .answer import compose
from .constraints import QUESTIONS, RESET, clarification, combine, extract, forbidden
from .io import Java, size, together, tool_budget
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
    def __init__(self, turn, client, emit, provider=None, server_now=None):
        self.turn = turn
        self.server_now = server_now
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
        self.recovery = None
        self.facts = None
        self.answer, self.shop, self.cards = "", None, []
        self.repaired = False
        self.round_limit, self.call_limit = MAX_ROUNDS, MAX_CALLS
        self.token_budget = None

    def stop(self, status, answer):
        self.trace["status"] = status
        self.shop, self.cards = None, []
        self.trace["evidence"] = []
        self.answer = answer
        return "end"

    async def prepare(self):
        if RESET.search(self.turn.message):
            # 清空搜索条件只移除计划和候选引用。撤权状态与业务筛选分开继承。
            empty = Memory(revoked=self.turn.memory.revoked, opted_in=self.turn.memory.opted_in)
            self.turn = self.turn.model_copy(update={"memory": empty, "history": []})
            self.plan = self.turn.memory.plan
        if re.search(
            r"撤回授权|撤销授权|收回授权|取消授权|不再授权|不授权|禁止查卡|不同意查|"
            r"(?:不再|不要再?|别再?|停止|拒绝|禁止|不允许).{0,6}(?:查询?|使用|读取|访问|调取).{0,8}(?:次卡|卡券|权益|我的卡)",
            self.turn.message,
        ):
            self.turn.memory.revoked = True
            self.plan = self.plan.model_copy(update={"card": False})
            return self.stop(
                "clarify", "已停止本对话的权益查询。清空找馆条件也不会恢复。需要时请重新勾选授权并提问。"
            )
        restore = bool(self.turn.grant and re.fullmatch(r"(?:我)?(?:重新|再次)授权[。！!]?", self.turn.message))
        if restore:
            self.turn.memory.revoked = False
        if refusal := forbidden(self.turn.message):
            return self.stop("clarify", refusal)
        self.emit("整理你的条件与到访时间")
        start = monotonic()
        # 内部桥接传入 Java Timebox，命令行和旧桥接仍从只读接口获取同一业务时间。
        now = self.server_now
        self.trace["clockSource"] = "bridge" if now is not None else "http"
        if now is None:
            now = datetime.fromisoformat((await self.java.get("public/clock"))["now"])
        self.trace["clockMs"] = ms(start)
        self.messages = [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": briefing(self.turn, now)},
        ]
        # Live interpretation happens BEFORE the independent deterministic checks, even on unfamiliar phrasing.
        interpretation = None
        if isinstance(self.provider, Live):
            limits = self.provider.configure()
            self.round_limit, self.call_limit = limits.rounds, limits.tools
            self.token_budget = limits.reported_tokens
        if self.provider.mode == "live":
            _, interpretation = await self._decision([], understanding=True)
            if interpretation.intent == "refuse":
                return self.stop("clarify", "只提供找馆与本人授权的只读查询。")
        self.plan = extract(self.turn.history, self.turn.message, now, self.turn.memory)
        # Freeze user edits *before* optional model additions and before reading any facts.
        # Only a new explicit grant can authorize another personal read.
        self.recovery = Memory(
            plan=self.plan.model_copy(update={"card": False}),
            turns=self.turn.memory.turns + 1,
            revoked=self.turn.memory.revoked,
        )
        if restore and self.turn.memory.pending_card:
            self.plan.card = True
        if interpretation:
            self.plan = combine(self.plan, interpretation, self.turn)
            if interpretation.intent == "clarify":
                return self.stop("clarify", QUESTIONS[interpretation.missing or "unknown"])
        if self.plan.card and (not self.turn.grant or self.turn.memory.revoked):
            return self.stop("denied", QUESTIONS["scope"])
        if question := clarification(self.plan, now):
            return self.stop("clarify", question)
        self.messages.append(
            {"role": "system", "content": "已绑定的约束与偏好 " + self.plan.model_dump_json()}
        )
        self.trace.update(**self.plan.window(), sport=self.plan.sport)
        self.facts = Evidence(self.java, self.plan, now, self.turn.memory)
        return "choose"

    async def _decision(self, tools, understanding=False):
        if self.trace["rounds"] >= self.round_limit:
            raise Fault("limit")
        schema = size(tools) if tools else 0
        sent = (self.provider.interpretation_input(self.messages)
                if understanding and isinstance(self.provider, Live) else self.messages)
        inputs = size(sent)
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
            totals = self.trace.setdefault("usage", {})
            for key, amount in usage.items():
                totals[key] = totals.get(key, 0) + amount
        # Usage is reported after billing. A missing report must not open an unlimited loop.
        if self.token_budget is not None and (
            "total_tokens" not in usage or self.trace["usage"]["total_tokens"] >= self.token_budget
        ):
            raise Fault("limit")
        if len(calls) + len(self.trace["calls"]) > self.call_limit or size(calls) > 4096 or len(calls) > 5:
            raise Fault("limit")
        if len({c["id"] for c in calls}) != len(calls):
            raise Fault("bad_output")
        return calls, reply

    async def choose(self):
        self.exposed = self.facts.available(self.turn.strategy)
        try:
            self.batch, self.proposal = await self._decision(definitions(self.exposed))
        except Fault as exc:
            if str(exc) == "bad_output":
                # Malformed proposals may lose their usage report. Never issue another
                # request with an unknown balance under an explicit token budget.
                if self.token_budget is not None and "tokens" not in self.trace["model"][-1]:
                    raise Fault("limit") from None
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
                async with tool_budget(self.java.deadline):
                    value = await self.facts.fetch(name, shop)
                entry["status"] = "ok"
                return value
            except (asyncio.TimeoutError, httpx.TimeoutException):
                entry["status"] = "timeout"
                raise Fault("timeout") from None
            except Fault as exc:
                entry["status"] = str(exc)
                raise
            except asyncio.CancelledError:
                entry["status"] = "cancelled"
                raise
            finally:
                entry.setdefault("status", "bad_data")
                entry["ms"] = ms(started)

        results = await together(*(read(*job) for job in jobs))
        values = {}
        for (entry, name, shop), result in zip(jobs, results):
            self.facts.apply(name, shop, result)
            values[id(entry)] = result
        # 同批查卡与搜索都完成后，交集只发送一次，另一条工具消息仍须按 ID 回执。
        parallel_search = any(name == "find_gyms" for _, name, _ in jobs)
        for entry, call in records:
            name = entry["name"]
            if entry["status"] != "ok":
                payload = {"error": entry["status"]}
                entry["summary"] = "忽略重复请求或纠正参数"
            elif name in ("find_gyms", "my_passes"):
                payload = (
                    {"checkedPass": True} if name == "my_passes" and parallel_search
                    else self.facts.public_summary()
                )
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
            started = monotonic()
            async with tool_budget(self.java.deadline):
                probes = [self.facts.fetch("confirm_gym", shop)]
                if self.plan.card:
                    probes.append(self.facts.fetch("my_passes", None))
                verified = await together(*probes)
            self.trace["finalCheck"] = {"reads": len(probes), "ms": ms(started)}
            if self.plan.card and verified[-1].get(shop) != self.facts.passes.get(shop):
                raise Fault("conflict")
        self.answer, self.shop, self.cards = compose(self.facts, self.proposal, self.trace)
        if self.proposal.decision == "clarify":
            self.trace["status"] = "clarify"
        return "end"

    def result(self, started):
        memory = self.turn.memory.model_copy(deep=True)
        memory.opted_in = bool(self.turn.grant and not memory.revoked)
        if self.trace["status"] in ("ok", "clarify", "denied"):
            # 拒绝查卡后普通找馆仍可用。只有紧接着明确重新授权才恢复刚才的筛选。
            memory.pending_card = self.trace["status"] == "denied" and self.plan.card
            memory.plan = self.plan.model_copy(update={"card": False}) if memory.pending_card else self.plan
            memory.turns += 1
        if self.facts and self.trace["status"] == "ok":
            self.trace["excluded"] = dict(self.facts.excluded)
            self.trace["scope"] = {"truncated": self.facts.truncated, "scanned": len(self.facts.venues or [])}
            memory.previous = [card["id"] for card in self.cards]
            memory.selected = self.shop
            memory.wall = self.facts.pair(self.shop)[1].id if self.shop else None
        recovering = self.trace["status"] not in ("ok", "clarify", "denied") and self.recovery
        if recovering:
            memory = self.recovery
        self.trace.update(
            ms=ms(started),
            callCount=len(self.trace["calls"]),
            httpCalls=self.java.requests,
            retries=self.java.retries,
            reads=self.java.reads,
            summaryBytes=size(memory.model_dump(mode="json")),
        )
        self.trace["linkedReads"] = self.java.linked
        if self.java.pass_instance:
            self.trace["passInstance"] = self.java.pass_instance
        data = {
            "answer": self.answer,
            "access": {"allowed": memory.opted_in, "revoked": memory.revoked},
            "shopId": self.shop,
            "mode": self.provider.mode,
            "trace": self.trace,
            "conditions": self.plan.hints,
            "candidates": self.cards,
        }
        result = {"type": "result", "data": data, "memory": memory.model_dump(mode="json")}
        if recovering:
            result["recovery"] = memory.model_dump(mode="json", exclude_defaults=True)
        return result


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


async def execute(turn: Turn, client, emit=lambda _: None, provider=None, budget=None, *,
                  deadline_ms=None, server_now=None):
    started = monotonic()
    # 同机进程在开始执行时扣除传输、排队时间。墙钟回拨也不能突破相对时限。
    received_ms = time_ns() // 1_000_000
    run = Harness(turn, client, emit, provider, server_now)
    maximum = 25 if run.provider.mode == "live" else 9
    budget = maximum if budget is None else min(maximum, budget)
    if deadline_ms is not None:
        budget = min(budget, max(0, deadline_ms - received_ms) / 1000)
    run.trace["budgetMs"] = round(budget * 1000)
    run.java.deadline = started + budget
    try:
        if budget <= 0:
            raise TimeoutError
        with tracing_context(enabled=False):
            await asyncio.wait_for(
                GRAPH.ainvoke({"route": "prepare"}, context=run, config={"recursion_limit": 24}),
                timeout=max(0, run.java.deadline - monotonic()),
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
    # 单调时钟可能先于被延迟调度的 asyncio 定时器过期。迟到的成功不能提交摘要。
    if monotonic() >= run.java.deadline:
        run.stop("timeout", FAILURES["timeout"])
    return run.result(started)
