"""Exercise consent independently of filters through both Java nodes. No login secrets in output."""

import json

import httpx

from evidence.agent import evaluate as e

PRIVATE = "杭州明天下午有哪些我的次卡能用的岩馆？"
REPEAT = "如果只考虑我现有次卡可以使用的馆呢？"


def exercise():
    assert e.client.get("http://127.0.0.1:18741/health").json()["mode"] == "offline"
    assert e.endpoint("public/clock")["now"].startswith("2026-06-10T10:00")
    token = e.login("user1")
    key = None
    observations = []
    try:
        # Simulate an old tab sending a stale true flag, then an explicit checkbox change.
        for index, (text, checked, renewed, state, shop, allowed) in enumerate([
            (PRIVATE, True, True, "ok", 2, True),
            ("不再查询我的次卡", True, False, "clarify", None, False),
            ("清空找馆条件", True, False, "clarify", None, False),
            ("杭州明天下午抱石预算100元", True, False, "ok", 1, False),
            (REPEAT, True, False, "denied", None, False),
            ("那改成后天下午呢？", False, False, "ok", 1, False),
            (REPEAT, False, False, "denied", None, False),
            ("重新授权", True, True, "ok", 2, True),
            ("改成明天下午", True, False, "ok", 2, True),
            ("杭州明天下午抱石", False, False, "ok", 1, False),
            ("清空条件", True, False, "clarify", None, False),
            (PRIVATE, True, False, "denied", None, False),
            (PRIVATE, True, True, "ok", 2, True),
        ]):
            result = e.endpoint("chat", dict(
                message=text, conversationId=key, consent=checked, renewConsent=renewed,
            ), token, e.B if index % 2 else e.A)
            key = result["conversationId"]
            trace = result["trace"]
            tools = [item["name"] for item in trace["calls"]]
            assert result["access"] == {"allowed": allowed, "revoked": not allowed}, index
            assert (trace["status"], result["shopId"]) == (state, shop), index
            assert ("my_passes" in tools) == bool(trace.get("passInstance")) == allowed, index
            if state == "denied":
                assert not tools and "授权" in result["answer"]
            observations.append(dict(
                question=text, checked=checked, renewed=renewed, access=result["access"],
                instance=trace["instance"], passInstance=trace.get("passInstance"),
                status=trace["status"], shop=result["shopId"], tools=tools,
            ))
    finally:
        if key:
            e.endpoint("chat/forget", {"conversationId": key}, token)
        e.endpoint("logout", {}, token)
    print(json.dumps(observations, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    with httpx.Client(timeout=30, trust_env=False) as e.client:
        exercise()
