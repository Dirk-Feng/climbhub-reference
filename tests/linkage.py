"""Run via ./demo linkage --yes only. Fixed clock, clean user2, real Java wallet."""
from contextlib import closing
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

from common import api, db, login
from copilot import client, ask

OUT = Path(os.environ["CH_ACCEPTANCE_DIR"]) / "linkage.json"
QUESTION = "我在杭州，抱石 V3，明天下午想练静态平衡，预算 100 元以内，最近换过线更好，只推荐一家。"
PLAN = "我在杭州，周三、周五晚上和周末下午练两到三次脚法，优先用我的次卡，总预算100元。"


def save(**change):
    data = json.loads(OUT.read_text()) if OUT.exists() else {}
    OUT.write_text(json.dumps(data | change, ensure_ascii=False, indent=2) + "\n")


def record(stage, result):
    trace = result["trace"]
    save(**{stage: dict(traceId=trace["id"], instance=trace["instance"], status=trace["status"],
                        reads=trace["reads"], calls=trace["calls"], shop=result["shopId"],
                        access=result["access"], plan=result["plan"], conditions=result["conditions"])})
    print(stage, trace["id"], trace["status"], result["answer"][:120], flush=True)
    return result


def outage():
    assert not api("/wallet", token=login("user2"))["cards"], "需要初始空票夹，未执行付款"
    user, desk = login("user1"), login("shop2")
    api("/chat", {"version": 2, "message": QUESTION}, user, 503)
    card = api("/pay", dict(requestId=uuid4().hex, revision=1, price=88, productId=1), user)["card"]
    body = dict(requestId=uuid4().hex, cardId=card["id"])
    visit = api("/merchant/2/verify", body, desk)["visit"]
    assert api("/merchant/2/verify/" + body["requestId"], token=desk)["visit"]["id"] == visit["id"]
    assert api("/wallet", token=user)["cards"][0]["remaining"] == 0
    save(outage=dict(chatStatus=503, order=card["orderId"], redeemed=visit["id"]))
    print("PASS Python stopped, Java checkout and cross-store receipt available")


def exercise():
    user, a, b = login("user2"), login("shop1"), login("shop2")

    def wallet():
        return api("/wallet", token=user)["cards"]

    def ledger(shop):
        raw = api(f"/merchant/{shop}/ledger", token=a if shop == 1 else b)
        return {k: raw[k] for k in ("sales","orderCount","visitCount","validCount","reversalCount")}

    assert not wallet(), "请使用空票夹的 user2 种子实例"
    before = [ledger(1),ledger(2)]
    with closing(client("user2",18744)) as other:
        facts = api("/public/shops?at=2026-06-11T15:00&until=2026-06-11T16:00&maxPrice=100&open=true")
        assert {r["id"] for r in facts} == {1,2}
        save(facts=facts)
        assert record("recommend",ask(other,QUESTION))["shopId"] == 1
        product = api("/public/products/2")
        req = dict(productId=2, price=product["price"], revision=product["revision"], requestId=uuid4().hex)
        card = api("/pay", req, user)["card"]
        assert card["shopIds"] == [1,2] and card["remaining"] == 5 and card == wallet()[0]
        lookup = other.get("orders/request/"+req["requestId"]).raise_for_status().json()
        assert lookup["card"] == card and lookup["order"]["status"] == "PAID"
        question = "我在杭州，明天下午想去抱石，只使用次数卡。"
        denied = record("unauthorized",ask(other,question))
        assert denied["trace"]["status"] == "denied" and not denied["access"]["allowed"]
        assert all(t["name"] != "my_passes" for t in denied["trace"]["calls"])
        first = record("authorized",ask(other,question,consent=True))
        assert first["shopId"] in (1,2) and first["candidates"][0]["remaining"] == 4
        for left in (4,3,2):
            receipt = api("/merchant/2/verify",dict(cardId=card["id"],requestId=uuid4().hex),b)
            assert wallet()[0]["remaining"] == left
        reduced = record("twoCredits",ask(other,PLAN,consent=True))
        rows = reduced["plan"]["sessions"]
        assert len(rows) == 3 and sorted(r["cost"] for r in rows) == [0,0,88]
        assert reduced["plan"]["total"] == 88 and all(r["citationId"] for r in rows)
        visit = receipt["visit"]["id"]
        feedback = dict(visitId=visit,discipline="BOULDER",level="V3",tags=["静态平衡"],text="江湾到店训练")
        review = api("/reviews",feedback,user)
        public = lambda: any(r["id"] == review["id"] for r in api("/shops/2/reviews")["reviews"])
        assert public()
        api("/merchant/2/reverse",dict(visitId=visit,reason="演示误核销"),b)
        assert not public() and wallet()[0]["remaining"] == 3
        api("/reviews",feedback,user,409)
        restored = record("restored",ask(other,"我的卡余次变了，请重新规划。",reduced,True))
        assert restored["plan"]["total"] == 0
        assert [s["remaining"] for s in restored["plan"]["sessions"]] == [2,1,0]
        revoked = record("revoked",ask(other,question,restored,False))
        assert revoked["access"]["revoked"] and not revoked["access"]["allowed"]
        stale = record("staleConsent",ask(other,question,revoked,True))
        for reply in (revoked,stale):
            assert not reply["access"]["allowed"] and not reply["plan"]
            assert all(t["name"]!="my_passes" for t in reply["trace"]["calls"])
        after = [ledger(1),ledger(2)]
        assert after[0]["sales"] - before[0]["sales"] == 368 and after[1]["sales"] == before[1]["sales"]
        assert after[1]["validCount"] - before[1]["validCount"] == 2
        assert after[1]["reversalCount"] - before[1]["reversalCount"] == 1
        order = int(card["orderId"])
        for _ in range(30):
            done = db(f"""SELECT COUNT(*) FROM sale_events e JOIN event_receipts r ON r.event_id=e.id
                JOIN orders o ON o.id=e.order_id JOIN members m ON m.id=o.member_id
                WHERE e.status='DONE' AND o.id={order} AND m.consumer_id=o.consumer_id""")
            if done == "2":
                break
            time.sleep(.5)
        assert done == "2" and db(f"SELECT COUNT(*) FROM notices WHERE order_id={order}") == "1"
        assert db("SELECT COUNT(*) FROM guide_grants") == "0"
        save(order=order, receipts=int(done), before=before, after=after, remaining=3,
             hiddenAfterReversal=True, grantsAfterTurn=0)
        print("PASS new purchase, scoped grant, redemption, review, reversal, replanning and delivery")


if __name__ == "__main__":
    if not __debug__ or sys.argv[1:] not in (["outage"],["exercise"]):
        sys.exit("使用 ./demo linkage --yes")
    (outage if sys.argv[1]=="outage" else exercise)()
