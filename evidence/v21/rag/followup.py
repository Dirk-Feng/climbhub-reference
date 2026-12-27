"""After the first independent run: compare only three disclosed failures, QA layer only."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

from assistant.copilot import answers, state

from .study import HERE, read, save


def replay(out):
    os.environ["CLIMBHUB_RAG_METHOD"] = "lexical"
    rows = []
    for record in read(HERE.parent / "independent/first/raw.jsonl"):
        if record["id"] not in {"chalk", "joint-smear", "unknown-product"}:
            continue
        turn = record["turns"][0]
        text = turn["q"]
        run = SimpleNamespace(
            trace={},
            plan=SimpleNamespace(grade=None),
            turn=SimpleNamespace(message=text),
        )
        task = turn["result"]["trace"]["task"]
        run.citations = answers.retrieve(text, task, state.focus_terms(text), "", run)
        rows.append(
            {
                "id": record["id"],
                "question": text,
                "task": task,
                "previous": turn["result"]["answer"],
                "initial_issues": turn["issues"],
                "replay_teaching": answers.teaching(run),
                "citations": run.citations,
                "trace": run.trace,
            }
        )
    assert len(rows) == 3
    save(out / "disclosed.jsonl", rows)


if __name__ == "__main__":
    replay(Path(sys.argv[1]))
