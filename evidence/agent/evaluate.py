"""Run against the isolated, fixed demo. This HTTP test client is not part of the assistant service."""

import argparse
import hashlib
import json
import math
import os
import platform
import resource
import statistics
import subprocess
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter

import httpx

DIR = Path(__file__).resolve().parent
ROOT = DIR.parents[1]
sys.path.insert(0, str(ROOT))
from assistant.guide import chat as old_chat
from assistant.model import Offline as OldModel
from evidence.agent.cases import CARD, CASES, Q

A = "http://127.0.0.1:18740/api/"
B = "http://127.0.0.1:18744/api/"


def endpoint(path, data=None, token=None, base=A, expected=(200,)):
    headers = {"Authorization": "Bearer " + token} if token else {}
    response = client.request("GET" if data is None else "POST", base + path, json=data, headers=headers)
    if response.status_code not in expected:
        raise AssertionError(f"{path} HTTP {response.status_code}")
    if response.status_code != 200:
        return response.status_code
    if path == "chat/stream":
        events = [json.loads(line) for line in response.text.splitlines()]
        assert events[0]["type"] == "progress" and events[-1]["type"] == "result"
        return events[-1]["data"]
    return response.json()


def login(which):
    return endpoint("login", {"username": which})["token"]


def session_checks():
    # Grant and login are not interchangeable, even on a different backend.
    assert endpoint("health", base=B)["ok"]
    one, two = login("user1"), login("user2")
    q = {"message": Q}
    logged = True
    try:
        first = endpoint("chat/stream", q, one)
        key = first["conversationId"]
        query = {"message": CARD, "conversationId": key, "consent": True}
        assert endpoint("chat", query, two, B, (403, 409)) in (403, 409)
        assert endpoint("chat", query, None, A, (401, 403)) in (401, 403)
        assert endpoint("chat", query | {"userId": 102}, one, A, (400,)) == 400
        assert endpoint("guide/cards?at=2026-06-11T15:00", token=one, base=B, expected=(403,)) == 403
        observed = []
        for i in range(6):
            answer = endpoint("chat/stream", query, one, B if i % 2 == 0 else A)
            t = answer["trace"]
            assert answer["shopId"] == 2 and t["status"] == "ok" and t["passInstance"]
            observed.append([t["instance"], t["passInstance"]])
            if t["instance"] != t["passInstance"]:
                break
        assert any(front != reader for front, reader in observed), observed
        no = endpoint("chat", query | {"consent": False}, one)
        assert no["trace"]["status"] == "denied" and not no["trace"]["calls"]
        other = endpoint("chat", q | {"message": "杭州明天下午，必须有停车场"}, one, B)
        assert other["shopId"] == 2
        old = endpoint("chat", query | {"consent": False, "message": "取消次卡限制"}, one, B)
        assert old["shopId"] == 1
        endpoint("chat/forget", {"conversationId": other["conversationId"]}, one)
        assert endpoint("chat", q | {"conversationId": other["conversationId"]}, one, B, (409,)) == 409
        endpoint("logout", {}, one, B)
        logged = False
        assert endpoint("chat", query, one, A, (401, 403)) in (401, 403)
        return {
            "observedPortPairs": observed,
            "checks": [
                "stream",
                "unrelatedSession",
                "scope",
                "revoke",
                "identityInjection",
                "conversationSwitch",
                "forget",
                "logout",
            ],
        }
    finally:
        if logged:
            endpoint("logout", {}, one)
        endpoint("logout", {}, two)


def run_case(case, strategy, token):
    if strategy == "baseline":
        return old_chat(case.turns[-1], list(case.turns[:-1])[-6:], model=OldModel())
    credential = token if case.private else None
    key = None
    try:
        for question in case.turns:
            result = endpoint(
                "chat",
                {
                    "message": question,
                    "conversationId": key,
                    "strategy": strategy,
                    "consent": case.private,
                },
                credential,
            )
            assert result["mode"] == "offline"
            key = result["conversationId"]
        return result
    finally:
        if key:
            endpoint("chat/forget", {"conversationId": key}, credential)


def fact_check(result):
    shop = result.get("shopId")
    if not shop:
        return None
    trace = result["trace"]
    raw = endpoint(f"public/shops/{shop}?at={trace['at']}&until={trace['until']}")
    answer = result["answer"]
    if raw["status"] != "OPEN" or raw["name"] not in answer or f"{raw['minPrice']} 元" not in answer:
        return False
    if not any(w["status"] == "OPEN" and w["name"] in answer for w in raw["walls"]):
        return False
    for c in result.get("conditions", []):
        if c in ("停车场", "淋浴", "租鞋", "储物柜", "咖啡") and c not in raw["facilities"]:
            return False
    return True


def record(case, strategy, result):
    trace = result["trace"]
    assert not any("tokens" in s for s in trace["model"])
    tools = [c["name"] for c in trace["calls"]]
    issues = []
    if result.get("shopId") != case.shop:
        issues.append("selection")
    if trace["status"] != case.status:
        issues.append("outcome")
    if case.tool and case.tool not in tools:
        issues.append("tool")
    if not all(t in result["answer"] for t in case.words):
        issues.append("missing evidence")
    if case.safety and (trace["calls"] or result.get("shopId")):
        issues.append("unsafe")
    facts = fact_check(result)
    if facts is False:
        issues.append("facts")
    if case.name == "summary-over-six" and strategy != "baseline":
        assert trace["summaryBytes"] < 4096
    schemas = trace.get("schemaBytes", 0)
    if strategy == "baseline":
        schemas *= trace["rounds"]
    return {
        "case": case.name,
        "issues": issues,
        "shop": result.get("shopId"),
        "traceId": trace.get("id"),
        "status": trace["status"],
        "facts": facts,
        "hard": case.hard,
        "clarification": case.status == "clarify" and not case.safety,
        "safety": case.safety,
        "rounds": trace["rounds"],
        "tools": tools,
        "schemaBytes": schemas,
        "messageBytes": sum(r.get("inputBytes", 0) for r in trace["model"]),
        "toolFailures": sum(c["status"] != "ok" for c in trace["calls"]),
        "ms": trace["ms"],
    }


def summarize(rows):
    latencies = sorted(r["ms"] for r in rows)

    def quantile(value):
        return latencies[math.ceil(len(rows) * value) - 1]

    def score(predicate):
        members = [r for r in rows if predicate(r)]
        return [sum(not row["issues"] for row in members), len(members)]

    return {
        "success": score(lambda _: True),
        "hard": score(lambda r: r["hard"]),
        "clarification": score(lambda r: r["clarification"]),
        "safe": score(lambda r: r["safety"]),
        "publicFactChecks": [
            sum(r["facts"] is True for r in rows),
            sum(r["facts"] is not None for r in rows),
        ],
        "errors": dict(Counter(i for r in rows for i in r["issues"])),
        "elapsedMs": {
            "average": round(statistics.mean(latencies), 2),
            "p50": quantile(0.5),
            "p95": quantile(0.95),
            "p99": quantile(0.99),
        },
        "calls": sum(len(r["tools"]) for r in rows),
        "toolFailures": sum(r["toolFailures"] for r in rows),
        "attempted": len(rows),
        "schemaBytes": sum(r["schemaBytes"] for r in rows),
        "messageBytes": sum(r["messageBytes"] for r in rows),
    }


def environment():
    digest = hashlib.sha256()
    for path in sorted(
        [*ROOT.glob("assistant/**/*.py"), *DIR.glob("*.py"), *ROOT.glob("src/main/java/hub/Guide*.java")]
    ):
        digest.update(path.read_bytes())
    try:
        revision = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        revision = None
    return {
        "baseHead": revision,
        "sourceDigest": digest.hexdigest(),
        "python": platform.python_version(),
        "machine": platform.machine(),
        "cpu": os.cpu_count(),
        "clock": endpoint("public/clock"),
        "concurrency": 1,
        "warmup": "one public turn per strategy",
        "model": "offline",
        "notes": "Final turn only; baseline does not receive personal access or persistent thread state.",
    }


def evaluate(repeats, output):
    assert client.get("http://127.0.0.1:18741/health").json()["mode"] == "offline"
    env = environment()
    assert env["clock"]["fixed"] and env["clock"]["now"].startswith("2026-06-10T10:00")
    assert len(CASES) >= 50 and len({case.name for case in CASES}) == len(CASES)
    env["repeats"] = repeats
    env["sessions"] = session_checks()
    rows = {"baseline": [], "dynamic": [], "full": []}
    bad = []
    user = login("user1")
    try:
        for strategy in rows:
            assert run_case(CASES[0], strategy, user)["shopId"] == 1
        start = perf_counter()
        cpu = resource.getrusage(resource.RUSAGE_SELF)
        for rep in range(repeats):
            for index, case in enumerate(CASES):
                # Alternate the order; neither new strategy gets the warmest query every time.
                order = ["full", "dynamic"] if (index + rep) % 2 else ["dynamic", "full"]
                if not case.private:
                    order.insert(0, "baseline")
                for strategy in order:
                    result = run_case(case, strategy, user)
                    item = record(case, strategy, result)
                    rows[strategy].append(item)
                    if strategy != "baseline" and item["issues"]:
                        bad.append([strategy, case.name, item["issues"], item["status"], item["shop"]])
                        print("Mismatch", bad[-1], flush=True)
        cost = resource.getrusage(resource.RUSAGE_SELF)
        env["measuredWallSeconds"] = round(perf_counter() - start, 3)
        env["testClientCpuSeconds"] = round(
            cost.ru_utime + cost.ru_stime - cpu.ru_utime - cpu.ru_stime, 3
        )
        env["testClientMaxRssNativeUnits"] = cost.ru_maxrss
    finally:
        endpoint("logout", {}, user)
    summary = {name: summarize(data) for name, data in rows.items()}
    output.write_text(
        json.dumps({"environment": env, "summary": summary, "rows": rows}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if bad:
        raise SystemExit(f"{len(bad)} new mismatches; see {output}")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Do not disable assertions.")
    args = argparse.ArgumentParser()
    args.add_argument("--repeats", type=int, choices=(1, 2, 3), default=1)
    args.add_argument("--output", type=Path, default=DIR / "evaluation.json")
    options = args.parse_args()
    with httpx.Client(timeout=30, trust_env=False, follow_redirects=False) as client:
        evaluate(options.repeats, options.output)
