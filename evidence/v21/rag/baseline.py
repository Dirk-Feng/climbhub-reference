"""Run with the original V2 package on PYTHONPATH, before any V2.1 edits."""

import json
import os
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter

from assistant.copilot import answers, state
from assistant.rag import search

ROOT = Path(answers.__file__).resolve().parents[2]
PROMPTS = [
    "本周安排两场训练，想练圆包握持。",
    "本周安排两场训练，想练换脚。",
    "本周安排两场训练，专门练捏点。",
]


def audit_plans(path):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    rows = [
        r
        for r in rows
        if r["strategy"] == "dynamic" and ["B", "dynamic"] in r["labels"]
    ]
    plans = [
        t["result"]["plan"] for r in rows for t in r["turns"] if t["result"].get("plan")
    ]
    groups = Counter(
        ",".join(sorted({(s["citationId"] or "").split("-")[0] for s in p["sessions"]}))
        for p in plans
    )
    return {
        "dynamic_scenarios": len(rows),
        "responses_with_plan": len(plans),
        "sessions": sum(len(p["sessions"]) for p in plans),
        "source_sets": groups,
    }


def main(out):
    out.mkdir(exist_ok=False, parents=True)
    os.environ["CLIMBHUB_RAG_METHOD"] = "rewrite"
    archive = ROOT / "evidence/v2/checks/final-arena/raw.jsonl"
    samples = [
        {
            "text": text,
            "topics": state.focus_terms(text),
            "sections": answers.retrieve(text, "plan", state.focus_terms(text), ""),
        }
        for text in PROMPTS
    ]
    (out / "training.json").write_text(
        json.dumps(
            {
                "revision": "9a762288fc25bbc08f66999845b7623688c3d4f1",
                "archive": str(archive.relative_to(ROOT)),
                "summary": audit_plans(archive),
                "prompts": samples,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    questions = ROOT / "assistant/arena/rag/holdout.jsonl"
    with (out / "answers.jsonl").open("x", encoding="utf-8") as f:
        for line in questions.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            for method in ("v2_course", "standard"):
                q = row["query"]
                start = perf_counter()
                hits = (
                    answers.retrieve(q, "knowledge", state.focus_terms(q), "")
                    if method == "v2_course"
                    else search(q, k=2, method="rewrite")
                )
                f.write(
                    json.dumps(
                        {
                            "id": row["id"],
                            "query": q,
                            "method": method,
                            "hits": hits,
                            "ms": round((perf_counter() - start) * 1000, 3),
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
