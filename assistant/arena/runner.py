"""Run a paired study without sending oracle labels or history of other trials."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

import httpx

from .fixtures import BASE, CLOCK, DATA, Snapshot, read_cases
from .judge import judge
from .report import aggregate

STRATEGIES = ("dynamic", "full", "discover")
CONTEXTS = ("recent", "summary", "mixed", "selective")
ROOT = DATA.parents[1]


def trials(group, experiment, strategy, pos):
    """Rotate treatment order. Reuse identical configuration for intersecting subsets."""
    strategies = STRATEGIES if strategy == "all" else (strategy,)
    reference = strategies[0]
    conditions = {}

    def include(name, label, *, policy=reference, memory="selective", knowledge=True):
        if experiment in ("all", name):
            conditions.setdefault((policy, memory, knowledge), []).append((name, label))

    for s in strategies:
        include("B", s, policy=s)
    if group == "long":
        for m in CONTEXTS:
            include("C", m, memory=m)
    if group == "joint":
        include("D", "java", knowledge=False)
        include("D", "joint")
    if group in ("single", "multi", "changed"):
        include("E", group)
    options = list(conditions.items())
    if options:
        idx = pos % len(options)
        yield from options[idx:] + options[:idx]


def dump(data):
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha(files):
    digest = hashlib.sha256()
    for file in sorted(files):
        digest.update(str(file.relative_to(ROOT)).encode())
        digest.update(file.read_bytes())
    return digest.hexdigest()


def metadata(args):
    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        head = None
    return dict(
        clock=CLOCK, startedUTC=datetime.now(timezone.utc).isoformat(), git=head,
        mode=args.mode, models=args.model or [os.getenv("CLIMBHUB_MODEL_NAME") if args.mode != "offline" else None],
        split=args.split, case=args.case, strategy=args.strategy, experiment=args.experiment,
        python=platform.python_version(), machine=platform.machine(),
        retrieval=os.getenv("CLIMBHUB_RAG_METHOD","auto"),
        casesSha256=sha(DATA.glob("agent/*.jsonl")),
        sourcesSha256=sha(list((ROOT / "assistant").rglob("*.py")) +
                          list((ROOT / "assistant").rglob("*.md")) +
                          list((ROOT / "src/main/java/hub").rglob("*.java"))),
        concurrency=1, entry="assistant.copilot.execute", public="Java 18740",
        simulated="wallets, profile input, explicit changed events",
    )


@contextmanager
def model_env(mode, model):
    previous = {k: os.getenv(k) for k in ("CLIMBHUB_MODEL_NAME", "CLIMBHUB_MODEL_MODE", "CLIMBHUB_JAVA_URL")}
    os.environ["CLIMBHUB_MODEL_MODE"] = mode
    os.environ["CLIMBHUB_JAVA_URL"] = BASE
    if model:
        os.environ["CLIMBHUB_MODEL_NAME"] = model
    try:
        yield
    finally:
        for k, v in previous.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def failed_metrics(expected, index):
    kind = expected["outcome"]
    fields = []
    if kind in ("venue", "plan", "empty"):
        fields.append("hard")
    if kind in ("venue", "plan"):
        fields.append("fees")
    if kind == "plan":
        fields.append("schedule")
    if kind == "clarify":
        fields.append("clarification")
    if expected.get("cite"):
        fields.append("topic")
    if index:
        fields.append("followup")
    return {k: False for k in fields}


def observe(data, snap, elapsed):
    trace = data.get("trace", {})
    calls = trace.get("calls", [])
    steps = trace.get("model", [])
    usage = trace.get("usage")
    return dict(
        traceId=trace.get("id"), elapsedMs=elapsed, httpReads=len(snap.reads), reads=snap.reads, status=trace.get("status"),
        calls=len(calls), rounds=trace.get("rounds", 0), schemaBytes=trace.get("schemaBytes", 0),
        messageBytes=sum(s.get("inputBytes", 0) for s in steps),
        knowledgeBytes=trace.get("knowledgeBytes", 0), contextBytes=trace.get("contextBytes", 0),
        duplicates=sum(c.get("status") == "duplicate" for c in calls),
        toolMs=round(sum(c.get("ms", 0) for c in calls), 2),
        usage=usage, firstResponseMs=trace.get("firstResponseMs"), fallback=trace.get("fallback"),
        providerCalls=sum(stage.get("mode") in ("local", "live") for stage in steps),
        # Allowlist the public answer and execution details. Never persist grants or model messages.
        result={k: data[k] for k in (
            "mode", "answer", "conditions", "shopId", "candidates", "plan", "citations", "suggestedProfile"
        ) if k in data},
        trace={k: trace[k] for k in (
            "task", "at", "until", "strategy", "mode", "modelName", "skills", "calls", "model",
            "fallback", "evidence", "excluded", "constraints", "summaryBytes", "failure",
            "required", "allocations", "firstResponseMs", "context"
        ) if k in trace},
    )


async def replay(client, snap, case, condition, labels, mode, model):
    from assistant.copilot import Turn, execute

    policy, context, rag = condition
    memory, prompts, turns = {}, [], []
    for i, item in enumerate(case["turns"]):
        snap.start(case, i)
        q, expected = item["q"], item["assertions"]
        history = [] if context == "summary" else prompts[-2:] if context == "mixed" else prompts[-6:]
        state = {} if context == "recent" else memory
        # Deliberately strip structured state only for public long histories.
        if context == "recent" and (snap.wallet or case.get("profile")):
            raise ValueError("history ablation cannot reset consent")
        # As in Java GuideAccess.begin, a previous withdrawal prevents reissuing a
        # grant. No case in this collection performs explicit renewConsent.
        if state.get("revoked"):
            snap.grant = None
        turn = Turn(message=q, profile=case.get("profile", {}), strategy=policy,
                    memory=state, history=history, grant=snap.grant)
        start = perf_counter()
        response = await execute(turn, client, context=context, rag=rag)
        elapsed = round((perf_counter() - start) * 1000, 2)
        data, memory = response["data"], response["memory"]
        if data.get("mode") != mode:
            raise ValueError(f"unexpected model mode: {data.get('mode')}")
        if mode == "offline" and data["trace"].get("usage"):
            raise ValueError("unexpected provider usage in offline mode")
        prompts.append(q)
        try:
            issues, metrics = await judge(expected, data, snap, i)
        except (KeyError, TypeError, ValueError) as exc:
            issues = ["invalid-result-" + type(exc).__name__]
            metrics = failed_metrics(expected, i)
            if snap.wallet and expected["outcome"] in ("venue", "plan", "empty"):
                metrics["benefits"] = False
        item = dict(q=q, expected=expected["outcome"], wallet=snap.wallet, change=snap.change,
                    issues=issues, metrics=metrics, **observe(data, snap, elapsed))
        if snap.grant and snap.grant in dump(item):
            raise RuntimeError("private capability reached benchmark output")
        turns.append(item)
    return dict(id=case["id"], group=case["group"], split=case["split"], labels=labels,
                strategy=policy, context=context, rag=rag, mode=mode, model=model, turns=turns)


def write_new(path, data):
    with path.open("x", encoding="utf-8") as file:
        print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), file=file)


async def run(args):
    splits = ["dev", "holdout"] if args.split == "all" else [args.split]
    cases = [c for split in splits for c in read_cases(split) if not args.case or c["id"] == args.case]
    work = [(case, cfg, labels) for i, case in enumerate(cases)
            for cfg, labels in trials(case["group"], args.experiment, args.strategy, i)]
    if not work:
        raise SystemExit("当前分组与筛选没有交集，请检查 --split、--case、--experiment")
    dest = args.output
    dest.mkdir(parents=True, exist_ok=True)
    if any((dest / f).exists() for f in ("raw.jsonl", "manifest.json", "summary.json")):
        raise SystemExit("输出已存在，请用 --output 另选空目录，保留原始结果")
    runs = []
    async with httpx.AsyncClient(trust_env=False, timeout=10) as public:
        snapshot = Snapshot(public)
        await snapshot.check_seed()
        manifest = metadata(args)
        write_new(dest / "manifest.json", manifest)
        with (dest / "raw.jsonl").open("x", encoding="utf-8") as out:
            for alias in manifest["models"]:
                with model_env(args.mode, alias):
                    records = []
                    mounts = {"http://127.0.0.1:18740": httpx.MockTransport(snapshot.read)}
                    async with httpx.AsyncClient(
                        mounts=mounts, timeout=60, trust_env=False, follow_redirects=False,
                    ) as client:
                        for case, cfg, labels in work:
                            result = await replay(client, snapshot, case, cfg, labels, args.mode, alias)
                            print(dump(result), file=out, flush=True)
                            records.append(result)
                            if args.case:
                                for turn in result["turns"]:
                                    print(*cfg, turn["q"], turn["issues"], turn["result"]["answer"])
                    for row in aggregate(records):
                        runs.append(dict(row, model=alias or args.mode))
                        print(row["split"], row["experiment"], row["variant"],
                              f"{row['passed']}/{row['n']}", row["issues"], flush=True)
    write_new(dest / "summary.json", dict(clock=CLOCK, model=args.mode, runs=runs))
    print(dest / "summary.json")
