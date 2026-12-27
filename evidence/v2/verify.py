"""Audit archived evidence locally. Does not invoke browsers, models or Java."""

import json
import struct
from hashlib import sha256
from pathlib import Path

from assistant.arena.audit import check, compare
from evidence.v2.rag.verify import verify as check_retrieval

ROOT = Path(__file__).parent


def read(relative):
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def verify():
    if not __debug__:
        raise SystemExit("请去掉 Python -O，启用断言。")
    before, after = read("baseline/v1.json"), read("checks/v1/round3.json")
    frozen = before["environment"]["sourceSHA256"]
    assert frozen == after["environment"]["sourceSHA256"] and len(frozen) == 4
    for name, digest in frozen.items():
        assert (
            sha256((ROOT.parent / "agent" / name).read_bytes()).hexdigest() == digest
        ), name
    for label in ("dynamic", "full"):
        for run in (before, after):
            assert run["summary"]["combined"][label]["success"] == [116, 116]
            assert len(run["rows"][label]) == 116
            assert all(not row["issues"] for row in run["rows"][label])
    print("V1 四份冻结脚本、两轮各两种策略与 116 个场景一致")
    check_retrieval()
    dashboard = read("web/dashboard.json")
    assert len(read("rag/summary.json")) == dashboard["ragRows"]
    for group in dashboard["agentRuns"]:
        folder = group["path"]
        data = read(folder + "/summary.json")
        assert group["mode"] == data["model"] and group["rows"] == len(data["runs"]), (
            folder
        )
        check(ROOT / folder)
    print(
        "已核对看板数据与原始记录",
        sum(g["rows"] for g in dashboard["agentRuns"]),
        "行 Agent 汇总",
    )
    first = check(ROOT / "arena")
    for path in ["arena/regression", "checks/final-arena", "checks/review-arena"]:
        if not (ROOT / path).exists():
            raise ValueError(f"缺少独立的再测记录 {path}")
        for (_, split, experiment, variant), result in compare(
            first, check(ROOT / path)
        ).items():
            if experiment == "B":
                print(path, split, variant, "相对首测", result)
    check(ROOT / "checks/depleted-retry")
    oracle = [
        json.loads(line)
        for line in (ROOT / "arena/planner.jsonl").read_text().splitlines()
    ]
    assert {r["seed"] for r in oracle} == set(range(1227, 1727))
    assert len(oracle) == 500 and all(r["match"] for r in oracle)
    test = read("checks/v2-integration.json")
    assert (
        test["profileIsolation"]
        and test["walletUnchanged"]
        and test["restartAndDelete"]
    )
    assert test["original"]["sessions"][:2] == test["moved"]["sessions"][:2]
    assert [s["remaining"] for s in test["original"]["sessions"]] == [4, 3, 2]
    assert test["oneLeft"]["total"] == test["timeBoundary"]["total"] == 88
    for plan in ("original", "moved", "oneLeft", "reset", "timeBoundary"):
        assert sum(s["cost"] for s in test[plan]["sessions"]) == test[plan]["total"]
    for report in ("mcp", "mcp-neural"):
        result = read("checks/" + report + ".json")
        assert result["privateRejected"] and set(result["tools"]) == {
            "gyms",
            "knowledge",
            "calendar",
        }
        assert all(
            t["equal"] and t["invalidRejected"] for t in result["tools"].values()
        )
    etiquette = read("checks/etiquette.json")
    assert etiquette[0]["sections"] == ["轮流尝试", "检查交叉线路", "把空间留给攀爬者"]
    assert etiquette[1]["sections"] == ["给建议前先询问"]
    assert all(v["calls"] == [] and v["status"] == "denied" for v in etiquette[2:])
    walkthrough = read("checks/walk.json")
    turns = walkthrough["steps"]
    assert len(turns) == 11 and walkthrough["walletUnchanged"]
    assert turns[1]["shop"] == 1 and turns[3]["shop"] == 2
    assert [t["status"] for t in (turns[2], turns[4])] == ["clarify", "clarify"]
    assert turns[5]["sessions"][1:] == turns[6]["sessions"][1:]
    assert turns[6]["sessions"][0][0] == "2026-06-11"
    assert "my_passes" in turns[8]["tools"]
    assert "my_passes" not in turns[10]["tools"]
    assert sum(s[3] for s in turns[10]["sessions"]) == 294
    print("真实 Java 网关对话 11 轮，已检查改期与撤权后的重新估价")
    browser = read("web/browser.json")
    assert len(browser["turns"]) == 13
    captures = browser["screens"] + dashboard["screens"]
    for screen in captures:
        path = ROOT / "web" / (screen["name"] + ".png")
        with path.open("rb") as image:
            header = image.read(24)
        assert header[:8] == bytes.fromhex("89504e470d0a1a0a")
        assert struct.unpack(">II", header[16:24]) == (
            screen["width"],
            screen["height"],
        ), path
    print(
        "500 组分配、集成记录、两组 MCP、13 轮对话和",
        len(captures),
        "张截图尺寸核对完成",
    )


if __name__ == "__main__":
    verify()
