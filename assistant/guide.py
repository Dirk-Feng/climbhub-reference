"""One stateless turn. No cached gym facts, user profiles, or model-authored final copy."""
import json
from datetime import datetime
from time import monotonic

from .facts import Facts
from .intent import Clarify, parse
from .model import SYSTEM, configured
from .transport import Failure, Java, encode

MAX_ROUNDS = 6
MAX_CALLS = 6
MAX_RETURN = 3000
MESSAGES = {
    "denied": "需要先登录，并授权本次查询本人次卡。我不能查看其他人的权益。",
    "conflict": "排期或票价在查询中发生变化，暂不推荐。请重新查询。",
    "timeout": "查询超时，暂时无法核实最新情况，请稍后重试。",
    "configuration": "真实模型未配置完整，请检查服务配置或切换到离线测试模式。",
    "limit": "已达到查询上限，暂时没有完整证据，请重新提问。",
}


def _ms(start):
    return round((monotonic() - start) * 1000, 2)


def _size(value):
    return len(encode(value).encode())


def _check(deadline):
    if monotonic() >= deadline:
        raise Failure("timeout")


def _invoke(facts, trace, seen, function):
    started = monotonic()
    name = function["name"]
    if name not in {t["function"]["name"] for t in facts.tools}:
        name = "unknown"
    entry = {"name": name}
    trace["calls"].append(entry)
    try:
        if name == "unknown":
            raise Failure("denied")
        try:
            args = json.loads(function["arguments"])
        except (TypeError, ValueError):
            raise Failure("bad_arguments") from None
        signature = (name, json.dumps(args, sort_keys=True))
        if signature in seen:
            raise Failure("duplicate")
        seen.add(signature)
        result = facts.read(name, args)
        if _size(result) > MAX_RETURN:
            raise Failure("too_large")
        if name == "confirm_gym":
            entry["shopId"] = args["id"]
        elif name == "find_gyms":
            entry["publicCount"] = len(facts.shops)
        entry["status"] = "ok"
    except Failure as error:
        entry["status"] = str(error)
        if str(error) not in ("duplicate", "bad_arguments"):
            raise
        result = {"error": str(error)}
    finally:
        entry.setdefault("status", "bad_data")
        entry["ms"] = _ms(started)
    entry["bytes"] = _size(result)
    return encode(result)


def _loop(model, facts, trace):
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": encode(facts.plan.brief())}]
    trace.update(toolCount=len(facts.tools), schemaBytes=_size(facts.tools),
                 **facts.plan.window(), sport=facts.plan.sport)
    seen = set()
    for _ in range(MAX_ROUNDS):
        _check(facts.deadline)
        started = monotonic()
        trace["rounds"] += 1
        stage = {"inputBytes": _size(messages)}
        trace["model"].append(stage)
        try:
            calls, usage = model.choose(messages, facts.tools, facts.deadline)
        finally:
            stage["ms"] = _ms(started)
        if usage and model.mode == "live":
            stage["tokens"] = usage
        _check(facts.deadline)
        if not calls:
            return facts.render()
        if len(trace["calls"]) + len(calls) > MAX_CALLS or _size(calls) > 4096:
            raise Failure("limit")
        messages.append({"role": "assistant", "content": None, "tool_calls": calls})
        for call in calls:
            _check(facts.deadline)
            content = _invoke(facts, trace, seen, call["function"])
            messages.append({"role": "tool", "name": call["function"]["name"],
                             "tool_call_id": call["id"], "content": content})
        _check(facts.deadline)
        if facts.shops is not None and (not facts.plan.card or facts.passes is not None):
            if not facts.candidates or facts.candidates[0][0]["id"] in facts.confirmed:
                return facts.render()
    raise Failure("limit")


def chat(message, history=None, grant=None, *, model=None, java=None):
    model = model or configured()
    java = java or Java(grant)
    started = monotonic()
    deadline = started + (25 if model.mode == "live" else 9)
    trace = {"rounds": 0, "model": [], "calls": [], "status": "ok"}
    shop = None
    try:
        now = datetime.fromisoformat(java.get("public/clock", deadline=deadline)["now"])
        trace["clockMs"] = _ms(started)
        plan = parse(history or [], message, now)
        if plan.card and not grant:
            raise Failure("denied")
        answer, shop = _loop(model, Facts(java, plan, now, deadline), trace)
    except Clarify as error:
        trace["status"] = "clarify"
        answer = str(error)
    except (Failure, KeyError, TypeError, IndexError, ValueError, AttributeError, RecursionError, OverflowError) as error:
        code = str(error) if isinstance(error, Failure) else "bad_data"
        trace["status"] = code
        answer = MESSAGES.get(code, "没有取得完整可靠的数据，暂时无法推荐，请稍后重试。")
    trace.update(ms=_ms(started), callCount=len(trace["calls"]))
    return {"answer": answer, "shopId": shop, "mode": model.mode, "trace": trace}
