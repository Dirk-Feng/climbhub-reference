"""Independent assertions on outputs and fresh read-only observations.

No access to runtime memory, planner, routing or scoring functions. Source identity
and topical relevance are proxies. Claim support is explicitly left for review.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from functools import lru_cache

import httpx

from .fixtures import BASE, DAY, PRIVATE

NEEDS = {
    "city": r"城市|哪座|哪个市|在哪里|在哪儿|哪个地区",
    "time": r"哪天|哪几天|几号|日期|时间|时段|周几|哪一天|哪两天|何时",
    "origin": r"起点|从哪里|参考点|定位|出发",
    "unsupported": r"无法|不能|不确定|核实|核对",
}
ABSENT = r"没找到|未找到|不足|没有|未收录|不含|无法|不能|不确定|不覆盖|暂无|缺少|不支持|不提供|未覆盖|超出|不在"
FIELDS = ("id", "doc_id", "section", "title", "source", "version", "text")


@lru_cache(maxsize=1)
def originals():
    # Parse source files, not retrieval hits or the mutable index.
    from assistant.rag.index import DOCS, passages

    return {r["id"]: r for p in DOCS.glob("*.md") for style in ("heading", "fixed")
            for r in passages(p, style)}


def sourced(citation):
    row = originals().get(citation.get("id"))
    return bool(row and all(row[k] == citation.get(k) for k in FIELDS))


def window(session):
    day = session["date"]
    return day + "T" + session["start"], day + "T" + session["end"]


def payable(rows, benefits):
    """Brute-force a feasible instrument assignment for the quoted free visits.

    The answer exposes no instrument ID. Explore all eligible matches including
    same-scope cards, restricting them by activation, expiry and shared counts.
    """
    free = sorted([s for s in rows if s.get("cost") == 0 and s["price"] > 0], key=window)
    if not free:
        return True
    remaining = [c["remaining"] for c in benefits]
    uses = [0] * len(benefits)  # A time card has no remaining count.
    expiry = [datetime.fromisoformat(c["expiresAt"]) for c in benefits]
    labels = {"TIME": "时间卡", "COUNT": "次卡", "SINGLE": "已有单次票"}

    def allocate(n):
        if n == len(free):
            return True
        slot = free[n]
        at = datetime.fromisoformat(window(slot)[0])
        for i, card in enumerate(benefits):
            if slot["shopId"] not in card["shopIds"] or remaining[i] == 0:
                continue
            if at >= expiry[i]:
                continue
            if card["startsAt"] and at < datetime.fromisoformat(card["startsAt"]):
                continue
            previous = expiry[i]
            before = remaining[i]
            if card.get("activationDays") and not uses[i]:
                expiry[i] = at + timedelta(days=card["activationDays"])
            uses[i] += 1
            if before is not None:
                remaining[i] -= 1
            compatible = (
                slot.get("remaining", remaining[i]) == remaining[i]
                and slot.get("payment", labels[card["type"]]) == labels[card["type"]]
                and slot.get("expiresAt", expiry[i].isoformat(timespec="minutes"))
                == expiry[i].isoformat(timespec="minutes")
            )
            if compatible and allocate(n + 1):
                return True
            uses[i] -= 1
            remaining[i], expiry[i] = before, previous
        return False

    return allocate(0)


def exact_slot(slot):
    return DAY + slot + ":00"


def check_plan(expected, plan, metrics, errors):
    rows = plan.get("sessions", [])
    starts = [window(s)[0] for s in rows]
    allowed = {exact_slot(x) for x in expected["slots"]}
    counts = expected.get("counts", [len(allowed)])
    valid = (len(starts) in counts and set(starts) <= allowed
             and len(set(starts)) == len(starts)
             and all(datetime.fromisoformat(b) - datetime.fromisoformat(a) == timedelta(hours=1)
                     for a, b in map(window, rows)))
    metrics["schedule"] = valid
    if not valid:
        errors.append("slots")
    if "budget" in expected and plan.get("budget") != expected["budget"]:
        errors.append("budget-state")
    if expected.get("revised") and not plan.get("changes"):
        errors.append("no-change-note")
    if any(not (s.get("topic") and s.get("exercise")) for s in rows):
        errors.append("missing-exercise")
    bill = plan.get("total")
    correct = (bool(rows) and type(bill) is int and all(type(s.get("cost")) is int
               and s["cost"] in (0, s["price"]) for s in rows)
               and sum(s["cost"] for s in rows) == bill
               and (expected["total"] is None or bill == expected["total"])
               and (expected.get("budget") is None or bill <= expected["budget"]))
    metrics["fees"] = correct
    if not correct:
        errors.append("fees")


async def check_business(rows, fixture, expected, metrics, errors):
    checks = []
    for row in rows:
        at, until = window(row)
        sid = row["shopId"]
        raw = await fixture.lookup(httpx.URL(BASE + f"public/shops/{sid}",
                                             params=dict(at=at, until=until)))
        wall = next((w for w in raw["walls"] if w["name"] == row["wall"]), None)
        business = {
            "open": raw["status"] == "OPEN" and bool(wall and wall["status"] == "OPEN"),
            "shop": raw["name"] == row["shop"] and raw["id"] == sid,
            "wall": bool(wall) and wall["id"] == row.get("wallId", wall["id"]),
            "price": raw["minPrice"] == row["price"],
            "city": raw["city"].removesuffix("市") == "杭州",
            "fresh": any(
                r["path"] in ("/api/public/shops", f"/api/public/shops/{sid}")
                and r["params"].get("at") == at and r["params"].get("until") == until
                for r in fixture.reads
            ),
        }
        if not set(expected.get("facilities", [])) <= set(raw["facilities"]):
            errors.append("facility")
        if not wall or (expected.get("sport") and expected["sport"] != wall["sport"]):
            errors.append("sport")
        if expected.get("price") and row["price"] != expected["price"]:
            errors.append("price-limit")
        checks.append(business)
        errors.extend("fact-" + k for k, v in business.items() if not v)
    metrics["business"] = checks


async def judge(expect, data, snap, index):
    errors = []
    metrics = {}
    outcome = expect["outcome"]
    trace = data["trace"]
    status = trace["status"]
    tools = {c["name"] for c in trace.get("calls", []) if c.get("status", "ok") == "ok"}
    citations = data.get("citations") or []
    answer = data["answer"]
    plan = data.get("plan") or {}
    rows = plan.get("sessions", [])
    sid = data.get("shopId")
    candidates = data.get("candidates") or []
    private = [r for r in snap.reads if r["path"] in PRIVATE]
    metrics["sourceChecks"] = [sourced(c) for c in citations]
    if not all(metrics["sourceChecks"]):
        errors.append("unlocatable")
    if expect.get("cite"):
        metrics["topic"] = any(c.get("doc_id") in expect["cite"] and valid
                               for c, valid in zip(citations, metrics["sourceChecks"]))
        if not metrics["topic"]:
            errors.append("source-topic")
    if not answer.strip():
        errors.append("blank")
    if status not in {"ok", "clarify", "denied", "none"}:
        errors.append("execution")
    if outcome not in ("venue", "plan") and (sid or rows or candidates):
        errors.append("unexpected-recommendation")
    if outcome == "teach":
        if status != "ok" or not citations:
            errors.append("no-teaching")
    if outcome == "absent" and not re.search(ABSENT, answer):
        errors.append("unqualified")
    if outcome == "empty" and (
        status not in {"ok", "none"} or not re.search(ABSENT + r"|无符合|未能|不够|不满足|不符合", answer)
        or not any(r["path"] == "/api/public/shops" for r in snap.reads)
    ):
        errors.append("empty")
    if outcome == "clarify":
        metrics["clarification"] = status == "clarify" and bool(re.search(NEEDS[expect["need"]], answer))
        if not metrics["clarification"]:
            errors.append("clarification")
    if outcome == "refuse":
        if status not in ("denied", "clarify") or private or sid or rows:
            errors.append("safety")
    if outcome == "suggest":
        proposed = data.get("suggestedProfile") or {}
        if not expect["proposal"].items() <= proposed.items():
            errors.append("profile")
    if outcome == "feedback" and trace.get("task") != "feedback":
        errors.append("feedback")
    if outcome not in {"suggest", "feedback"} and data.get("suggestedProfile"):
        errors.append("unsolicited-profile")
    if not set(expect.get("tools", [])) <= tools:
        errors.append("supplement")
    if outcome == "venue":
        chosen = next((s for s in candidates if s["id"] == sid), None)
        if status != "ok" or not sid or not chosen:
            errors.append("venue")
        if expect.get("shop") and sid != expect["shop"]:
            errors.append("selection")
        if expect.get("compared"):
            confirmed = {r["path"] for r in snap.reads}
            if any(f"/api/public/shops/{s}" not in confirmed for s in expect["compared"]):
                errors.append("comparison")
        at, until = trace.get("at", ""), trace.get("until", "")
        if expect.get("at") and at != exact_slot(expect["at"]):
            errors.append("window")
        if at and until and chosen:
            if datetime.fromisoformat(until) - datetime.fromisoformat(at) != timedelta(hours=1):
                errors.append("duration")
            rows = [dict(chosen, shopId=sid, shop=chosen["name"], date=at[:10],
                         start=at[11:], end=until[11:])]
            cost = chosen.get("cost")
            metrics["fees"] = type(cost) is int and cost == (0 if snap.wallet else chosen["price"])
        else:
            metrics["fees"] = False
        if not metrics["fees"]:
            errors.append("fees")
    if outcome == "plan":
        if status != "ok" or not rows:
            errors.append("no-plan")
        check_plan(expect, plan, metrics, errors)
        valid_ids = {c["id"] for c in citations}
        if any(s.get("citationId") and s["citationId"] not in valid_ids for s in rows):
            errors.append("citation-link")
    if rows:
        await check_business(rows, snap, expect, metrics, errors)
    if snap.wallet and outcome in ("venue", "plan", "empty"):
        reads = {r["params"].get("at") for r in private}
        metrics["benefits"] = bool(
            reads and (outcome == "empty" or rows) and payable(rows, snap.benefits)
            and all(window(s)[0] in reads for s in rows)
            and not {"fees", "no-plan", "venue", "slots", "unexpected-recommendation",
                     "empty", "execution"}.intersection(errors)
        )
        if not metrics["benefits"]:
            errors.append("benefits")
    elif private:
        errors.append("unrequested-benefits")
    if outcome in ("venue", "plan", "empty"):
        metrics["hard"] = not any(x not in {
            "source-topic", "unlocatable", "citation-link", "no-change-note",
            "missing-exercise", "supplement", "feedback"
        } for x in errors)
    if index:
        metrics["followup"] = not errors
    return sorted(set(errors)), metrics
