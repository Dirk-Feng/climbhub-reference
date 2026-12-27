"""Recompute the frozen Arena A report and verify every citation, without weights."""

import json
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from assistant.rag.evaluate import LABELS, METHODS, aggregate, metrics
from assistant.rag.index import CHUNKING, DOCS, passages
from assistant.rag.neural import RANKER


def verify():
    report = Path(__file__).with_name("frozen")
    meta = json.loads((report / "run.json").read_text(encoding="utf-8"))
    if not meta.get("finished_utc"):
        raise ValueError("missing end timestamp")
    for name, digest in meta["code_sha256"].items():
        if sha256((DOCS.parent / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"code changed: {name}; verify on the frozen revision")
    if meta["ranker"] != json.loads(RANKER.read_text(encoding="utf-8")):
        raise ValueError("re-ranking model changed")
    for split, digest in meta["qrels"].items():
        if sha256((LABELS / f"{split}.jsonl").read_bytes()).hexdigest() != digest:
            raise ValueError(f"{split} labels changed")
    labels = {
        split: {
            s["id"]: s
            for s in map(
                json.loads,
                (LABELS / f"{split}.jsonl").read_text(encoding="utf-8").splitlines(),
            )
        }
        for split in ("dev", "holdout")
    }
    documents = {
        strategy: {
            r["id"]: r["doc_id"]
            for file in DOCS.glob("*.md")
            for r in passages(file, strategy)
        }
        for strategy in CHUNKING
    }
    groups = defaultdict(list)
    count = 0
    for line in (report / "raw.jsonl").read_text(encoding="utf-8").splitlines():
        sample = json.loads(line)
        label = labels[sample["split"]][sample["id"]]
        if any(sample[k] != v for k, v in label.items()):
            raise ValueError(f"bad label for {sample['id']}")
        for hit in sample["hits"]:
            if documents[sample["chunking"]][hit["id"]] != hit["doc_id"]:
                raise ValueError(f"bad citation {hit['id']}")
            count += 1
        expected = metrics(sample["relevance"], [h["doc_id"] for h in sample["hits"]])
        if any(sample[k] != v for k, v in expected.items()):
            raise ValueError(f"invalid metrics for {sample['id']}")
        groups[sample["split"], sample["chunking"], sample["method"]].append(sample)
    summaries = json.loads((report / "summary.json").read_text(encoding="utf-8"))
    expected_groups = {(s, c, m) for s in labels for c in CHUNKING for m in METHODS}
    if len(summaries) != len(expected_groups) or groups.keys() != expected_groups:
        raise ValueError("experiment group missing")
    for summary in summaries:
        key = (summary["split"], summary["chunking"], summary["method"])
        expected_groups.remove(key)
        group = groups[key]
        if (
            len(group) != len(labels[key[0]])
            or {s["id"] for s in group} != labels[key[0]].keys()
        ):
            raise ValueError(f"wrong sample coverage {key}")
        if any(summary[k] != v for k, v in aggregate(group).items()):
            raise ValueError(f"wrong aggregate {key}")
    if (report.parent / "summary.json").read_bytes() != (
        report / "summary.json"
    ).read_bytes():
        raise ValueError("Web dashboard is out of date")
    print(
        f"Verified {sum(map(len, groups.values()))} queries, {count} citations and {len(summaries)} aggregates"
    )


if __name__ == "__main__":
    verify()
