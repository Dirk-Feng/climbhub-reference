"""Reproduce two round-two defects through the reference Java API. Run at 6df6831 only."""

import json
import subprocess
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:18740/api/"
PEER = "http://127.0.0.1:18744/api/"
QUERY = "杭州明天下午有哪些我的次卡能用的岩馆？"
OUT = Path(__file__).resolve().parents[1] / "round3" / "agent" / "before.json"


def post(api, body, base=BASE):
    response = client.post(base + api, json=body)
    assert response.status_code == 200, response.status_code
    return response.json()


def capture(message, body, port):
    data = post("chat", dict(message=message, **body), port)
    trace = data["trace"]
    assert data["mode"] == "offline"
    return {
        "message": message,
        "consent": bool(body.get("consent")),
        "conditions": data["conditions"],
        "shop": data["shopId"],
        "trace": trace["id"],
        "status": trace["status"],
        "instance": trace["instance"],
        "passInstance": trace.get("passInstance"),
        "tools": [(call["name"], call["status"]) for call in trace["calls"]],
    }, data["conversationId"]


def reproduce():
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    assert revision.startswith("6df6831")
    assert client.get("http://127.0.0.1:18741/health").json()["mode"] == "offline"
    evidence = {
        "revision": revision,
        "clock": client.get(BASE + "public/clock").json(),
        "authorization": [],
        "budget": [],
    }
    client.headers["Authorization"]="Bearer " + post("login", {"username": "user1"})["token"]
    try:
        payload = {"consent": True}
        for i, message in enumerate([QUERY, "撤回授权", "清空条件", QUERY]):
            row, key = capture(message, payload, PEER if i % 2 else BASE)
            payload["conversationId"] = key
            evidence["authorization"].append(row)
        for message in ("杭州，明天下午抱石两小时，预算50元", "杭州，明天下午抱石两小时预算50元"):
            row, _ = capture(message, {}, BASE)
            evidence["budget"].append(row)
    finally:
        post("logout", {})
    assert evidence["authorization"][-1]["passInstance"]
    assert [r["shop"] for r in evidence["budget"]] == [None, 1]
    OUT.parent.mkdir(exist_ok=True, parents=True)
    OUT.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
    print(OUT.read_text())


if __name__ == "__main__":
    with httpx.Client(timeout=20, trust_env=False) as client:
        reproduce()
