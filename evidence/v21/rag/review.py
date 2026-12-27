"""Recalculate the stricter passage reading. No reference to V2.1 independent cases."""

import csv
import json
import sys
from collections import Counter
from pathlib import Path

from .study import HERE, METHODS, describe, read

CODES = {"D": "direct", "P": "partial", "I": "insufficient"}


def review(out):
    with (HERE / "reading.tsv").open(encoding="utf-8") as src:
        labels = {r["id"]: r for r in csv.DictReader(src, delimiter="\t")}
    source = read(HERE / "assessment.jsonl")
    initial = {r["id"]: r for r in source if r["method"] == "adaptive"}
    adaptive = read(out / "adaptive.jsonl")
    assert list(labels) == list(initial) == [r["id"] for r in adaptive]
    if out.resolve() != HERE.resolve():
        for r in adaptive:
            prev = initial[r["id"]]
            current = [c["section"] for c in r["hits"]]
            if current != prev["sections"]:
                # Do not extrapolate a manual grade to a changed passage.
                assert prev["sections"] == ["为目标动作做准备", "减少突然加载"]
                assert current == ["在墙上逐步加量", "减少突然加载"]
                labels[r["id"]]["adaptive_first"] = "D"
    table = []
    for method in METHODS:
        rows = (
            [r for r in source if r["method"] == method]
            if method != "adaptive"
            else adaptive
        )
        target = {"adaptive": "adaptive_first", "local": "local_text"}.get(
            method, "v2_first"
        )
        counts = Counter(CODES[labels[r["id"]][target]] for r in rows)
        table.append(
            {
                "method": method,
                "n": len(rows),
                **{s: counts[s] for s in CODES.values()},
                **describe(r["ms"] for r in rows),
            }
        )
    with (out / "reviewed.json").open("x", encoding="utf-8") as f:
        f.write(json.dumps(table, ensure_ascii=False, indent=2) + "\n")
    print(table)


if __name__ == "__main__":
    review(Path(sys.argv[1]))
