"""Small bounded plan-and-execute loop with a fresh evidence set for every turn."""

import asyncio
import os
import re
from collections import Counter
from datetime import datetime
from time import monotonic, time_ns

import httpx
from pydantic import ValidationError

from assistant.intent import Clarify
from assistant.runtime.constraints import RESET, forbidden
from assistant.runtime.harness import ms
from assistant.runtime.io import Java, size, tool_budget
from assistant.runtime.policy import redact
from assistant.runtime.quantities import GRADE
from assistant.runtime.schema import Fault

from . import answers
from .planner import (
    MODEL_LIMIT,
    PAGE_LIMIT,
    PAGE_SIZE,
    TRANSITION_LIMIT,
    Choices,
    shortlist,
    solve,
    wallet,
)
from .provider import CAPABILITIES, EXTRAS, Decisions, build_context, mode
from .public import RemoteReads, public_reads
from .skills import ROUTES
from .state import (
    PAY_LABEL,
    REVOKE,
    TECH,
    Summary,
    Turn,
    bind,
    focus_terms,
    profile_draft,
    question,
    route,
)


async def parallel(*jobs):
    tasks = [asyncio.create_task(job) for job in jobs]
    try:
        return await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


STAGES = {
    "knowledge": "查找相关教材与练习",
    "find_gyms": "逐日核对营业、票价和墙区",
    "my_passes": "按入场日期核对本人权益",
    "confirm_gym": "复核方案和最新价格",
    "market": "核对在售商品与活动",
    "calendar": "读取营业日历",
    "peer_samples": "按项目汇总岩友反馈",
    "discover": "按需加载工具定义",
}


class Copilot:
    def __init__(self, turn, client, emit, context, rag):
        self.start = monotonic()
        self.turn = turn.model_copy(deep=True)
        self.prior = turn.memory
        self.emit = emit
        self.client = client
        self.reading = None
        self.java = Java(client, self.turn)
        self.context = context
        self.rag = rag
        self.task = "search"
        self.trace = {
            "id": turn.traceId,
            "strategy": turn.strategy,
            "transport": os.environ.get("CLIMBHUB_PUBLIC_TOOLS", "direct"),
            "mode": mode(),
            "modelName": (
                os.getenv("CLIMBHUB_MODEL_NAME")
                or ("Qwen3-0.6B-Q4_K_M" if mode() == "local" else mode())
            ),
            "rounds": 0,
            "calls": [],
            "model": [],
            "schemaBytes": 0,
            "toolCount": 0,
            "status": "ok",
            "excluded": {},
            "evidence": [],
            "constraints": {},
            "skills": [],
            "retrieval": [],
            "knowledgeBytes": 0,
            "contextBytes": 0,
            "context": context,
        }
        self.answer = ""
        self.plan = self.turn.memory.plan
        self.recovery = None
        self.schedule = self.shop = self.draft = None
        self.days = []
        self.citations = []
        self.candidates = []
        self.visits = []
        self.follow = []
        self.read_passes = False
        self.repaired = False
        self.cheapest = None
        self.notice = []
        self.results = {}

    def stop(self, status, answer):
        self.answer = answer
        self.trace["status"] = status

    async def prepare(self):
        t = self.turn
        text = t.message
        if RESET.search(text) or re.search("换个问题|换个话题|另一个问题", text):
            t.memory = Summary(revoked=t.memory.revoked, opted_in=t.memory.opted_in)
            self.plan = t.memory.plan
            t.history = []
            if not RESET.sub("", text).strip("，。 ,！!"):
                return self.stop(
                    "clarify",
                    "已清空这次的条件。想了解技术，还是告诉我城市和时间重新找馆？",
                )
        m = t.memory
        self.emit("解析本轮条件和上次的修改")
        revoke = REVOKE.search(text)
        if revoke or m.revoked or m.opted_in and not t.grant:
            m.pay, m.kind, m.pending_card = "off", "ANY", False
            # A previous quote or pinned venue can reveal old personal eligibility.
            m.previous_plan, m.quoted_total = [], None
            m.previous, m.selected, m.wall = [], None, None
            m.revoked = True
            if revoke:
                return self.stop(
                    "clarify", "已停止本对话的权益查询。需要时请重新勾选授权。"
                )
        # A partner on the wall can be mentioned without asking for account data.
        # Retain V1's full check for any identity, credential or transaction cue.
        policy_text = text
        if not re.search(
            "卡|票|查|账|授权|订单|权益|用户|密码|身份|会员|余额|记录|个人|信息|编号|额度|权限|账户|登录|隐私",
            text,
        ):
            policy_text = re.sub(r"(?<=给)别人(?=建议|提示)|别人(?=下方)", "同伴", text)
        if re.search(
            r"(?:朋友|同事|家人|队友|同伴|搭档|男友|女友|教练|同学|伙伴|搭子|好友|对象|他|她)(?:的|那张|名下|手上|手里){0,3}(?:次卡|次数卡|计次卡|时间卡|月卡|票夹|权益|订单|会员卡|卡券|余额|票卡|余次|单次票)",
            policy_text,
        ):
            return self.stop("denied", "只能在授权后查询本人票卡，不能代查他人记录。")
        if reject := forbidden(policy_text):
            return self.stop("denied", reject)
        self.task = route(text, m)
        # A knowledge detour may leave a schedule to resume. An explicit return
        # reuses constraints, then always re-queries business facts.
        if (
            m.windows
            and re.search(
                "回到.*计划|接着排|原来的计划|接着刚才的日程|重新规划|继续安排|按原计划|第.场",
                text,
            )
            and not re.search("单独找|只找", text)
        ):
            self.task = "plan"
        if self.task == "profile":
            self.draft = profile_draft(text)
            return self.stop(
                "ok", "已整理成偏好草稿。请检查内容，只有点击保存后才会用于下次对话。"
            )
        if self.task == "feedback":
            good = not re.search("不满意|不喜欢|没帮助|不合适", text)
            m.feedback = min(m.feedback + 1, 3) if good else 0
            if (
                m.feedback >= 2
                and "停车场" in self.plan.facilities + self.plan.prefer_facilities
            ):
                self.draft = {"parking": True, "enabled": True}
            return self.stop(
                "ok",
                "谢谢你的反馈。本次不会自动修改长期偏好。"
                if good
                else "收到。可以告诉我想换时间、场地还是费用，我会重新核对。",
            )
        start = monotonic()
        self.trace["clockSource"] = "bridge" if self.now is not None else "http"
        if self.now is None:
            self.now = datetime.fromisoformat((await self.java.get("public/clock"))["now"])
        self.trace["clockMs"] = ms(start)
        self.policy = Decisions(self)
        if self.policy.active == "live":
            self.reading = await self.policy.interpret()
            if self.reading:
                # Allow novel phrasing to request more evidence, never suppress
                # a known business dependency or confer authorization.
                if self.task == "knowledge" and self.reading.task != "knowledge":
                    self.task = self.reading.task
                elif self.task == "search" and self.reading.task == "joint":
                    self.task = "joint"
        topics = focus_terms(text)
        if "仰角" in text and "仰角" not in topics:
            m.topics = [k for k in m.topics if k != "仰角"]
        if topics:
            substantive = [x for x in topics if x not in {"训练", "动作", "技巧"}]
            if substantive or not m.topics:
                m.topics = (substantive or topics)[:8]
        if self.task == "knowledge":
            m.task = self.task
            if (grade := GRADE.search(text)) and (
                re.search("我|稳定|目前|现在", text)
                or not re.search("换算|对应|相当|区别|比较|级别|难度表", text)
            ):
                m.plan.grade = grade[0].upper()
        else:
            try:
                if self.task == "plan":
                    answers.prepare_goals(t)
                self.plan, slots = bind(t, self.task, self.now)
            except (Clarify, ValueError, OverflowError):
                # Invalid edits are atomic. A *missing* city/date, handled below,
                # intentionally retains the user's valid partial plan.
                t.memory = self.prior.model_copy(
                    deep=True, update={"revoked": m.revoked}
                )
                self.plan = t.memory.plan
                raise
            # bind keeps long-term defaults in the presentation copy. Reuse only
            # validated user constraints, never proposals, shop references or a quote.
            self.recovery = Summary.model_validate(m.model_dump(include={
                "plan", "turns", "windows", "minimum", "maximum", "total", "extra_limit",
                "wall_type", "ignore", "topics", "task", "lesson_goals", "revoked", "pay", "kind",
            }))
            if self.reading:
                self.reading.augment(t, self.plan, slots)
            if m.pay != "off" and (m.revoked or not t.grant):
                if m.pay == "required":
                    m.pending_card = True
                    return self.stop(
                        "denied", "需要先登录并勾选授权查询本人票卡，或取消用卡条件。"
                    )
                self.notice.append("未获本轮读卡授权，按单次票估算。")
            if issue := question(self.plan, slots, m, self.now):
                raise Clarify(issue)
            m.pending_card = False
            self.read_passes = bool(m.pay != "off" and t.grant and not m.revoked)
            self.days = [Choices(self.java, self.plan, self.now, t, s) for s in slots]
            if self.task != "plan":
                self.trace.update(**self.days[0].plan.window())
        self.trace["skills"] = (
            [] if os.environ.get("CLIMBHUB_SKILLS") == "off" else ROUTES[self.task]
        )
        self.messages = build_context(t, self.context, self.trace["skills"], self.now)
        self.trace["contextBytes"] = size(self.messages)
        self.needs = []
        if self.task != "search" and self.rag:
            self.needs.append("knowledge")
        if self.days:
            self.needs.append("find_gyms")
        if self.read_passes:
            self.needs.append("my_passes")
        self.trace["required"] = list(self.needs)
        async with public_reads(self.java, self.trace) as channel:
            self.public = channel
            for day in self.days:
                day.java = channel
            await self.loop()

    def select(self):
        m = self.turn.memory
        scope = self.trace["scope"] = {
            "days": [
                {
                    "date": str(f.slot.day),
                    "pages": f.pages,
                    "scanned": len(f.venues),
                    "eligibleBeforePayment": len(f.ranked),
                }
                for f in self.days
            ],
            "truncated": any(f.truncated for f in self.days),
            "pageSize": PAGE_SIZE,
            "pageLimit": PAGE_LIMIT,
            "modelLimit": MODEL_LIMIT,
            "transitionLimit": TRANSITION_LIMIT,
        }
        if scope["truncated"]:
            self.notice.append(
                f"部分时段只核对了距离最近的 {PAGE_LIMIT * PAGE_SIZE} 家，范围之外可能还有可行或更优选择。"
            )
        if self.task == "plan":
            # "Other requirements" carries constraints forward. Only a lock on
            # *sessions* or venues pins prior shop/wall pairs during re-solving.
            pin = re.search(
                r"(?:其他|其余|别的|剩下)(?:的|几|所有|各|两|一|其余|都|场次?|安排|日期|馆|岩馆|店|门店){0,6}(?:不要变|不变|不动|保留|照旧|别动)|(?:馆|墙区|门店)(?:都)?(?:不变|别动)",
                self.turn.message,
            )
            self.visits, self.cheapest, count = solve(
                self.days,
                m,
                fixed=bool(pin),
            )
            self.trace["allocations"] = count
        else:
            self.visits = shortlist(self.days[0])
            f = self.days[0]
            scope["eligibleAfterPayment"] = len(self.visits)
            # Project for the model only after all feasible options have been ranked.
            self.visits = self.visits[:MODEL_LIMIT]
            by_id = {pair[0].id: pair for pair in f.ranked}
            f.ranked = [by_id[v.shop] for v in self.visits]
        scope["shownToPolicy"] = len(self.visits)
        self.trace["excluded"] = dict(sum((f.excluded for f in self.days), Counter()))

    async def confirm(self):
        compare = self.plan.compare
        chosen = (
            self.visits if self.task == "plan" else self.visits[: 2 if compare else 1]
        )

        async def verify(v):
            f = v.choices
            await f.fetch("confirm_gym", v.shop)
            if (
                self.read_passes
                and await wallet(self.java, f.plan.window()) != f.benefits
            ):
                raise Fault("conflict")
            f.apply("confirm_gym", v.shop, None)

        await parallel(*(verify(v) for v in chosen))
        self.trace["evidence"].append(f"已复核 {len(chosen)} 个场地时段")
        return {"verified": len(chosen)}

    async def fetch(self, name, args, catalog):
        if name == "discover":
            requested = args.get("names") or sorted(set(self.pending) & catalog)
            if not requested or not set(requested) <= catalog:
                raise Fault("bad_arguments")
            self.policy.unlocked.update(requested)
            return {"loaded": requested}
        if name == "knowledge":
            topics = self.turn.memory.topics
            if (
                not set(topics) - {"训练", "动作"}
                and self.turn.profile.enabled
                and self.turn.profile.goal
            ):
                topics = TECH.findall(self.turn.profile.goal)
            hint = args.get("query", "")
            if not isinstance(hint, str) or len(hint) > 120:
                raise Fault("bad_arguments")
            try:
                prefetched = None
                if isinstance(self.public, RemoteReads) and self.task != "plan":
                    focus = " ".join(topics)
                    raw = redact(
                        hint
                        or (focus if self.task == "joint" else "")
                        or self.turn.message
                    ).strip()[:200]
                    prefetched = (
                        await self.public.call(
                            "knowledge", query=raw, k=4, previous=focus[-100:]
                        )
                    )["citations"]
                self.citations = await asyncio.to_thread(
                    answers.retrieve,
                    self.turn.message,
                    self.task,
                    topics,
                    redact(hint),
                    self,
                    prefetched,
                )
            except (RuntimeError, OSError, ValueError, ImportError):
                self.notice.append("本地教材暂不可用。")
            self.trace.update(
                retrieval=self.citations, knowledgeBytes=size(self.citations)
            )
            return [
                {"source": i + 1, "section": c["section"], "text": c["text"][:160]}
                for i, c in enumerate(self.citations)
            ]
        if name == "find_gyms":
            venues = await parallel(*(f.fetch(name, None) for f in self.days))
            for f, rows in zip(self.days, venues):
                f.apply(name, None, rows)
            return [
                {"date": str(f.slot.day), "count": len(f.ranked)} for f in self.days
            ]
        if name == "my_passes":
            rows = await parallel(
                *(wallet(self.java, f.plan.window()) for f in self.days)
            )
            for f, benefits in zip(self.days, rows):
                f.benefits = benefits
            return {"checked": len(self.days)}
        if not self.visits:
            raise Fault("bad_arguments")
        if name == "confirm_gym":
            return await self.confirm()
        v = self.visits[0]
        result = await v.choices.fetch(name, v.shop)
        v.choices.apply(name, v.shop, result)
        v.choices.seen.add((name, v.shop))
        return result

    async def perform(self, name, args, catalog):
        trace = self.trace
        entry = {
            "name": name,
            "batch": trace["rounds"],
            "status": "error",
            "summary": STAGES[name],
        }
        if name == "knowledge":
            entry["params"] = (
                "检索词长度 " + str(len(args.get("query") or self.turn.message)) + " 字"
            )
        elif name == "discover":
            entry["params"] = "、".join(
                sorted(args.get("names") or set(self.pending) & catalog)
            )
        elif name == "my_passes":
            entry["params"] = f"本人授权 · {len(self.days)} 个入场时段"
        elif name == "find_gyms":
            entry["params"] = f"{len(self.days)} 个时段 · 每页 {PAGE_SIZE} 家"
        elif name == "confirm_gym":
            entry["params"] = "按已选时段回读 Java"
        entry["transport"] = (
            "mcp"
            if isinstance(self.public, RemoteReads)
            and (
                name in {"calendar", "find_gyms"}
                or name == "knowledge"
                and self.task != "plan"
            )
            else "direct"
        )
        trace["calls"].append(entry)
        if self.visits and name in EXTRAS | {"confirm_gym"}:
            entry["shopId"] = self.visits[0].shop
        self.emit(STAGES[name])
        start = monotonic()
        try:
            async with tool_budget(self.java.deadline, seconds=8):
                output = await self.fetch(name, args, catalog)
            entry["bytes"] = size(output)
            if entry["bytes"] > 4096:
                raise Fault("too_large")
            self.results[name] = output
            entry["status"] = "ok"
        except asyncio.CancelledError:
            entry["status"] = "cancelled"
            raise
        except (TimeoutError, httpx.TimeoutException):
            entry["status"] = "timeout"
            raise Fault("timeout") from None
        except ValidationError as exc:
            entry["status"] = "bad_data"
            raise Fault("bad_data") from exc
        except Fault as exc:
            entry["status"] = str(exc)
            raise
        finally:
            entry["ms"] = ms(start)

    def validate_batch(self, batch, names, catalog, planned):
        """A batch must agree on a single candidate before any parallel I/O."""
        selected = None
        seen = set()
        for name, args in batch:
            if (
                not isinstance(name, str)
                or name not in names
                or not isinstance(args, dict)
            ):
                raise Fault("bad_arguments")
            if name in seen or name != "discover" and name in self.results:
                raise Fault("duplicate")
            seen.add(name)
            if name == "discover":
                requested = args.get("names", sorted(set(self.pending) & catalog))
                if (
                    set(args) - {"names"}
                    or not isinstance(requested, list)
                    or not requested
                    or not all(isinstance(k, str) and k in catalog for k in requested)
                ):
                    raise Fault("bad_arguments")
            elif name in EXTRAS | {"confirm_gym"}:
                if not planned or not self.visits or set(args) - {"shop"}:
                    raise Fault("bad_arguments")
                shop = args.get("shop")
                if shop is None:
                    continue
                if (
                    type(shop) is not int
                    or shop not in [v.shop for v in self.visits]
                    or selected is not None
                    and selected != shop
                    or (
                        self.task == "plan"
                        or self.results.keys() & (EXTRAS | {"confirm_gym"})
                    )
                    and self.visits[0].shop != shop
                ):
                    raise Fault("bad_arguments")
                selected = shop
            elif name == "knowledge":
                query = args.get("query", "")
                if (
                    set(args) - {"query"}
                    or not isinstance(query, str)
                    or len(query) > 120
                ):
                    raise Fault("bad_arguments")
            elif args:
                raise Fault("bad_arguments")
        if selected is not None:
            self.visits.sort(key=lambda v: v.shop != selected)
            if self.task != "plan":
                self.days[0].ranked.sort(key=lambda p: p[0].id != selected)
                # Subsequent action schemas lock to the first published ID.
                # Republish the selected shop before requesting more evidence.
                self.results["候选"] = self.candidate_facts()

    def candidate_facts(self):
        # Include bounded attributes for a genuine preference trade-off, without
        # sending merchant copy or private wallet details to the action chooser.
        facts = []
        for i, v in enumerate(self.visits, 1):
            item = {"shop": v.shop, "cost": v.cost, "rank": i}
            if self.task != "plan":
                public = v.choices.public_summary()["ranked"]
                row = next(x for x in public if x["id"] == v.shop)
                item.update({k: val for k, val in row.items() if k != "id"})
            facts.append(item)
        return facts

    async def loop(self):
        limits = self.policy.limits
        allowed = set(CAPABILITIES) - {"discover"}
        if not self.read_passes:
            allowed.discard("my_passes")
        if not self.rag:
            allowed.discard("knowledge")
        if not self.days:
            allowed &= {"knowledge"}
        planned = False
        for _ in range(limits.rounds - self.trace["rounds"]):
            pending = [n for n in self.needs if n not in self.results]
            if not pending and self.days:
                if not planned:
                    self.emit(
                        "计算跨日余次与总费用"
                        if self.task == "plan"
                        else "筛选场地和可用票卡"
                    )
                    self.select()
                    planned = True
                    self.results["候选"] = self.candidate_facts()
                if self.visits:
                    required = (
                        sorted(self.days[0].required) if self.task != "plan" else []
                    )
                    pending = [
                        name
                        for name in [*required, "confirm_gym"]
                        if name not in self.results
                    ]
            if not pending:
                return self.finish()
            self.pending = pending
            batch, names, catalog = await self.policy.decide(
                allowed, pending, self.results, planned
            )
            if not batch or len(batch) + len(self.trace["calls"]) > limits.tools:
                raise Fault("limit")
            try:
                self.validate_batch(batch, names, catalog, planned)
            except Fault as error:
                self.policy.degrade(str(error))
                for n, _ in batch:
                    self.trace["calls"].append(
                        {
                            "name": n
                            if isinstance(n, str) and n in names
                            else "unknown",
                            "batch": self.trace["rounds"],
                            "ms": 0,
                            "status": str(error),
                        }
                    )
                continue
            try:
                await parallel(*(self.perform(n, a, catalog) for n, a in batch))
            except Fault as e:
                # Java.get owns retries, so a partial response, 408 or exhausted
                # per-tool deadline cannot accidentally be replayed by this loop.
                if str(e) != "conflict" or self.repaired:
                    raise
                self.repaired = True
                self.results = {
                    k: v for k, v in self.results.items() if k == "knowledge"
                }
                self.visits = []
                planned = False
                self.days = [
                    Choices(self.public, self.plan, self.now, self.turn, f.slot)
                    for f in self.days
                ]
                self.notice.append("复核时排期或权益发生变化，已重新计算。")
            if (not self.days or "confirm_gym" in self.results) and all(
                n in self.results for n in pending
            ):
                return self.finish()
        raise Fault("limit")

    def finish(self):
        m = self.turn.memory
        if self.task == "knowledge":
            self.follow = ["我在杭州，明天下午能去哪里练？", "怎么记录练习效果？"]
            if not self.citations:
                self.trace["status"] = "none"
            self.answer = answers.teaching(self)
            if self.citations:
                self.trace["evidence"].append(
                    f"可定位教材片段 {len(self.citations)} 条"
                )
        elif not self.visits:
            reasons = (
                "、".join(self.trace["excluded"]) or "当前日期、门店范围或票卡不适用"
            )
            if self.cheapest is not None:
                reasons = f"按当前余次和票价，至少还需 {self.cheapest} 元，超过总预算 {m.total} 元"
                self.follow = [
                    f"额外总预算改为{self.cheapest}元",
                    "取消预算限制，重新规划",
                ]
            else:
                self.follow = ["取消预算限制"]
                if m.pay != "off":
                    self.follow.append("取消用卡条件")
                if self.task != "plan":
                    self.follow.append("改到后天下午")
            m.previous = []
            if m.wall_type and "墙型不符" in self.trace["excluded"]:
                reasons += f"。无法同时确认{m.wall_type}墙区和其他硬条件"
            if m.pay == "required":
                reasons += (
                    f"。每次都需可用的{PAY_LABEL[m.kind]}，请核对适用馆、余次和有效期"
                )
            partial = self.trace.get("scope", {}).get("truncated", False)
            self.stop(
                "partial" if partial else "none",
                (
                    "已查范围内暂未找到方案，无法判断全城是否有解。"
                    if partial
                    else "没有满足全部条件的方案。"
                )
                + f"{reasons}。可调整预算、日期或设施，再查一次。",
            )
        elif self.task == "plan":
            self.answer = answers.schedule(self)
            self.follow = [
                "重新核对计划",
                "第二场改到晚上，其他不变"
                if len(self.visits) > 1
                else "第一场改到下午",
                "必须有停车场",
                "取消预算限制",
            ]
        else:
            self.answer = answers.explain_visit(self)
            m.previous = [c["id"] for c in self.candidates]
            m.selected = self.shop
            m.wall = self.days[0].pair(self.shop)[1].id
            self.follow = [
                "再查一次",
                "必须有停车场。",
                "看看岩友评价",
                "如果只去我现有次卡能用的馆呢？",
            ]

    def result(self):
        m = self.turn.memory
        try:
            Summary.model_validate(m.model_dump())
        except ValueError:
            m = self.prior.model_copy(deep=True, update={"revoked": m.revoked})
            self.plan = m.plan
            self.stop("clarify", "修改超出限制，请确认后重试，之前的条件已保留。")
        failed = self.trace["status"] in ("error", "timeout")
        if failed:
            m = self.recovery or self.prior.model_copy(deep=True)
            self.shop = self.schedule = self.draft = None
            self.candidates, self.citations, self.follow = [], [], []
            self.trace["evidence"] = []
        m.turns += 1
        m.opted_in = bool(not failed and self.turn.grant and not m.revoked)
        memory = m.model_dump(mode="json", exclude_defaults=True)
        conditions = self.plan.hints
        if self.task == "plan":
            conditions += [d.slot.label() for d in self.days]
            if m.total is not None:
                conditions.append(f"新增总预算 ≤ {m.total} 元")
        if self.task in ("search", "joint") and m.extra_limit is not None:
            conditions.append(f"本次新增费用 ≤ {m.extra_limit} 元")
        if m.pay != "off":
            conditions.append(
                ("优先使用" if m.pay == "prefer" else "必须使用") + PAY_LABEL[m.kind]
            )
        self.trace.update(
            task=self.task,
            summaryBytes=size(memory),
            httpCalls=self.java.requests,
            retries=self.java.retries,
            reads=self.java.reads,
            linkedReads=self.java.linked,
            callCount=len(self.trace["calls"]),
            ms=ms(self.start),
            constraints=dict(
                self.plan.model_dump(mode="json", exclude_defaults=True),
                windows=[d.slot.label() for d in self.days],
                payment=m.pay,
                kind=m.kind,
                extraLimit=m.extra_limit if self.task != "plan" else None,
                total=m.total,
            ),
        )
        if self.java.pass_instance:
            self.trace["passInstance"] = self.java.pass_instance
        if self.task in ("plan", "joint", "knowledge") and self.rag:
            self.trace["grounding"] = (
                "insufficient"
                if not self.citations
                else "partial"
                if self.trace.get("groundingDetail", {}).get("unresolved")
                else "supported"
            )
            if self.schedule and any(
                not s.get("supported", True) for s in self.schedule["sessions"]
            ):
                self.trace["grounding"] = (
                    "partial"
                    if any(s.get("supported") for s in self.schedule["sessions"])
                    else "insufficient"
                )
        if self.trace["mode"] == "offline":
            self.trace["decisionSource"] = "offline"
        elif self.trace.get("fallback"):
            self.trace["decisionSource"] = "fallback"
        else:
            self.trace["decisionSource"] = "model" if self.trace["model"] else "policy"
        if self.trace.get("fallback"):
            self.notice.append("模型未完成本轮决策，已切换到离线规则。")
        data = {
            "answer": "\n".join([self.answer, *self.notice]),
            "conditions": conditions,
            "mode": mode(),
            "shopId": self.shop,
            "candidates": self.candidates,
            "plan": self.schedule,
            "citations": self.citations,
            "access": {"allowed": m.opted_in, "revoked": m.revoked},
            "trace": self.trace,
            "followUps": self.follow,
            "suggestedProfile": self.draft,
        }
        result = {"type": "result", "data": data, "memory": memory}
        if failed and self.recovery:
            result["recovery"] = memory
        return result


async def execute(
    turn: Turn, client, emit=lambda _: None, *, context="selective", rag=True,
    budget=None, deadline_ms=None, server_now=None,
):
    received_ms = time_ns() // 1_000_000
    run = Copilot(turn, client, emit, context, rag)
    run.now = server_now
    maximum = 25 if mode() != "offline" else 14
    budget = maximum if budget is None else min(maximum, budget)
    if deadline_ms is not None:
        budget = min(budget, max(0, deadline_ms - received_ms) / 1000)
    run.trace["budgetMs"] = round(budget * 1000)
    run.java.deadline = run.start + budget
    try:
        if budget <= 0:
            raise TimeoutError
        await asyncio.wait_for(run.prepare(), timeout=max(0, run.java.deadline - monotonic()))
    except Clarify as issue:
        run.stop("clarify", str(issue))
    except (TimeoutError, httpx.TimeoutException):
        run.stop("timeout", "本轮查询超时，未完成最新核对，请稍后重查。")
    except Fault as error:
        if str(error) == "search_budget":
            run.trace["scope"]["truncated"] = True
            run.trace["failure"] = "search_budget"
            run.stop(
                "partial",
                "计算已达到本轮搜索上限，暂时无法判断是否存在可行方案。请减少可选日期或缩小范围后重试。",
            )
        else:
            run.trace["failure"] = str(error)
            run.stop(
                str(error) if str(error) in ("denied", "timeout") else "error",
                {
                    "conflict": "排期或权益持续变化，请稍后重查。",
                    "timeout": "本轮查询超时，未完成最新核对，请稍后重查。",
                    "denied": "请登录并重新授权本人票卡。",
                    "limit": "超过本轮查询预算，请缩小条件后重试。",
                    "mcp_unavailable": "公开查询服务未就绪，请检查本机 MCP 依赖后重试。",
                    "mcp_response": "公开查询返回异常，未能完成核对，请稍后重试。",
                }.get(str(error), "暂时无法取得完整业务依据，请稍后再试。"),
            )
    except (ValueError, OverflowError):
        run.stop("clarify", "请核对日期、时间和预算后再试。")
    except (httpx.HTTPError, TypeError, KeyError, IndexError, AttributeError):
        run.stop("error", "读取的证据不完整，请稍后再查。")
    if run.java.retried_slow_read:
        run.trace["retryReason"] = "public_timeout"
    if monotonic() >= run.java.deadline:
        run.stop("timeout", "本轮查询超时，未完成最新核对，请稍后重查。")
    return run.result()
