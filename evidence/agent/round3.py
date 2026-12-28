"""Run against the fixed, isolated offline stack. Reuses the frozen final-turn rubric unchanged."""
import argparse
import hashlib
import json
import math
import statistics
from pathlib import Path

import httpx

from evidence.agent import evaluate as e
from evidence.agent.challenge import EXTRA, check

SUITES = {"original": e.CASES, "challenge": EXTRA}
ALL = [*e.CASES, *EXTRA]
# Label explicit edits, corrections and cancellations (including preference changes).
EDITS = {
    "range-cancel", "parking-cancel", "budget-relax", "raise-budget", "correction",
    "different-city", "too-far", "card-change-day", "cancel-card", "card-cutoff",
    "card-no-common", "reset-clean", "summary-over-six", "r3-radius-grow", "r3-retain-cost",
    "r3-retain-range", "r3-remove-two", "r3-remove-site", "r3-soft-to-hard", "r3-rather",
    "r3-partial-cancel", "r3-reschedule", "r3-relocation", "r3-return", "r3-split",
    "r3-pass-calendar", "r3-pass-disabled", "r3-paired-tools",
}
CONTEXT = {c.name for c in ALL if len(c.turns) > 1 and not c.safety}
NO_MATCH = {c.name for c in ALL if c.status == "ok" and c.shop is None}


def counters(trace):
    return {
        "calls": len(trace["calls"]),
        "batches": len({call["batch"] for call in trace["calls"]}),
        "decisions": trace["rounds"],
        "httpCalls": trace["httpCalls"],
        "schemaBytes": trace["schemaBytes"],
        "messageBytes": sum(m["inputBytes"] for m in trace["model"]),
        "toolBytes": sum(call.get("bytes", 0) for call in trace["calls"]),
        "ms": trace["ms"],
    }


def run(case, strategy, token):
    credential = token if case.private else None
    key = None
    turns, trace_ids = [], []
    try:
        for question in case.turns:
            result = e.endpoint("chat", dict(
                message=question, conversationId=key, strategy=strategy, consent=case.private,
            ), credential)
            assert result["mode"] == "offline"
            key = result["conversationId"]
            turns.append(counters(result["trace"]))
            trace_ids.append(result["trace"].get("id"))
        row = e.record(case, strategy, result)
        row["issues"] += check(case, result)
        row["conditions"] = result.get("conditions")
        row["turnCounters"] = turns
        row["traceIds"] = trace_ids
        return row
    finally:
        if key:
            e.endpoint("chat/forget", {"conversationId": key}, credential)


def totals(turns):
    latency = sorted(t["ms"] for t in turns)
    return {
        **{k: sum(t[k] for t in turns) for k in turns[0] if k != "ms"},
        "turns": len(turns), "averageMs": round(statistics.mean(latency), 2),
        "p95Ms": latency[math.ceil(len(latency) * 0.95) - 1],
    }


def summarize(rows):
    def score(names):
        subset = [row for row in rows if row["case"] in names]
        return [sum(not r["issues"] for r in subset), len(subset)]

    return {
        **e.summarize(rows),
        "edits": score(EDITS), "noMatch": score(NO_MATCH), "multiTurn": score(CONTEXT),
        "last": totals([r["turnCounters"][-1] for r in rows]),
        "all": totals([t for r in rows for t in r["turnCounters"]]),
    }


def main(output, measure):
    assert len(e.CASES) == 63 and len(EXTRA) == 53
    assert len({c.name for c in ALL}) == len({(c.turns, c.private) for c in ALL}) == 116
    assert EDITS <= CONTEXT
    assert e.client.get("http://127.0.0.1:18741/health").json()["mode"] == "offline"
    env = e.environment()
    assert env["clock"]["fixed"] and env["clock"]["now"].startswith("2026-06-10T10:00")
    env["notes"] = "Final turn rubric, both final-turn and all-turn counters. Serial, alternating order."
    env["sourceSHA256"] = {
        name: hashlib.sha256((e.DIR / name).read_bytes()).hexdigest()
        for name in ("cases.py", "challenge.py", "evaluate.py", "round3.py")
    }
    rows = {"dynamic": [], "full": []}
    token = e.login("user1")
    try:
        for strategy in rows:
            assert run(ALL[0], strategy, token)["shop"] == 1
        for i, case in enumerate(ALL):
            for strategy in list(rows)[:: -1 if i % 2 else 1]:
                row = run(case, strategy, token)
                if row["issues"]:
                    print(strategy, case.name, row["issues"], row["conditions"], flush=True)
                rows[strategy].append(row)
    finally:
        e.endpoint("logout", {}, token)
    summary = {
        label: {
            strategy: summarize([r for r in results if r["case"] in {c.name for c in cases}])
            for strategy, results in rows.items()
        } for label, cases in {**SUITES, "combined": ALL}.items()
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(dict(environment=env, summary=summary, rows=rows),
                                ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for label, results in summary.items():
        for strategy, metrics in results.items():
            print(label, strategy, metrics["success"], metrics["last"])
    if not measure and any(m["success"] != [116, 116] for m in summary["combined"].values()):
        raise SystemExit(f"Offline regression failed. Inspect {output}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=e.ROOT / ".run/round3.json")
    parser.add_argument("--measure", action="store_true", help="Keep negative results in a baseline run")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Assertions required.")
    with httpx.Client(timeout=30, trust_env=False, follow_redirects=False) as e.client:
        main(args.output, args.measure)
