"""Only for ./demo v2-test or v2-check --yes, fresh seed. Mutations below are by test actors."""

import json
import os
import sys
from contextlib import closing
from pathlib import Path
from uuid import uuid4

import httpx

MAIN = "我目前稳定V3，最近冲V4，主要问题是脚法和静态平衡。我周三、周五晚上和周末下午有时间，帮我安排这周练两到三次，优先使用现有次卡，额外总预算不超过100元。"
PREF = "guide/preferences"
ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.getenv("CH_ACCEPTANCE_DIR", ROOT / ".run")) / "v2-integration.json"
profile = {
    "enabled": True,
    "grade": "V3",
    "sport": "抱石",
    "goal": "脚法",
    "wall": None,
    "avoidOverhang": True,
    "availability": "周末下午",
    "parking": True,
    "budget": 100,
}


def client(username, port=18749):
    conn = httpx.Client(
        base_url=f"http://127.0.0.1:{port}/api/", trust_env=False, timeout=30
    )
    token = (
        conn.post("login", json={"username": username, "password": "Climb123!"})
        .raise_for_status()
        .json()["token"]
    )
    conn.headers["Authorization"] = "Bearer " + token
    return conn


def ask(user, message, prev=None, consent=False):
    r = (
        user.post(
            "chat",
            json={
                "version": 2,
                "message": message,
                "consent": consent,
                "conversationId": prev["conversationId"] if prev else None,
                "strategy": "discover",
            },
        )
        .raise_for_status()
        .json()
    )
    assert r["mode"] == "offline"
    assert not any(
        k in json.dumps(r)
        for k in ['"grant":', '"key":', '"activatedAt":', '"memberId":', '"token":']
    )
    return r


def days(r):
    return [v["date"][-2:] for v in r["plan"]["sessions"]]


def start(user):
    with closing(client("user2")) as other, closing(client("shop2")) as shop:
        assert not user.get(PREF).raise_for_status().json()["enabled"]
        assert shop.get(PREF).status_code == 403
        assert user.get("guide/benefits?at=2026-06-12T10:00").status_code == 403
        draft = ask(user, "以后帮我记住，稳定V3，通常周末下午有空，最好停车。")
        assert (
            draft["suggestedProfile"]["parking"]
            and not user.get(PREF).json()["enabled"]
        )
        assert user.put(PREF, json={**profile, "budget": -1}).status_code == 400
        assert user.put(PREF, json=profile).raise_for_status().json() == profile
        assert not other.get(PREF).json()["enabled"]
        query = "杭州明天下午找一家抱石馆。"
        assert ask(user, query)["shopId"] == 2
        assert ask(user, "杭州今天下午专门练大仰角。")["shopId"] == 3
        user.put(PREF, json={**profile, "enabled": False}).raise_for_status()
        assert ask(user, query)["shopId"] == 1
        user.delete(PREF).raise_for_status()
        before = user.get("wallet").json()
        first = ask(user, MAIN, consent=True)
        assert first["trace"]["status"] == "clarify" and "城市" in first["answer"]
        r = ask(user, "我在杭州。", first, True)
        assert days(r) == ["10", "12", "13"]
        assert [v["remaining"] for v in r["plan"]["sessions"]] == [4, 3, 2]
        assert r["plan"]["total"] == 0
        assert (
            other.post(
                "chat",
                json={
                    "version": 2,
                    "message": "查一下",
                    "conversationId": r["conversationId"],
                },
            ).status_code
            == 409
        )
        assert (
            user.post(
                "chat",
                json={"message": "切换协议", "conversationId": r["conversationId"]},
            ).status_code
            == 409
        )
        moved = ask(user, "第三次改到周日下午，其他安排不要变。", r, True)
        assert days(moved) == ["10", "12", "14"] and moved["plan"]["changes"]
        assert moved["plan"]["sessions"][:2] == r["plan"]["sessions"][:2]
        assert user.get("wallet").json() == before
        # A merchant changes one wall. No previous plan is reused as live evidence.
        events = "manage/shops/2/events"
        def version():
            current = shop.get("manage/shops/2/schedule").raise_for_status().json()
            return {"expectedVersion": current["version"]}

        key = (
            shop.post(
                events, params=version(),
                json={
                    "wallId": 3,
                    "start": "2026-06-12T18:00",
                    "end": "2026-06-12T21:00",
                    "reason": "换线",
                },
            )
            .raise_for_status()
            .json()["id"]
        )
        try:
            updated = ask(user, "按最新状态重新规划。", moved, True)
            assert all(
                s["wallId"] != 3 or s["date"] != "2026-06-12"
                for s in updated["plan"]["sessions"]
            )
            assert updated["plan"]["changes"]
        finally:
            shop.post(f"{events}/{key}/remove", params=version(), json={}).raise_for_status()
        card = before["cards"][0]
        for _ in range(4):
            shop.post(
                "merchant/2/verify",
                json={"cardId": card["id"], "requestId": uuid4().hex},
            ).raise_for_status()
        one = user.get("wallet").json()
        assert one["cards"][0]["remaining"] == 1
        reduced = ask(user, "我的卡余次变了，请重新规划。", updated, True)
        assert reduced["plan"]["total"] == 88
        assert sorted(s["cost"] for s in reduced["plan"]["sessions"]) == [0, 88]
        rejected = ask(user, "额外总预算改为87元", reduced, True)
        assert rejected["trace"]["status"] == "none" and rejected["plan"] is None
        assert user.get("wallet").json() == one
        # A time card activates on the first simulated visit; entry exactly at expiry is excluded.
        other.post(
            "pay", json={"productId": 3, "price": 498, "revision": 1, "requestId": uuid4().hex}
        ).raise_for_status()
        timed = ask(
            other,
            "我在杭州，2026-06-10晚上、2026-07-10晚上安排两次抱石训练，优先用我的时间卡，新增总预算88元。",
            consent=True,
        )
        assert timed["plan"]["total"] == 88, timed["answer"]
        assert other.get("wallet").json()["cards"][0]["activatedAt"] is None
        user.put(PREF, json=profile).raise_for_status()
        OUT.write_text(
            json.dumps(
                {
                    "original": r["plan"],
                    "moved": moved["plan"],
                    "reset": updated["plan"],
                    "oneLeft": reduced["plan"],
                    "budgetRejected": rejected["answer"],
                    "timeBoundary": timed["plan"],
                    "profileIsolation": True,
                    "walletUnchanged": True,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
        print(
            "PASS V2 preferences, grant scope, wall reset, shared balance, total cap and time-card boundary"
        )


def after(user):
    assert user.get(PREF).raise_for_status().json() == profile
    assert user.get("wallet").json()["cards"][0]["remaining"] == 1
    user.delete(PREF).raise_for_status()
    assert user.get(PREF).json()["grade"] is None
    OUT.write_text(
        json.dumps(
            {**json.loads(OUT.read_text()), "restartAndDelete": True},
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    print("PASS V2 profile and balance survived restart, deletion verified")


if __name__ == "__main__":
    if (not __debug__ or sys.argv[1:] not in (["before"], ["after"])
            or os.getenv("CH_RUNTIME_ROOT") != str(ROOT)
            or not os.getenv("CH_RUN_ID")
            or OUT.parent.resolve() != ROOT / "acceptance" / os.environ["CH_RUN_ID"]):
        raise SystemExit("使用 ./demo v2-test --yes")
    assert (
        httpx.get("http://127.0.0.1:18741/health", trust_env=False).json()["mode"]
        == "offline"
    )
    with closing(
        client("user1", 18740 if sys.argv[1] == "before" else 18744)
    ) as account:
        (start if sys.argv[1] == "before" else after)(account)
