"""Separate the effect of the hand-authored taxonomy from the second lookup."""

import csv
import json
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter_ns
from types import SimpleNamespace

from assistant.copilot import answers, coaching
from assistant.rag.guided import library

from .study import HERE, describe, read, save


def compare(out):
    with (HERE / "support.tsv").open(encoding="utf-8") as src:
        labels = {r["id"]: r for r in csv.DictReader(src, delimiter="\t")}
    start = perf_counter_ns()
    lib = library()
    opening = round((perf_counter_ns() - start) / 1e6, 3)
    rows = []
    for case in read(out / "adaptive.jsonl"):
        q = case["query"]
        original = case["trace"]["groundingDetail"]["initial"]
        returned = [r["id"] for r in case["hits"]]
        times = []
        for _ in range(5):
            start = perf_counter_ns()
            target = coaching.anchors(q)
            first = lib.chapter(*target[0]) if target else None
            run = SimpleNamespace(
                trace={},
                plan=SimpleNamespace(grade=None),
                turn=SimpleNamespace(message=q),
                citations=[first] if first else [],
            )
            answer = answers.teaching(run)
            times.append(round((perf_counter_ns() - start) / 1e6, 5))
        # Select the first desired chapter *already in the retrieved pool*.
        # If absent, this deliberately keeps the first retrieval result.
        present = [i for i in returned if i in original]
        only = present[:1] or original[:1]

        def score(ids, rule=labels[case["id"]]):
            section = lib.by_id[ids[0]]["section"] if ids else None
            return next(
                (k for k in ("direct", "partial") if section in rule[k].split("|")),
                "insufficient",
            )

        fixed = [first["id"]] if first else []
        rows.append(
            {
                "id": case["id"],
                "fixed": fixed,
                "template": answer,
                "fixed_warm_ms": times,
                "initial": original,
                "reordered": only,
                "adaptive": returned,
                "first_missing": returned[0] not in original,
                "fixed_grade": score(fixed),
                "reordered_grade": score(only),
                "adaptive_grade": score(returned),
            }
        )
    save(out / "ablation.jsonl", rows)
    summary = {
        k: dict(Counter(r[k] for r in rows))
        for k in ("fixed_grade", "reordered_grade", "adaptive_grade")
    }
    summary.update(
        snapshot_ms=opening,
        template_warm=describe(v for r in rows for v in r["fixed_warm_ms"]),
        first_missing=sum(r["first_missing"] for r in rows),
        same_first=sum(r["fixed"] == r["adaptive"][:1] for r in rows),
        more_evidence=sum(len(r["adaptive"]) > 1 for r in rows),
    )
    with (out / "ablation.json").open("x", encoding="utf-8") as dst:
        dst.write(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    compare(Path(sys.argv[1]))
