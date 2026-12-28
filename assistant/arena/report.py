"""Pure aggregation over archived observations. Each denominator is explicit."""
from collections import Counter
from math import ceil
from statistics import mean


def rate(values):
    items = list(values)
    return [sum(items), len(items)]


def report(rows, split, experiment, variant):
    tasks = [r["turns"] for r in rows]
    turns = [t for task in tasks for t in task]
    stats = [t["metrics"] for t in turns]
    durations = sorted(t["elapsedMs"] for t in turns)
    facts = [c for s in stats for c in s.get("business", [])]
    errors = Counter(e for t in turns for e in t["issues"])
    totals = {k: sum(t.get(k, 0) for t in turns)
              for k in ("schemaBytes", "messageBytes", "knowledgeBytes", "calls", "rounds",
                        "duplicates", "providerCalls", "toolMs", "httpReads", "contextBytes")}
    totals["toolMs"] = round(totals["toolMs"], 2)
    providers = [t["usage"] for t in turns if t.get("usage")]
    metrics = {k: rate(s[k] for s in stats if k in s)
               for k in ("hard", "followup", "clarification", "schedule", "fees", "benefits", "topic")}
    metrics["sourceChecks"] = rate(c for s in stats for c in s.get("sourceChecks", []))
    metrics["publicChecks"] = rate(all(c.values()) for c in facts)
    metrics["factErrors"] = sum(not v for c in facts for k, v in c.items() if k != "fresh")
    metrics["businessOutcome"] = rate(
        not any(i not in ("source-topic", "unlocatable", "citation-link", "no-teaching") for i in t["issues"])
        for t in turns if t["expected"] in ("venue", "empty", "plan")
    )
    return dict(
        split=split, experiment=experiment, variant=variant, n=len(tasks), turns=len(turns),
        passed=sum(all(not t["issues"] for t in task) for task in tasks),
        finalOnly=sum(not task[-1]["issues"] for task in tasks),
        meanMs=round(mean(durations), 2), p50Ms=durations[ceil(len(turns) / 2) - 1],
        p95Ms=durations[ceil(len(turns) * 0.95) - 1], issues=dict(errors),
        reportedUsageTurns=len(providers),
        fallbackTurns=sum(bool(t.get("fallback")) for t in turns),
        providerOnly=rate(all(not t["issues"] for t in task)
                          for task in tasks if all(t.get("providerCalls") and not t.get("fallback") for t in task)),
        usage=dict(sum((Counter(p) for p in providers), Counter())) if providers else None,
        **totals, **metrics,
    )


def aggregate(records):
    groups = {}
    for row in records:
        for experiment, variant in row["labels"]:
            groups.setdefault((row["split"], experiment, variant), []).append(row)
    return [report(group, *key) for key, group in sorted(groups.items())]
