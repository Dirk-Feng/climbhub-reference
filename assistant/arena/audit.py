"""Verify an archived Arena run offline and inspect individual predictions."""

import argparse
import json
from pathlib import Path

from .fixtures import DATA, read_cases, wallet
from .judge import payable, sourced
from .report import aggregate, report
from .runner import STRATEGIES, sha, trials


def check_allocation(turn):
    """Recheck a positive benefit judgement from the quoted sessions."""
    result = turn["result"]
    rows = (result.get("plan") or {}).get("sessions", [])
    if sid := result.get("shopId"):
        venue = next(c for c in result["candidates"] if c["id"] == sid)
        at = turn["trace"]["at"]
        until = turn["trace"]["until"]
        rows = [dict(venue, shopId=sid, date=at[:10], start=at[11:], end=until[11:])]
    if (not rows and turn["expected"] != "empty") or not payable(rows, wallet(turn["wallet"])):
        raise ValueError("无法从记录的权益快照复现模拟抵扣")


def check(directory):
    def load(name):
        return json.loads((directory / name).read_text(encoding="utf-8"))

    manifest = load("manifest.json")
    if manifest["casesSha256"] != sha(DATA.glob("agent/*.jsonl")):
        raise ValueError("样本摘要与当前版本不同，请切回对应的样本版本")
    splits = ("dev", "holdout") if manifest["split"] == "all" else (manifest["split"],)
    cases = [case for split in splits for case in read_cases(split)
             if not manifest["case"] or case["id"] == manifest["case"]]
    with (directory / "raw.jsonl").open(encoding="utf-8") as f:
        records = [json.loads(line) for line in f]

    offset = 0
    runs = []
    for model in manifest["models"]:
        start = offset
        for i, case in enumerate(cases):
            configs = trials(case["group"], manifest["experiment"], manifest["strategy"], i)
            for (strategy, context, rag), labels in configs:
                if offset >= len(records):
                    raise ValueError("原始数据提前结束")
                row = records[offset]
                offset += 1
                if (row["id"], row["split"], row["model"], row["strategy"], row["context"],
                    row["rag"], row["mode"], [tuple(v) for v in row["labels"]]) != (
                    case["id"], case["split"], model, strategy, context, rag, manifest["mode"], labels
                ):
                    raise ValueError(f"第 {offset} 条记录不符合分组或顺序")
                if [t["q"] for t in row["turns"]] != [t["q"] for t in case["turns"]]:
                    raise ValueError(f"{row['id']} 轮次或原话有变化")
                for turn in row["turns"]:
                    if manifest["mode"] == "offline" and turn.get("usage"):
                        raise ValueError("离线记录中出现 Token")
                    if turn["metrics"].get("benefits"):
                        check_allocation(turn)
                    for item in turn["result"].get("citations", []):
                        if not sourced(item):
                            raise ValueError(f"{item['id']} 在当前版本中不可定位")
        runs.extend(dict(run, model=model or manifest["mode"]) for run in aggregate(records[start:offset]))
    if offset != len(records) or runs != load("summary.json")["runs"]:
        raise ValueError("原始数据与汇总不一致")
    return records


def compare(baseline, rerun):
    """Report per-case transitions, preserving multiple views on a trial."""
    groups = {}
    keys = ("id", "split", "group", "strategy", "context", "rag", "mode", "model", "labels")
    for old, new in zip(baseline, rerun, strict=True):
        if any(old[k] != new[k] for k in keys):
            raise ValueError("两份报告的样本或配置不同，无法逐例配对")
        previous = all(not t["issues"] for t in old["turns"])
        current = all(not t["issues"] for t in new["turns"])
        for experiment, variant in old["labels"]:
            key = (old["model"] or old["mode"], old["split"], experiment, variant)
            group = groups.setdefault(key, dict(n=0, gained=[], lost=[]))
            group["n"] += 1
            if previous != current:
                group["gained" if current else "lost"].append(old["id"])
    return groups


def main():
    parser = argparse.ArgumentParser(description="离线重算已有评测汇总并核对来源，不重跑模型")
    parser.add_argument("directory", type=Path, nargs="?", default=Path("evidence/v2/arena"))
    detail = parser.add_mutually_exclusive_group()
    detail.add_argument("--case", help="显示对应样本逐轮回答与引用")
    detail.add_argument("--compare", type=Path, help="对比第二次运行，列出新增通过与新增失败")
    parser.add_argument("--strategy", choices=STRATEGIES, default="dynamic")
    args = parser.parse_args()
    records = check(args.directory)
    print(f"已核对 {len(records)} 条场景配置记录，{sum(len(r['turns']) for r in records)} 条用户消息。")
    if args.compare:
        for key, result in sorted(compare(records, check(args.compare)).items()):
            print(*key, json.dumps(result, ensure_ascii=False))
        return
    if args.case:
        selected = [r for r in records if r["id"] == args.case and r["strategy"] == args.strategy]
        if not selected:
            raise SystemExit("未找到指定样本与工具策略")
        for row in selected:
            print(row["model"] or row["mode"], row["labels"])
            for turn in row["turns"]:
                result = turn["result"]
                print(turn["q"], turn["issues"], result["answer"], sep="\n")
                if result.get("plan"):
                    print(json.dumps(result["plan"], indent=2, ensure_ascii=False))
                for citation in result.get("citations", []):
                    print(citation["id"], citation["title"], citation["section"], citation["text"])
        return
    # Each configuration row may appear in several non-independent study slices.
    groups = {}
    for row in records:
        for exp, label in row["labels"]:
            groups.setdefault((row["model"] or row["mode"], exp, label), []).append(row)
    for (model, exp, label), rows in sorted(groups.items()):
        print(json.dumps(dict(report(rows, "combined", exp, label), model=model), ensure_ascii=False))


if __name__ == "__main__":
    main()
