"""Secondary, descriptive breakdown of frozen actor scores. Does not change grades."""

import argparse
import json
from pathlib import Path

from .__main__ import audit, save
from .report import rate


def analyze(baseline, local):
    paired = [row for row in baseline if row["local"]]
    gained, lost, recovered, free = [], [], [], set()
    rows = []
    for before, actual in zip(paired, local, strict=True):
        case_id = actual["id"]
        if before["id"] != case_id:
            raise ValueError("unpaired conversations")
        old = all(not t["issues"] for t in before["turns"])
        new = all(not t["issues"] for t in actual["turns"])
        if new and not old:
            gained.append(case_id)
        if old and not new:
            lost.append(case_id)
        if new and any(t["result"]["trace"].get("fallback") for t in actual["turns"]):
            recovered.append(case_id)
        for i, turn in enumerate(actual["turns"], 1):
            stages = [
                stage
                for stage in turn["result"]["trace"].get("model", [])
                if "actionChoices" in stage and stage["mode"] == "local"
            ]
            requests = [req for req in turn["requests"] if req["phase"] == "choose"]
            if any(
                len(req["offered"]) != stage["actionChoices"]
                for stage, req in zip(stages, requests, strict=True)
            ):
                raise ValueError("wire offered actions differ from trace")
            for stage, req, grade in zip(stages, requests, turn["tools"]["choices"], strict=True):
                actions, shops = stage["actionChoices"], stage["candidateChoices"]
                if actions > 1:
                    free.add(case_id)
                rows.append(
                    {
                        "case": case_id,
                        "turn": i,
                        "actionChoices": actions,
                        "candidateChoices": shops,
                        "selected": req.get("tool"),
                        "shop": req.get("shop"),
                        "parameterOK": grade["parameters"],
                        "actionOK": grade["correct"],
                        "queryLength": req.get("queryLength"),
                        "status": req["status"],
                    }
                )
    multi = [r for r in rows if r["actionChoices"] > 1]
    single = [r for r in rows if r["actionChoices"] == 1]
    venue = [r for r in rows if r["candidateChoices"] > 1]
    return {
        "pairedCases": len(paired),
        "gained": gained,
        "lost": lost,
        "recovered": recovered,
        "selectedWhenSingle": rate(r["actionOK"] for r in single),
        "selectedWhenMultiple": rate(r["actionOK"] for r in multi),
        "parametersWhenMultiple": rate(r["parameterOK"] for r in multi),
        "multipleActionCases": len(free),
        "strictCompletionWithChoice": rate(
            all(t["tools"]["clean"] and not t["issues"] for t in r["turns"])
            for r in local
            if r["id"] in free
        ),
        "selectedDistinctCandidate": rate(
            r["shop"] is not None and r["parameterOK"] and r["actionOK"] for r in venue
        ),
        "nonemptyKnowledgeQuery": rate(
            bool(r["queryLength"]) for r in rows if r["selected"] == "knowledge"
        ),
        "steps": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="检查配对样本、受约束动作菜单和候选范围")
    root = Path("evidence/v21")
    parser.add_argument("offline", type=Path, nargs="?", default=root / "independent/regression")
    parser.add_argument("local", type=Path, nargs="?", default=root / "local/regression")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    results = analyze(audit(args.offline), audit(args.local))
    existing = args.local / "decisions.json"
    if existing.exists():
        expected = json.loads(existing.read_text(encoding="utf-8"))
        if expected != results:
            raise ValueError("决策归档与本次配对不符，请确认是否选用了同批次的离线组")
    if args.output:
        save(args.output, results)
    print(
        json.dumps({k: v for k, v in results.items() if k != "steps"}, ensure_ascii=False, indent=2)
    )
