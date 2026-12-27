"""Experiment A. Report retrieval, not answer generation or clinical accuracy."""

import json
import platform
import resource
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from math import ceil, log2
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory
from time import perf_counter

from .index import CHUNKING, ROOT, build
from .neural import RANKER
from .retrieve import Retriever

LABELS = Path(__file__).parents[1] / "arena" / "rag"
MEASURES = ("recall5", "recall10", "mrr10", "ndcg10")
LEXICAL = ("bm25", "lexical")
METHODS = (*LEXICAL, "dense", "hybrid", "rerank", "rewrite")


def metrics(expected, docs):
    if len(set(docs)) != len(docs):
        raise ValueError("duplicate document")
    targets = {key for key, value in expected.items() if value == 2}
    if not targets or not set(expected.values()) <= {1, 2}:
        raise ValueError("need a directly relevant source and graded qrels")

    def dcg(grades):
        return sum((2**grade - 1) / log2(i + 2) for i, grade in enumerate(grades[:10]))

    ideal = dcg(sorted(expected.values(), reverse=True))
    return {
        "recall5": len(targets.intersection(docs[:5])) / len(targets),
        "recall10": len(targets.intersection(docs[:10])) / len(targets),
        "mrr10": next(
            (1 / i for i, key in enumerate(docs[:10], 1) if key in targets), 0
        ),
        "ndcg10": dcg([expected.get(key, 0) for key in docs]) / ideal,
    }


def aggregate(samples):
    times = sorted(row["ms"] for row in samples)
    values = {key: round(fmean(row[key] for row in samples), 6) for key in MEASURES}
    return dict(
        n=len(samples),
        **values,
        mean_ms=round(fmean(times), 3),
        p50_ms=times[ceil(0.5 * len(times)) - 1],
        p95_ms=times[ceil(0.95 * len(times)) - 1],
    )


def stamp():
    return datetime.now(UTC).isoformat(timespec="seconds")


def save(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def peak_mib():
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(usage / (1024**2 if platform.system() == "Darwin" else 1024), 2)


def run(*, split="dev", output=None, lexical=False):
    splits = ["dev", "holdout"] if split == "all" else [split]
    if any(s not in ("dev", "holdout") for s in splits):
        raise ValueError("Unknown split")
    out = output or ROOT / ".run" / "rag-eval" / stamp().replace(":", "")
    # Use one new directory per experiment. Never overwrite a first run.
    out.mkdir(parents=True, exist_ok=False)
    manifest = {
        "started_utc": stamp(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "packages": {}
        if lexical
        else {p: version(p) for p in ["numpy", "onnxruntime", "tokenizers"]},
        "qrels": {},
        "builds": [],
        "peak_rss_before_mib": peak_mib(),
        "code_sha256": {
            p.name: sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(__file__).parent.glob("*.py"))
        },
        "ranker": None if lexical else json.loads(RANKER.read_text(encoding="utf-8")),
    }
    all_cases = {}
    for name in splits:
        source = LABELS / f"{name}.jsonl"
        manifest["qrels"][name] = sha256(source.read_bytes()).hexdigest()
        all_cases[name] = [
            json.loads(line) for line in source.read_text(encoding="utf-8").splitlines()
        ]
    save(out / "run.json", manifest)
    summary = []
    with (
        TemporaryDirectory(dir=out) as idx,
        (out / "raw.jsonl").open("x", encoding="utf-8") as raw,
    ):
        for chunking in CHUNKING:
            for neural in [False] if lexical else [False, True]:
                info = build(
                    cache=Path(idx), chunking=chunking, neural=neural, rebuild=True
                )
                manifest["builds"].append(info)
            before = perf_counter()
            engine = Retriever(cache=Path(idx), chunking=chunking)
            info["load_ms"] = round((perf_counter() - before) * 1000, 2)
            ids = {row["doc_id"] for row in engine.rows}
            for name, cases in all_cases.items():
                for method in LEXICAL if lexical else METHODS:
                    result = {"split": name, "chunking": chunking, "method": method}
                    samples = []
                    for case in cases:
                        if not case["relevance"].keys() <= ids:
                            raise ValueError(f"Unknown qrel: {case['id']}")
                        begin = perf_counter()
                        hits = engine.search(case["query"], k=10, method=method)
                        elapsed = round((perf_counter() - begin) * 1000, 3)
                        values = metrics(case["relevance"], [h["doc_id"] for h in hits])
                        row = dict(
                            **result,
                            **case,
                            **values,
                            ms=elapsed,
                            hits=[
                                {k: h[k] for k in ["doc_id", "id", "ranks", "score"]}
                                for h in hits
                            ],
                        )
                        raw.write(
                            json.dumps(row, ensure_ascii=False, separators=(",", ":"))
                            + "\n"
                        )
                        samples.append(row)
                    raw.flush()
                    summary.append(dict(**result, **aggregate(samples)))
                    save(out / "summary.json", summary)
                    print(json.dumps(summary[-1]), flush=True)
            manifest["peak_rss_mib"] = peak_mib()
            save(out / "run.json", manifest)
    manifest["finished_utc"] = stamp()
    save(out / "run.json", manifest)
    print(f"Saved: {out}")
    return summary
