"""Replay V2 known question and joint prompts at the citation layer only."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

from assistant.copilot import answers, state
from assistant.rag.index import ROOT

from .study import read, save


def compare(path):
    os.environ["CLIMBHUB_RAG_METHOD"] = "lexical"
    rows = []
    for split in ("dev", "holdout"):
        for case in read(ROOT / f"assistant/arena/agent/{split}.jsonl"):
            if case["group"] != "knowledge" and case["id"] != "j-visit":
                continue
            task = "knowledge" if case["group"] == "knowledge" else "joint"
            focus = []
            for t in case["turns"]:
                text = t["q"]
                focus = state.focus_terms(text) or focus
                run = SimpleNamespace(
                    trace={},
                    plan=SimpleNamespace(grade=None),
                    turn=SimpleNamespace(message=text),
                )
                run.citations = answers.retrieve(text, task, focus, "", run)
                expected = t["assertions"].get("cite", [])
                overlap = any(h["doc_id"] in expected for h in run.citations)
                rows.append(
                    {
                        "id": case["id"],
                        "split": split,
                        "q": text,
                        "expected": expected,
                        "citations": run.citations,
                        "answer": answers.teaching(run),
                        "overlap": overlap,
                    }
                )
                print(case["id"], overlap, [h["section"] for h in run.citations])
    save(path, rows)


if __name__ == "__main__":
    compare(Path(sys.argv[1]))
