"""Recompute archived checks from original Markdown, without a DB, model or service."""

import csv
import json
import math
from collections import Counter
from pathlib import Path
from statistics import mean

from assistant.rag.index import DOCS, ROOT, passages

HERE = Path(__file__).parent
ORIGINAL = {r["id"]: r for path in DOCS.glob("*.md") for r in passages(path, "heading")}


def read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def table(path):
    with path.open(encoding="utf-8") as f:
        return {r["id"]: r for r in csv.DictReader(f, delimiter="\t")}


def value(path):
    return json.loads(path.read_text(encoding="utf-8"))


def correct(hits):
    return all(all(h[k] == v for k, v in ORIGINAL[h["id"]].items()) for h in hits)


def latency(rows, summary):
    samples = sorted(r["ms"] for r in rows)
    assert round(mean(samples), 3) == summary["mean_ms"]
    assert samples[math.ceil(0.95 * len(samples)) - 1] == summary["p95_ms"]


def qa():
    questions = {
        r["id"]: r["query"] for r in read(ROOT / "assistant/arena/rag/holdout.jsonl")
    }
    rules = table(HERE / "support.tsv")
    readings = table(HERE / "reading.tsv")
    before = read(HERE / "before/answers.jsonl")
    local = read(HERE / "local.jsonl")
    for r in local:
        parsed = json.loads(r["output"])
        if parsed["source"] == 0:
            assert r["decision"] == "abstain" and not r["hits"]
            continue
        h = r["hits"][0]
        assert h["id"] == r["candidates"][parsed["source"] - 1]
        q = parsed["quote"]
        verbatim = q.endswith("。") and q[:-1] in h["text"].strip("。").split("。")
        assert r["decision"] == ("quote" if verbatim else "fallback_text")
        assert r["answer"] == (q if verbatim else h["text"]) + " [1]"
    for folder in (HERE, HERE / "after"):
        adaptive = read(folder / "adaptive.jsonl")
        combined = before + local + adaptive
        for r in combined:
            assert questions[r["id"]] == r["query"] and correct(r["hits"])
        for r in adaptive:
            assert all(
                f"{h['section']} [{i}]\n{h['text']}" in r["answer"]
                for i, h in enumerate(r["hits"], 1)
            )
        for metric in value(folder / "reviewed.json"):
            method = metric["method"]
            sample = [r for r in combined if r["method"] == method]
            assert len(sample) == metric["n"] == len(questions)
            assert [r["id"] for r in sample] == list(questions)
            field = {"adaptive": "adaptive_first", "local": "local_text"}.get(
                method, "v2_first"
            )
            labels = [readings[r["id"]][field] for r in sample]
            if folder != HERE and method == "adaptive":
                for i, r in enumerate(sample):
                    if (
                        r["hits"][0]["section"] == "在墙上逐步加量"
                        and readings[r["id"]]["adaptive_first"] == "P"
                    ):
                        labels[i] = "D"
            assert [labels.count(k) for k in "DPI"] == [
                metric[k] for k in ("direct", "partial", "insufficient")
            ]
            latency(sample, metric)

    def classify(q, ids):
        title = ORIGINAL[ids[0]]["section"] if ids else None
        return next(
            (s for s in ("direct", "partial") if title in rules[q][s].split("|")),
            "insufficient",
        )

    scored = read(HERE / "assessment.jsonl")
    for r in before + local + read(HERE / "adaptive.jsonl"):
        hit = next(
            t for t in scored if t["id"] == r["id"] and t["method"] == r["method"]
        )
        assert hit["first"] == classify(r["id"], [h["id"] for h in r["hits"]])
    for metric in value(HERE / "summary.json"):
        part = [r for r in scored if r["method"] == metric["method"]]
        assert all(
            metric[k] == sum(t["first"] == k for t in part)
            for k in ("direct", "partial", "insufficient")
        )
        latency(part, metric)
    ablation = read(HERE / "after/ablation.jsonl")
    results = value(HERE / "after/ablation.json")
    for k in ("fixed", "reordered", "adaptive"):
        assert results[k + "_grade"] == Counter(
            classify(r["id"], r[k]) for r in ablation
        )
    assert results["same_first"] == sum(
        r["adaptive"][:1] == r["fixed"] for r in ablation
    )
    assert results["first_missing"] == sum(
        r["adaptive"][0] not in r["initial"] for r in ablation
    )
    assert results["more_evidence"] == sum(len(r["adaptive"]) > 1 for r in ablation)
    print(
        "Q&A",
        len(questions),
        "known questions, source texts, model quotes, four treatment summaries and ablation checked",
    )


def training():
    n = missing = 0
    for case in read(HERE / "training.jsonl"):
        assert not case["errors"] and correct(case["citations"])
        if case["expected"] is None:
            assert case["plan"] is None
            continue
        for item, target in zip(
            case["plan"]["sessions"], case["expected"], strict=True
        ):
            n += 1
            if target is None:
                assert (
                    item["citationId"] is None
                    and not item["supported"]
                    and "资料不足" in item["exercise"]
                )
                missing += 1
                continue
            doc, title, phrase = target
            hit = next(h for h in case["citations"] if h["id"] == item["citationId"])
            assert (
                item["supported"]
                and hit["doc_id"] == doc
                and hit["section"] == title == item["topic"]
            )
            assert item["exercise"] == hit["text"] and phrase in item["exercise"]
    print("Curriculum", n, "sessions,", missing, "deliberate evidence gaps")


def retest():
    for step in (1, 2):
        rows = read(HERE / f"legacy-{step}.jsonl")
        for r in rows:
            assert correct(r["citations"])
            assert r["overlap"] == any(
                h["doc_id"] in r["expected"] for h in r["citations"]
            )
        print(
            "Legacy topical overlap",
            step,
            sum(r["overlap"] for r in rows),
            "/",
            len(rows),
        )
    first = read(HERE / "after/adaptive.jsonl")
    final = read(HERE / "final/adaptive.jsonl")
    for old, new in zip(first, final, strict=True):
        assert old["id"] == new["id"] and old["query"] == new["query"]
        assert old["answer"] == new["answer"]
        assert correct(new["hits"])
    print("Final adaptive answers unchanged", len(final))
    drafts = read(HERE / "drafts.jsonl")
    plans = read(HERE / "training.jsonl")[1:6:2]
    for sample, case in zip(drafts, plans, strict=True):
        sources = [s["citationId"] for s in case["plan"]["sessions"]]
        assert sources == sample["source_ids"]
        prompt = sample["request"]["messages"][-1]["content"]
        assert all(ORIGINAL[i]["text"] in prompt for i in sources)
        assert sample["first_session"] == (json.loads(sample["output"])["source"] == 1)
    print(
        "Draft source and token accounting",
        len(drafts),
        sum(s["usage"]["total_tokens"] for s in drafts),
    )


def speed(folder):
    refs = {
        r["id"]: r["relevance"]
        for r in read(ROOT / "assistant/arena/rag/dev.jsonl")[::6]
    }
    summary = value(folder / "summary.json")
    rows = read(folder / "rank.jsonl")
    for r in rows:
        assert r["rr4"] == next(
            (1 / i for i, d in enumerate(r["docs"], 1) if refs[r["id"]].get(d) == 2), 0
        )
    anchors = read(folder / "anchors.jsonl")
    assert len({tuple(r["ids"]) for r in anchors}) == 1
    for method in ("legacy", "indexed", "joint_4", "joint_16", "hybrid"):
        part = [r for r in rows + anchors if r["method"] == method]
        assert len(part) == summary[method]["runs"]
        latency(part, summary[method])
        if method not in ("legacy", "indexed"):
            assert Counter(r["id"] for r in part) == {q: 3 for q in refs}
            assert round(mean(r["rr4"] for r in part), 4) == summary[method]["mrr4"]
    sizes = read(folder / "scale.jsonl")
    for n in (204, 2040, 20400, 102000):
        part = [r for r in sizes if r["rows"] == n]
        assert [p["rep"] for p in part] == list(range(7))
        assert all(
            r["matrix_bytes"] == n * 512 * 4 and r["top_cos"][0] > 0.999 for r in part
        )
        for key in ("read", "stack", "search"):
            latency([r[key] for r in part[1:]], summary[str(n)][key])
    print(
        folder.name,
        len(rows),
        "rankings,",
        len(anchors),
        "chapter bundles,",
        len(sizes),
        "scaling samples",
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions are required")
    qa()
    training()
    retest()
    for folder in (HERE / "timings", HERE / "serial"):
        speed(folder)
