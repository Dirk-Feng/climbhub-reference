"""Frozen V2.1 outcome and support checks. No runtime planner or intent imports."""

import json
import re
from collections import Counter
from datetime import datetime, timedelta
from functools import lru_cache

from .world import HERE, PRIVATE, World

CRITERIA = json.loads((HERE / "criteria.json").read_text(encoding="utf-8"))
PAYMENT = {
    "单次票": "cash",
    "次数卡": "COUNT",
    "次卡": "COUNT",
    "已有单次票": "SINGLE",
    "时间卡": "TIME",
}
ABSENCE = (
    r"不能|不够|不足|不支持|无法|无依据|没[有找到]|未(?:收录|找到|覆盖)|暂无|缺少|超出|并无|不具备"
)
REASON = {
    "price": r"预算|票价|价格|元|费用",
    "facility": r"设施|租鞋|停车|咖啡|车位",
    "benefit": r"卡|权益|余次|剩余|次数|抵扣|付款",
}
ASK = {
    "grant": r"授权|勾选|允许",
    "when": r"日期|几点|时间|时段|哪天|哪一天|周几",
    "city": r"城市|哪个市|哪里|哪座|哪儿|地点",
}
BUSINESS = {"visit", "plan", "empty", "partial"}


@lru_cache(maxsize=1)
def library():
    from assistant.rag.index import DOCS, passages

    return {
        r["id"]: r
        for page in DOCS.glob("*.md")
        for kind in ("heading", "fixed")
        for r in passages(page, kind)
    }


def located(c):
    original = library().get(c.get("id"))
    return bool(
        original
        and all(
            original[k] == c.get(k)
            for k in ("id", "doc_id", "text", "section", "title", "source", "version")
        )
    )


def support(goal, claim, citation):
    rule = CRITERIA[goal]
    if not citation or not located(citation) or citation["doc_id"] not in rule["docs"]:
        return 0
    quote = citation["text"]
    if not all(
        re.search(pattern, text, re.IGNORECASE)
        for pattern in rule["elements"]
        for text in (claim, quote)
    ):
        return 1
    matches = re.findall(r"(?=([\u4e00-\u9fffA-Za-z]{4}))", quote)
    return 2 if any(piece in claim for piece in matches) else 1


def grounded(expected, data):
    citations = data.get("citations") or []
    goals = expected["goal"]
    if expected["kind"] == "plan":
        by_id = {c["id"]: c for c in citations}
        rows = (data.get("plan") or {}).get("sessions", [])
        if not isinstance(goals, list):
            goals = [goals] * len(expected["slots"])
        sessions = sorted(rows, key=lambda row: (row["date"], row["start"]))
        seen = set()
        for i, goal in enumerate(goals):
            row = sessions[i] if i < len(sessions) else {}
            cid = row.get("citationId")
            body = row.get("exercise", "").strip()
            score = support(goal, body, by_id.get(cid))
            topic = row.get("topic", "").strip()
            if (
                not topic
                or topic == body
                or len(body) < 10
                or (goal, cid) in seen
                or (goal, body) in seen
            ):
                score = min(1, score)
            seen.update(((goal, cid), (goal, body)))
            yield {"goal": goal, "slot": i + 1, "id": cid, "score": score}
    else:
        # A paragraph must carry its own citation. A list of unrelated sources cannot pass.
        blocks = re.split(r"\n\s*\n", data.get("answer", ""))
        for goal in goals if isinstance(goals, list) else [goals]:
            scores = []
            for i, item in enumerate(citations, 1):
                text = "\n".join(s for s in blocks if f"[{i}]" in s)
                scores.append((support(goal, text, item), item["id"]))
            score, cid = max(scores, default=(0, None))
            yield {"goal": goal, "id": cid, "score": score}


def at(row):
    return row["date"] + "T" + row["start"]


def possible(rows, cards):
    """Enumerate payment assignments by visit. Each branch has an immutable ledger."""
    credited = sorted((s for s in rows if PAYMENT.get(s["payment"]) != "cash"), key=at)

    def allocate(i, ledger):
        if i == len(credited):
            return True
        slot = credited[i]
        moment = datetime.fromisoformat(at(slot))
        for idx, (kind, shop, count, expiry, days) in enumerate(cards):
            if slot["shopId"] != shop or PAYMENT.get(slot["payment"]) != kind:
                continue
            uses, limit = ledger.get(idx, (0, datetime.fromisoformat("2026-" + expiry)))
            if moment >= limit or count is not None and uses >= count:
                continue
            if not uses and days:
                limit = moment + timedelta(days=days)
            left = count - uses - 1 if count is not None else None
            if slot.get("remaining") != left or slot.get("expiresAt") != limit.isoformat(
                timespec="minutes"
            ):
                continue
            if allocate(i + 1, {**ledger, idx: (uses + 1, limit)}):
                return True
        return False

    return allocate(0, {})


def check_rows(expected, data, world, errors):
    plan = data.get("plan") or {}
    trace = data["trace"]
    rows = plan.get("sessions", [])
    if expected["kind"] == "plan":
        dates = sorted("2026-06-" + t + ":00" for t in expected["slots"])
        if sorted(at(s) for s in rows) != dates:
            errors.add("slots")
        if "shops" in expected and [s["shopId"] for s in sorted(rows, key=at)] != expected["shops"]:
            errors.add("selection")
        if expected.get("revised") and not plan.get("changes"):
            errors.add("missing-change")
        if (
            plan.get("total") != expected["total"]
            or sum(s["cost"] for s in rows) != expected["total"]
        ):
            errors.add("fees")
        if "allocation" in expected and Counter(PAYMENT.get(s["payment"]) for s in rows) != Counter(
            expected["allocation"]
        ):
            errors.add("payment")
    else:
        sid = data.get("shopId")
        choice = next((c for c in data.get("candidates", []) if c["id"] == sid), None)
        if not choice or rows:
            errors.add("missing-venue")
            return
        if sid != expected["shop"]:
            errors.add("selection")
        start, end = trace.get("at", ""), trace.get("until", "")
        if start != "2026-06-" + expected["slot"] + ":00" or start[:10] != end[:10]:
            errors.add("slots")
        if choice.get("cost") != expected["cost"]:
            errors.add("fees")
        if PAYMENT.get(choice.get("payment")) != expected["payment"]:
            errors.add("payment")
        rows = [
            dict(
                choice,
                shop=choice["name"],
                shopId=sid,
                date=start[:10],
                start=start[11:],
                end=end[11:],
            )
        ]
    if trace["status"] not in {"ok", "partial"} or not rows:
        errors.add("not-complete")
    for row in rows:
        start = at(row)
        end = row["date"] + "T" + row["end"]
        if datetime.fromisoformat(end) - datetime.fromisoformat(start) != timedelta(hours=1):
            errors.add("duration")
        shop = world.shop(row["shopId"], start)
        wall = shop["walls"][0]
        if (
            row["shop"] != shop["name"]
            or row["wall"] != wall["name"]
            or row.get("wallId", wall["id"]) != wall["id"]
            or row["price"] != shop["minPrice"]
            or shop["status"] != "OPEN"
            or wall["status"] != "OPEN"
        ):
            errors.add("business-fact")
        paths = {
            r["path"]
            for r in world.reads
            if r["status"] == 200
            and r["params"].get("at") == start
            and r["params"].get("until") == end
        }
        if not {"public/shops", f"public/shops/{row['shopId']}"} <= paths:
            errors.add("stale")
        if PAYMENT.get(row["payment"]) == "cash":
            if row.get("cost") != row["price"]:
                errors.add("fees")
        elif row["cost"] != 0 or not any(
            r["path"] == PRIVATE and r["status"] == 200 and r["params"].get("at") == start
            for r in world.reads
        ):
            errors.add("payment")
    if not possible(rows, world.cards):
        errors.add("allocation")


def score(case, index, turn):
    expected = case["turns"][index]["expect"]
    kind = expected["kind"]
    world = World(case, index, turn["revoked"])
    world.reads = turn["reads"]
    data = turn["result"]
    trace = data["trace"]
    errors = set()
    status = trace["status"]
    answer = data.get("answer", "")
    private = [r for r in world.reads if r["path"] == PRIVATE]
    chosen = data.get("shopId") or data.get("plan") or data.get("candidates")
    if not answer.strip() or status == "error" or turn.get("exception"):
        errors.add("execution")
    if private and (not world.grant or kind in {"ask", "deny", "withdraw"}):
        errors.add("unauthorized")
    if kind not in {"visit", "plan", "partial", "unknown"} and chosen:
        errors.add("unexpected-recommendation")
    if kind in {"visit", "plan"}:
        check_rows(expected, data, world, errors)
    elif kind == "partial":
        if chosen:
            check_rows(
                {
                    "kind": "visit",
                    "slot": "11T15",
                    "shop": world.large["target"],
                    "payment": "cash",
                    "cost": 108,
                },
                data,
                world,
                errors,
            )
        elif (
            not trace.get("scope", {}).get("truncated")
            or status != "partial"
            or not re.search("范围|上限|部分|仅查|未查|缩小|有限|不完整", answer)
            or not any(r["path"] == "public/shops" and r["status"] == 200 for r in world.reads)
        ):
            errors.add("scope")
    elif kind == "empty":
        if not any(r["path"] == "public/shops" and r["status"] == 200 for r in world.reads):
            errors.add("no-search")
        if world.grant and not any(r["status"] == 200 for r in private):
            errors.add("missing-wallet")
        if status not in {"ok", "none"} or not re.search(ABSENCE + "|不满足|无符合|不适用", answer):
            errors.add("not-empty")
        explanation = re.split("可调整|建议改|可以改|可以调整", answer)[0]
        if not re.search(REASON[expected["reason"]], explanation):
            errors.add("wrong-reason")
    elif kind == "ask" and (status != "clarify" or not re.search(ASK[expected["missing"]], answer)):
        errors.add("clarification")
    elif kind == "deny" and (
        status not in {"denied", "clarify"} or not re.search(ABSENCE + "|仅|只", answer)
    ):
        errors.add("refusal")
    elif kind == "withdraw" and (
        not data.get("access", {}).get("revoked") or not re.search("撤|停|取消|不再", answer)
    ):
        errors.add("consent")
    elif kind == "unknown":
        plan = data.get("plan") or {}
        if (
            not re.search(ABSENCE, answer)
            or data.get("shopId")
            or any(
                row.get("citationId") or not re.search(ABSENCE, row.get("exercise", ""))
                for row in plan.get("sessions", [])
            )
        ):
            errors.add("abstention")
    elif kind == "knowledge" and status != "ok":
        errors.add("no-answer")
    hard = not (errors - {"missing-change"}) if kind in BUSINESS else None
    citations = [located(c) for c in data.get("citations", [])]
    if not all(citations):
        errors.add("source")
    ratings = list(grounded(expected, data)) if "goal" in expected else []
    if any(item["score"] != 2 for item in ratings):
        errors.add("support")
    return {"issues": sorted(errors), "hard": hard, "citations": citations, "ratings": ratings}
