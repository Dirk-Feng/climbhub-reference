"""Recompute V2.1 archives on CPU without model weights, providers, DB or HTTP."""

import json
import re
import struct
import subprocess
import sys
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from assistant.arena.audit import check
from assistant.arena.runner import DATA, sha
from assistant.arena.runner import ROOT as REPO
from assistant.arena21.__main__ import audit
from assistant.arena21.decisions import analyze
from assistant.rag.evaluate import LABELS, LEXICAL, METHODS, aggregate, metrics
from assistant.rag.index import CHUNKING, DOCS, passages
from evidence.v21.rag.baseline import audit_plans

ROOT = Path(__file__).parent
ACCEPTED = "91cf78b8de02b25947b5e497ba46a04d82e0f7a0"


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf8"))


def rows(path):
    return list(map(json.loads, (ROOT / path).read_text(encoding="utf8").splitlines()))


def business():
    before, after = [rows(f"business/{s}.jsonl") for s in ("before", "after")]
    same = ("message", "n", "eligible", "wallet", "reason")
    assert len(before) == len(after) == 86
    assert sum(len(t["visits"]) > 0 for t in before if t.get("n")) == 36
    for b, a in zip(before, after, strict=True):
        assert all(a.get(k) == b.get(k) for k in same)
        if "wallet" in a:
            assert a["kind"] == "COUNT" and a["status"] == "none"
        elif a["eligible"] > 200:
            assert (
                a["status"] == "partial" and a["scope"]["truncated"] and not a["visits"]
            )
        else:
            assert a["status"] == "ok" and all(
                v[0] == a["eligible"] for v in a["visits"]
            )
            assert len(a["visits"]) == (2 if "两场" in a["message"] else 1)
        assert a["scope"]["shownToPolicy"] <= 8
    for suffix in ("before", "after"):
        payload = (ROOT / f"business/payload-{suffix}.txt").read_text()
        a, b = map(int, re.search(r"full=(\d+) compact=(\d+)", payload).groups())
        assert a > 262144 and ((a == b) if suffix == "before" else b < 32768)
    print("核对 86 对业务快照、MySQL 完整与轻量列表")


def dialogue():
    experiments = rows("harness/context.jsonl")
    baseline = rows("harness/context-initial.jsonl")
    assert len(experiments) == len(baseline) == 112
    matrix = []
    for mode in ("recent", "mixed", "summary", "selective"):
        turns = [r for r in experiments if r["context"] == mode]
        assert len(turns) == 28 and all(
            "淋浴" in t["memory"]["plan"]["facilities"] for t in turns
        )
        assert turns[23]["status"] == "none" and turns[25]["status"] == "denied"
        assert not any(t["read"] for t in turns[24:])
        assert all(len(t["visits"]) == 2 for t in turns[26:])
        assert all(t["memory"]["revoked"] for t in turns[24:])
        assert all("budget" not in t["memory"]["plan"] for t in turns[8:])
        assert all(t["memoryBytes"] < 4096 for t in turns)
        matrix.append([(r["q"], r["memory"], r["status"], r["visits"]) for r in turns])
    assert all(v == matrix[0] for v in matrix)
    assert all(len(t["visits"]) == 1 for t in baseline if t["turn"] == 28)
    direct = rows("harness/transport.jsonl")
    assert len(direct) == 6
    for d, m in zip(direct[::2], direct[1::2], strict=True):
        assert d["trace"]["status"] == m["trace"]["status"] == "ok"
        assert all(
            d[k] == m[k]
            for k in ("plan", "sources", "candidates", "answer", "question")
        )
        assert all(r["ok"] for r in m["trace"]["mcp"]["requests"])
    for mode in ("offline", "local"):
        data = rows(f"harness/skills-{mode}.jsonl")
        assert len(data) == 8
        for a, b in zip(data[::2], data[1::2], strict=True):
            assert a["question"] == b["question"] and a["enabled"] != b["enabled"]
            for t in (a, b):
                assert bool(t["skills"]) == t["enabled"] and t["mode"] == mode
                assert bool(t["usage"]) == (
                    mode == "local" and any(x.get("tokens") for x in t["stages"])
                )
    rerun = rows("harness/skills-retest.jsonl")
    assert len(rerun) == 8
    for initial, retry in zip(data, rerun, strict=True):
        assert all(
            initial[k] == retry[k]
            for k in ("question", "enabled", "expected", "skills")
        )
        assert retry["mode"] == "local" and not retry["fallback"]
        assert all(
            req["status"] == 200 and req["tool"] in req["offered"]
            for req in retry["requests"]
        )
        assert (
            sum(req["usage"]["total_tokens"] for req in retry["requests"])
            == retry["usage"]["total_tokens"]
        )
        if "peer_samples" in retry["expected"]:
            last = retry["requests"][-1]
            assert (
                last["shopsAllowed"] == [None, retry["chosen"]]
                and last["shop"] == retry["chosen"]
            )
        expected = set(retry["expected"])
        ok = retry["status"] == "ok" and expected <= set(retry["actions"])
        if "停车" in retry["question"]:
            ok = ok and retry["chosen"] == 2
        for term, doc in (("捏点", "pinch"), ("圆包", "sloper"), ("换脚", "swap")):
            if term in retry["question"]:
                ok = ok and doc in retry["docs"]
        if "my_passes" in expected:
            plan = retry["plan"]
            ok = (
                ok
                and plan["total"] == 90
                and len(plan["sessions"]) == 2
                and all(s["citationId"].startswith("pinch-") for s in plan["sessions"])
            )
        assert retry["passed"] == ok
    print("复核 4 × 28 轮、3 组 MCP 成对结果及 Skills 开关")


def retrieval(folder, methods):
    src = load(folder / "run.json")
    for key, val in src["code_sha256"].items():
        assert sha256((DOCS.parent / key).read_bytes()).hexdigest() == val
    labels = {}
    for split, digest in src["qrels"].items():
        path = LABELS / (split + ".jsonl")
        assert sha256(path.read_bytes()).hexdigest() == digest
        labels[split] = {
            d["id"]: d for d in map(json.loads, path.read_text().splitlines())
        }
    assert set(labels) == {"dev", "holdout"} and src.get("finished_utc")
    documents = {
        c: {r["id"]: r["doc_id"] for doc in DOCS.glob("*.md") for r in passages(doc, c)}
        for c in CHUNKING
    }
    trials = defaultdict(list)
    for row in rows(folder / "raw.jsonl"):
        split, kind, method = row["split"], row["chunking"], row["method"]
        assert all(row[k] == v for k, v in labels[split][row["id"]].items())
        assert all(documents[kind][h["id"]] == h["doc_id"] for h in row["hits"])
        assert all(
            row[k] == v
            for k, v in metrics(
                row["relevance"], [h["doc_id"] for h in row["hits"]]
            ).items()
        )
        trials[split, kind, method].append(row)
    keys = {(s, c, m) for s in labels for c in CHUNKING for m in methods}
    assert set(trials) == keys
    for item in load(folder / "summary.json"):
        key = item["split"], item["chunking"], item["method"]
        keys.remove(key)
        samples = trials[key]
        assert len(samples) == len(labels[key[0]]) and {
            r["id"] for r in samples
        } == set(labels[key[0]])
        assert all(item[k] == v for k, v in aggregate(samples).items())
    assert not keys
    print(folder, "重新计算", sum(map(len, trials.values())), "次检索和引用定位")


def plans(records):
    """Check every displayed session, including unscored turns, independent of the benchmark."""
    counts = defaultdict(int)
    for row in records:
        for turn in row["turns"]:
            view = turn["result"]
            plan = view.get("plan")
            if not plan:
                continue
            counts["plans"] += 1
            sources = {c["id"]: c for c in view["citations"]}
            visits = plan["sessions"]
            assert len(visits) == len({slot["date"] for slot in visits})
            assert sum(v["cost"] for v in visits) == plan["total"]
            assert plan["budget"] is None or plan["total"] <= plan["budget"]
            for v in visits:
                assert v["cost"] == (v["price"] if v["payment"] == "单次票" else 0)
                assert v["remaining"] is None or v["remaining"] >= 0
                assert v["start"] < v["end"]
                if v["supported"]:
                    cited = sources[v["citationId"]]
                    assert (v["topic"], v["exercise"]) == (
                        cited["section"],
                        cited["text"],
                    )
                    counts["linked"] += 1
                else:
                    assert v["citationId"] is None and "资料不足" in v["exercise"]
                    counts["withheld"] += 1
    print("逐场核算价格、时段和练习原文", dict(counts))


def experiments():
    for stage in ("first", "regression"):
        a = ROOT / "independent" / stage
        b = ROOT / "local" / stage
        offline, local = audit(a), audit(b)
        assert len(offline) == 64 and len(local) == 27
        assert analyze(offline, local) == load(b / "decisions.json")
        print(stage, "核对独立问答和真实模型逐步动作")
    assert len(check(ROOT / "legacy/preflight")) == 120
    for name in ("offline", "arena"):
        records = check(ROOT / "acceptance" / name)
        assert len(records) == 392
        plans(records)
    clean_offline = audit(ROOT / "acceptance/independent")
    clean_local = audit(ROOT / "acceptance/local")
    assert len(clean_offline) == 64 and len(clean_local) == 27
    plans(clean_offline)
    plans(clean_local)
    assert analyze(clean_offline, clean_local) == load(
        "acceptance/local/decisions.json"
    )
    print("同一验收版本的独立评测和模型请求记录匹配")
    for name in ("offline", "arena"):
        print("训练来源", name, audit_plans(ROOT / "acceptance" / name / "raw.jsonl"))

    for file in ("business/planner.jsonl", "acceptance/planner.jsonl"):
        sample = rows(file)
        assert [r["seed"] for r in sample] == list(range(1227, 1727)) and all(
            r["match"] for r in sample
        )
    print("V2 预检、两次全量 Arena、干净副本 64 会话、两轮 500 组穷举")
    retrieval(Path("acceptance/lexical"), LEXICAL)
    retrieval(Path("acceptance/retrieval"), METHODS)
    for before, after in zip(
        load("../v2/rag/frozen/summary.json"),
        load("acceptance/retrieval/summary.json"),
        strict=True,
    ):
        assert all(
            before[k] == after[k]
            for k in (
                "chunking",
                "method",
                "split",
                "n",
                "recall5",
                "recall10",
                "mrr10",
                "ndcg10",
            )
        )
    for group in ("web", "web/final"):
        folder = ROOT / group
        dashboard = load(folder / "arena.json")
        browser = load(folder / "browser.json")
        assert len(browser["turns"]) == 14 and browser["mode"] == "offline"
        archived = [
            "independent/first",
            "independent/regression",
            "local/first",
            "local/regression",
        ]
        if group == "web/final":
            archived.extend(["acceptance/independent", "acceptance/local"])
        expected = {}
        for name in archived:
            path = name + "/summary.json"
            for run in load(path)["runs"]:
                expected[path, run["split"]] = (run["n"], run["passed"])
        for row in dashboard["grades"]:
            assert expected.pop((row["path"], row["split"])) == (
                row["n"],
                row["passed"],
            )
        assert not expected
        for shot in dashboard["screens"] + browser["screens"]:
            png = (folder / (shot["name"] + ".png")).read_bytes()
            assert struct.unpack(">II", png[16:24]) == (shot["width"], shot["height"])
        print(group, "已核对 14 轮、", len(dashboard["grades"]), "组看板记录与截图尺寸")


def acceptance():
    root = ROOT / "acceptance"
    commands = (root / "progress.txt").read_text().splitlines()
    completed = []
    for run, result in zip(commands[::2], commands[1::2], strict=True):
        _, revision, key, plus, command = run.split(" ", 4)
        assert revision == ACCEPTED and plus == "+" and command
        assert result.split()[1:] == [key, "exit", "0"]
        completed.append(key)
    assert completed == [
        "doctor",
        "v1",
        "v2",
        "reset",
        "build",
        "lexical",
        "mcp",
        "offline",
        "models",
        "vectors",
        "retrieval",
        "arena",
        "mcp-neural",
        "tests",
        "plan",
        "independent",
        "v21",
        "review",
        "status",
        "local",
    ]
    assert (
        load("acceptance/independent/manifest.json")["assistantDigest"]
        == load("acceptance/local/manifest.json")["assistantDigest"]
    )
    for name in ("offline", "arena", "independent", "local"):
        manifest = load(f"acceptance/{name}/manifest.json")
        assert manifest["git"] == ACCEPTED
        if name in ("offline", "arena"):
            assert manifest["casesSha256"] == sha(DATA.glob("agent/*.jsonl"))
            assert manifest["sourcesSha256"] == sha(
                list((REPO / "assistant").rglob("*.py"))
                + list((REPO / "assistant").rglob("*.md"))
                + list((REPO / "src/main/java/hub").rglob("*.java"))
            )
    saved = load("acceptance/round3.json")
    assert (
        saved["environment"]["sourceSHA256"]
        == load("../v2/baseline/v1.json")["environment"]["sourceSHA256"]
    )
    for label in ("dynamic", "full"):
        assert saved["summary"]["combined"][label]["success"] == [116, 116]
        assert len(saved["rows"][label]) == 116 and not any(
            t["issues"] for t in saved["rows"][label]
        )
    assert len(load("acceptance/persistence.json")) == 12
    v2 = load("acceptance/v2-integration.json")
    assert all(
        v2[k] for k in ("restartAndDelete", "walletUnchanged", "profileIsolation")
    )
    for name in ("mcp", "mcp-neural"):
        probe = load("acceptance/" + name + ".json")
        assert probe["privateRejected"] and set(probe["tools"]) == {
            "knowledge",
            "gyms",
            "calendar",
        }
        assert all(t["equal"] and t["invalidRejected"] for t in probe["tools"].values())
    print("核对验收版本、串行退出状态、冻结 V1、持久化记录、V2 联调与两轮 MCP")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("请启用 Python 断言")
    subprocess.run([sys.executable, "-m", "evidence.v2.verify"], check=True)
    subprocess.run([sys.executable, "-m", "evidence.v21.rag.verify"], check=True)
    business()
    dialogue()
    acceptance()
    experiments()
