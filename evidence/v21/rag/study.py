"""Paired evidence audit. This uses ONLY the already-known V2 holdout."""

import csv
import json
import os
import sys
from collections import Counter
from math import ceil
from pathlib import Path
from statistics import mean
from time import perf_counter
from types import SimpleNamespace

from assistant.copilot import answers, state
from assistant.rag.guided import FIELDS, library
from assistant.rag.index import ROOT

HERE = Path(__file__).parent
METHODS = ("v2_course", "standard", "local", "adaptive")
QUESTIONS = ROOT / "assistant/arena/rag/holdout.jsonl"


def read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def save(path, rows):
    with path.open("x", encoding="utf-8") as dest:
        for row in rows:
            dest.write(json.dumps(row, ensure_ascii=False) + "\n")


def describe(samples):
    values = sorted(samples)
    return {
        "mean_ms": round(mean(values), 3),
        "p95_ms": values[ceil(len(values) * 0.95) - 1],
    }


def adaptive(case):
    q = case["query"]
    run = SimpleNamespace(
        trace={}, plan=SimpleNamespace(grade=None), turn=SimpleNamespace(message=q)
    )
    start = perf_counter()
    run.citations = answers.retrieve(q, "knowledge", state.focus_terms(q), "", run)
    answer = answers.teaching(run)
    return {
        "id": case["id"],
        "query": q,
        "method": "adaptive",
        "hits": run.citations,
        "answer": answer,
        "trace": run.trace,
        "ms": round((perf_counter() - start) * 1000, 3),
    }


def collect(out):
    os.environ["CLIMBHUB_RAG_METHOD"] = "rewrite"
    save(out / "adaptive.jsonl", (adaptive(c) for c in read(QUESTIONS)))


def audit(out):
    records = (
        read(HERE / "before/answers.jsonl")
        + read(out / "local.jsonl")
        + read(out / "adaptive.jsonl")
    )
    with (HERE / "support.tsv").open(encoding="utf-8") as src:
        rules = {r["id"]: r for r in csv.DictReader(src, delimiter="\t")}
    lib = library()
    sections = Counter(r["section"] for r in lib.by_id.values())
    questions = {r["id"]: r["query"] for r in read(QUESTIONS)}
    assert rules.keys() == questions.keys()
    scored = []
    for r in records:
        key = r["id"]
        assert questions[key] == r["query"]
        rule = rules[key]
        for category in ("direct", "partial"):
            assert all(s == "-" or sections[s] == 1 for s in rule[category].split("|"))
        hits = r["hits"]
        assert all(all(lib.by_id[h["id"]][k] == h[k] for k in FIELDS) for h in hits)
        labels = []
        for h in hits:
            labels.append(
                next(
                    (
                        name
                        for name in ("direct", "partial")
                        if h["section"] in rule[name].split("|")
                    ),
                    "insufficient",
                )
            )
        if r.get("decision") in ("quote", "fallback_text"):
            assert r["answer"].removesuffix(" [1]") in hits[0]["text"]
        if r["method"] == "adaptive":
            assert all(
                f"{h['section']} [{i}]\n{h['text']}" in r["answer"]
                for i, h in enumerate(hits, 1)
            )
        scored.append(
            {
                "id": key,
                "method": r["method"],
                "focus": rule["question_focus"],
                "sections": [h["section"] for h in hits],
                "labels": labels,
                "first": labels[0] if labels else "insufficient",
                "ms": r["ms"],
            }
        )
    summaries = []
    assert len(scored) == len(questions) * len(METHODS)
    for method in METHODS:
        rows = [r for r in scored if r["method"] == method]
        assert [r["id"] for r in rows] == list(questions)
        counts = Counter(r["first"] for r in rows)
        summaries.append(
            dict(
                method=method,
                n=len(rows),
                **{s: counts[s] for s in ("direct", "partial", "insufficient")},
                **describe(r["ms"] for r in rows),
            )
        )
    save(out / "assessment.jsonl", scored)
    with (out / "summary.json").open("x", encoding="utf-8") as f:
        f.write(json.dumps(summaries, ensure_ascii=False, indent=2) + "\n")
    print(summaries)


if __name__ == "__main__":
    {"collect": collect, "audit": audit}[sys.argv[1]](Path(sys.argv[2]))
