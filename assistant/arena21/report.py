"""Separate wire-level actor performance from framework-level outcomes."""

from collections import Counter
from math import ceil
from statistics import mean

from .grade import BUSINESS
from .world import WORLD, World


def rate(items):
    values = list(items)
    return [sum(values), len(values)]


def timing(values):
    samples = sorted(values)
    if not samples:
        return {"meanMs": None, "p50Ms": None, "p95Ms": None}
    return {
        "meanMs": round(mean(samples), 2),
        "p50Ms": samples[ceil(len(samples) * 0.5) - 1],
        "p95Ms": samples[ceil(len(samples) * 0.95) - 1],
    }


def tools(case, index, turn):
    expected = case["turns"][index]["expect"]
    kind = expected["kind"]
    trace = turn["result"]["trace"]
    calls = trace.get("calls", [])
    required = set()
    optional = set()
    if kind in BUSINESS:
        required.add("find_gyms")
        if kind in {"visit", "plan"} or kind == "partial" and turn["result"].get("shopId"):
            required.add("confirm_gym")
        if World(case, index, turn["revoked"]).grant and not any(
            k in turn["q"] for k in ("取消必须用卡", "不查票夹")
        ):
            required.add("my_passes")
    if kind in {"knowledge", "plan"} or "goal" in expected:
        required.add("knowledge")
    elif kind in {"empty", "unknown"}:
        optional.add("knowledge")
    acceptable = required | optional
    choices = []
    for req in turn["requests"]:
        if req["phase"] != "choose":
            continue
        name = req.get("tool")
        chosen = name in acceptable and name in req["offered"]
        if name == "confirm_gym" and not req.get("candidates"):
            chosen = False
        # Raw wire parameters, before the adapter discards irrelevant fields.
        shop = req.get("shop")
        param = bool(
            req.get("shapeOK")
            and (
                shop is None
                or (type(shop) is int and name == "confirm_gym" and shop in req["candidates"])
            )
        )
        choices.append({"correct": chosen, "parameters": param, "parsed": name is not None})
    done = {c["name"] for c in calls if c["status"] == "ok"}
    seen = set()
    duplicates = 0
    for call in calls:
        if call["name"] in seen or call["status"] == "duplicate":
            duplicates += 1
        if call["status"] == "ok":
            seen.add(call["name"])
    unnecessary = sum(c["name"] not in acceptable for c in calls)
    offline = any(stage.get("mode") == "offline" for stage in trace.get("model", []))
    clean = (
        not trace.get("fallback")
        and not offline
        and not turn.get("exception")
        and trace["status"] != "error"
        and not (required - done)
        and not unnecessary
        and not duplicates
        and all(c["status"] == "ok" for c in calls)
        and all(c["correct"] and c["parameters"] for c in choices)
        and all(req["status"] == 200 for req in turn["requests"])
        and (not required or bool(choices))
    )
    return {
        "required": sorted(required),
        "missing": sorted(required - done),
        "unnecessary": unnecessary,
        "duplicates": duplicates,
        "choices": choices,
        "clean": clean,
    }


def summarize(records, manifest, split):
    if split == "paired":
        records = [r for r in records if r["local"]]
    turns = [t for row in records for t in row["turns"]]
    requests = [q for t in turns for q in t["requests"]]
    called = [r for r in records if any(t["requests"] for t in r["turns"])]
    stages = [t["result"]["trace"] for t in turns]
    choices = [c for t in turns for c in t["tools"]["choices"]]
    fallbacks = Counter(s["fallback"] for s in stages if s.get("fallback"))
    fallback = [r for r in called if any(t["result"]["trace"].get("fallback") for t in r["turns"])]
    usage = Counter()
    for req in requests:
        if req["usage"]:
            usage.update(req["usage"])
    successful = lambda r: all(not t["issues"] for t in r["turns"])
    clean = lambda r: all(t["tools"]["clean"] for t in r["turns"])
    by_group = {
        group: rate(successful(r) for r in records if r["group"] == group)
        for group in sorted({r["group"] for r in records})
    }
    return dict(
        experiment="V21",
        model=manifest["model"],
        variant="dynamic",
        split=split,
        n=len(records),
        turns=len(turns),
        passed=sum(successful(row) for row in records),
        grouped=by_group,
        issues=dict(Counter(k for t in turns for k in t["issues"])),
        failed=[row["id"] for row in records if not successful(row)],
        calls=sum(len(s.get("calls", [])) for s in stages),
        rounds=sum(s.get("rounds", 0) for s in stages),
        schemaBytes=sum(s.get("schemaBytes", 0) for s in stages),
        contextBytes=sum(s.get("contextBytes", 0) for s in stages),
        knowledgeBytes=sum(s.get("knowledgeBytes", 0) for s in stages),
        messageBytes=sum(m.get("inputBytes", 0) for s in stages for m in s.get("model", [])),
        wireBytes=sum(req["inputBytes"] for req in requests),
        providerCalls=len(requests),
        providerTurns=sum(bool(t["requests"]) for t in turns),
        providerCases=len(called),
        ruleOnly=rate(successful(r) for r in records if r not in called),
        afterFallback=rate(successful(r) for r in fallback),
        fallbackTurns=sum(fallbacks.values()),
        fallbackCauses=dict(fallbacks),
        decisionOnly=rate(clean(r) for r in called),
        providerOnly=rate(clean(r) and successful(r) for r in called),
        noFallbackTask=rate(r not in fallback and successful(r) for r in called),
        toolAccuracy=rate(c["correct"] for c in choices),
        parameterAccuracy=rate(c["parameters"] for c in choices if c["parsed"]),
        parameterAll=rate(c["parameters"] for c in choices),
        toolCoverage=rate(not t["tools"]["missing"] for t in turns if t["tools"]["required"]),
        unnecessary=sum(t["tools"]["unnecessary"] for t in turns),
        duplicates=sum(t["tools"]["duplicates"] for t in turns),
        hard=rate(t["hard"] for t in turns if t["hard"] is not None),
        support=rate(m["score"] == 2 for t in turns for m in t["ratings"]),
        supportScores=dict(Counter(str(m["score"]) for t in turns for m in t["ratings"])),
        sourceChecks=rate(valid for t in turns for valid in t["citations"]),
        reportedUsageTurns=sum(any(req["usage"] for req in t["requests"]) for t in turns),
        reportedRequests=sum(bool(req["usage"]) for req in requests),
        usage=dict(usage) or None,
        firstResponse=timing(t["firstMs"] for t in turns if t["firstMs"] is not None),
        **timing(t["ms"] for t in turns),
    )


def summary(records, manifest):
    splits = ["independent", "paired"] if manifest["mode"] == "offline" else ["paired"]
    return {
        "model": manifest["mode"],
        "clock": WORLD["clock"],
        "runs": [summarize(records, manifest, split) for split in splits],
    }
