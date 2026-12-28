"""Paired warm timings plus one cold process. No network calls or index mutation."""

import importlib.metadata
import json
import os
import platform
import resource
import sqlite3
import sys
import tempfile
import unicodedata
from pathlib import Path
from statistics import mean
from time import perf_counter_ns, process_time_ns

import numpy as np

from assistant.rag.guided import library
from assistant.rag.index import ROOT
from assistant.rag.neural import MODEL, rerank, similarity
from assistant.rag.retrieve import distinct, fuse, ranks

from .study import describe, read, save

REPEATS = 3
SCALE_REPEATS = 6
DEV = ROOT / "assistant/arena/rag/dev.jsonl"
ANCHORS = [
    ("tiny", "看清受力边"),
    ("tiny", "不敢踩小脚点时渐进加载"),
    ("silent", "悬停再落脚"),
    ("slab", "小脚点与平面"),
]


def measure(function, *args):
    before = perf_counter_ns(), process_time_ns()
    value = function(*args)
    return value, {
        "ms": round((perf_counter_ns() - before[0]) / 1e6, 5),
        "cpu_ms": round((process_time_ns() - before[1]) / 1e6, 5),
    }


def rank(engine, query, limit):
    q = unicodedata.normalize("NFKC", query).lower().strip()[:500]
    sparse = engine.lexical.scores(q)
    dense = similarity(engine.vectors, q)
    score, positions = fuse(sparse, dense, range(len(engine.rows)))
    chosen = list(distinct(engine.rows, positions["hybrid"]))[: limit or 4]
    stage = perf_counter_ns()
    if limit:
        score = {i: rerank(q, engine.rows[i], sparse[i], dense[i]) for i in chosen}
    result = [engine.rows[i]["doc_id"] for i in ranks(score, chosen)][:4]
    return result, round((perf_counter_ns() - stage) / 1e6, 5)


def timed_cases(engine):
    questions = read(DEV)[::6]
    for repetition in range(1, REPEATS + 1):
        for index, case in enumerate(questions):
            order = [0, 4, 16]
            shift = (repetition + index) % 3
            for k in order[shift:] + order[:shift]:
                (docs, interaction), timing = measure(rank, engine, case["query"], k)
                correct = {d for d, value in case["relevance"].items() if value == 2}
                rr = next((1 / r for r, d in enumerate(docs, 1) if d in correct), 0.0)
                yield {
                    "method": f"joint_{k}" if k else "hybrid",
                    "id": case["id"],
                    "rep": repetition,
                    "docs": docs,
                    "rr4": rr,
                    "joint_ms": interaction,
                    **timing,
                }


def anchors(lib):
    def legacy():
        return [
            lib.engine.search(
                section, doc_ids=[doc], section=section, method="rewrite", k=1
            )[0]["id"]
            for doc, section in ANCHORS
        ]

    def indexed():
        return [lib.chapter(doc, section)["id"] for doc, section in ANCHORS]

    expected = indexed()
    for rep in range(10):
        for fn in (legacy, indexed) if rep % 2 else (indexed, legacy):
            got, timing = measure(fn)
            assert got == expected
            yield {"method": fn.__name__, "ids": got, "rep": rep + 1, **timing}


def stack(blobs):
    return np.stack([np.frombuffer(v, dtype="<f4", count=512) for v in blobs])


def scan(matrix, q):
    cos = np.einsum("ij,j->i", matrix, q)
    best = np.argpartition(cos, -5)[-5:]
    return sorted((float(cos[i]) for i in best), reverse=True)


def scale(vectors):
    """Use real normalized BGE vectors repeated to stress I/O, not retrieval quality."""
    for multiple in [1, 10, 100, 500]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.db"
            conn = sqlite3.connect(path)
            conn.execute(
                "CREATE TABLE chunks(id INTEGER PRIMARY KEY, embedding BLOB NOT NULL)"
            )
            conn.executemany(
                "INSERT INTO chunks(embedding) VALUES (?)",
                ((v,) for _ in range(multiple) for v in vectors),
            )
            conn.commit()
            conn.close()
            size = path.stat().st_size
            for rep in range(SCALE_REPEATS + 1):

                def load(path=path):
                    connection = sqlite3.connect(path)
                    try:
                        return [
                            row[0]
                            for row in connection.execute(
                                "SELECT embedding FROM chunks ORDER BY id"
                            )
                        ]
                    finally:
                        connection.close()

                blobs, reading = measure(load)
                matrix, packing = measure(stack, blobs)
                q = np.frombuffer(
                    vectors[(rep * 11) % len(vectors)], dtype="<f4", count=512
                )
                hits, searching = measure(scan, matrix, q)
                assert hits[0] > 0.999 and matrix.shape == (
                    multiple * len(vectors),
                    512,
                )
                maxrss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                if sys.platform == "darwin":
                    maxrss //= 1024
                yield {
                    "rows": len(blobs),
                    "rep": rep,
                    "db_bytes": size,
                    "matrix_bytes": matrix.nbytes,
                    "read": reading,
                    "stack": packing,
                    "search": searching,
                    "top_cos": hits,
                    "maxrss_kib": maxrss,
                }
                del blobs, matrix


def report(out):
    times = read(out / "rank.jsonl") + read(out / "anchors.jsonl")
    scales = read(out / "scale.jsonl")
    rows = {}
    for method in sorted({r["method"] for r in times}):
        part = [r for r in times if r["method"] == method]
        rows[method] = {
            "runs": len(part),
            "cpu_ms": round(mean(r["cpu_ms"] for r in part), 4),
            **describe(r["ms"] for r in part),
        }
        if "rr4" in part[0]:
            rows[method].update(
                mrr4=round(mean(r["rr4"] for r in part), 4),
                joint_ms=round(mean(r["joint_ms"] for r in part), 3),
            )
    for size in sorted({r["rows"] for r in scales}):
        part = [r for r in scales if r["rows"] == size and r["rep"] > 0]
        rows[str(size)] = {
            "runs": len(part),
            **{
                op: describe(r[op]["ms"] for r in part)
                for op in ("read", "stack", "search")
            },
        }
    return rows


def main(out):
    out.mkdir(parents=True, exist_ok=False)
    lib, opening = measure(library)
    assert lib.engine.ready
    first = read(DEV)[0]
    _, cold = measure(rank, lib.engine, first["query"], 0)
    quota = Path("/sys/fs/cgroup/cpu.max")
    env = {
        "python": platform.python_version(),
        "platform": platform.system() + " " + platform.machine(),
        "versions": {
            n: importlib.metadata.version(n)
            for n in ("numpy", "onnxruntime", "tokenizers")
        },
        "sqlite": sqlite3.sqlite_version,
        "model": MODEL,
        "quota": quota.read_text().strip() if quota.is_file() else None,
        "nice": os.nice(0),
        "cpu_count": os.cpu_count(),
        "rows": len(lib.engine.rows),
        "onnx_threads": 1,
        "query_set": "V2 dev[::6]",
        "repetitions": REPEATS,
        "scale_repeats": SCALE_REPEATS,
        "initial_snapshot": opening,
        "first_hybrid": cold,
        "cold_question": first["id"],
    }
    (out / "config.json").write_text(json.dumps(env, indent=2) + "\n")
    save(out / "rank.jsonl", timed_cases(lib.engine))
    save(out / "anchors.jsonl", anchors(lib))
    save(out / "scale.jsonl", scale(lib.engine.vectors))
    (out / "summary.json").write_text(json.dumps(report(out), indent=2) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
