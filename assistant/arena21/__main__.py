"""Independent read-only evaluation. Use --audit to avoid any runtime request."""

import argparse
import asyncio
import hashlib
import json
import os
import platform
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import httpx

from .grade import BUSINESS, score
from .report import summary, tools
from .transport import LOCAL, Wire, ms
from .world import BASE, HERE, WORLD, World, cases

FROZEN = ("suite.jsonl", "criteria.json", "world.json", "RUBRIC.md")
ARCHIVE = ("raw.jsonl", "summary.json", "manifest.json")
ROOT = HERE.parents[1]


def digest(paths):
    hasher = hashlib.sha256()
    for path in sorted(paths):
        hasher.update(str(path.relative_to(ROOT)).encode("utf-8"))
        hasher.update(path.read_bytes())
    return hasher.hexdigest()


def freeze_digest():
    return digest(HERE / k for k in FROZEN)


def metadata(args):
    try:
        git = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        git = None
    return {
        "git": git,
        "frozen": "1090f00",
        "frozenDigest": freeze_digest(),
        "clock": WORLD["clock"],
        "startedUTC": datetime.now(UTC).isoformat(),
        "python": platform.python_version(),
        "machine": platform.machine(),
        "assistantDigest": digest(
            p for p in (ROOT / "assistant").rglob("*") if p.suffix in {".md", ".py"}
        ),
        "model": args.model if args.mode == "local" else "offline",
        "mode": args.mode,
        "transport": "synthetic Java, clock, business state, wallet and preferences",
        "modelURL": LOCAL if args.mode == "local" else None,
        "method": os.getenv("CLIMBHUB_RAG_METHOD", "auto"),
        "strategy": "dynamic",
        "context": "selective",
        "limits": {
            k: os.environ["CLIMBHUB_MODEL_" + k]
            for k in (
                "MAX_ROUNDS",
                "MAX_CALLS",
                "TIMEOUT_SECONDS",
                "MAX_COMPLETION",
                "TOKEN_BUDGET",
            )
            if "CLIMBHUB_MODEL_" + k in os.environ
        },
        "concurrency": 1,
    }


def save(path, value):
    with path.open("x", encoding="utf-8") as file:
        print(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2), file=file)


def observe(data):
    # All words are from the frozen synthetic conversations. No provider prompts,
    # raw wallet, capability, account, or model's private output in the archive.
    fields = ("answer", "conditions", "mode", "shopId", "candidates", "plan", "citations", "access")
    log = (
        "modelName",
        "mode",
        "task",
        "status",
        "error",
        "failure",
        "rounds",
        "model",
        "calls",
        "constraints",
        "at",
        "until",
        "excluded",
        "scope",
        "contextBytes",
        "knowledgeBytes",
        "schemaBytes",
        "fallback",
        "firstResponseMs",
        "usage",
        "ms",
        "skills",
        "context",
    )
    return dict(
        {k: data[k] for k in fields if k in data},
        trace={k: data["trace"][k] for k in log if k in data["trace"]},
    )


def evaluate(case, index, turn):
    try:
        result = score(case, index, turn)
    except (KeyError, ValueError, TypeError, AttributeError, IndexError) as ex:
        expect = case["turns"][index]["expect"]
        goals = expect.get("goal")
        units = len(goals) if isinstance(goals, list) else len(expect.get("slots", [0]))
        result = {
            "issues": ["invalid-result-" + type(ex).__name__],
            "citations": [],
            "hard": False if expect["kind"] in BUSINESS else None,
            "ratings": [{"score": 0}] * units if goals else [],
        }
    return dict(**result, tools=tools(case, index, turn))


async def replay(case, local):
    from assistant.copilot import Turn, execute

    turns, history, memory = [], [], {}
    for index, item in enumerate(case["turns"]):
        revoked = bool(memory.get("revoked"))
        world = World(case, index, revoked)
        wire = Wire(world, local)
        exception = None
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(wire.route), trust_env=False
        ) as client:
            try:
                request = Turn(
                    message=item["q"],
                    profile=case.get("profile", {}),
                    strategy="dynamic",
                    history=history[-6:],
                    memory=memory,
                    grant=world.grant,
                )
                response = await execute(request, client, context="selective")
                data, memory = response["data"], response["memory"]
            # Preserve runtime failures in the denominator without exposing exception text.
            except Exception as ex:  # noqa: BLE001
                exception = type(ex).__name__
                data = {"trace": {"status": "error"}, "answer": ""}
            elapsed = ms(wire.start)
        first = next((req.get("receivedMs") for req in wire.requests if req["status"] == 200), None)
        turn = {
            "q": item["q"],
            "traceId": data["trace"].get("id"),
            "result": observe(data),
            "ms": elapsed,
            "firstMs": first,
            "reads": world.reads,
            "revoked": revoked,
            "exception": exception,
            "requests": wire.requests,
        }
        turn.update(evaluate(case, index, turn))
        if world.grant and world.grant in json.dumps(turn):
            raise RuntimeError("capability leak")
        turns.append(turn)
        history.append(item["q"])
    return {"id": case["id"], "group": case["group"], "local": case["local"], "turns": turns}


def audit(directory):
    def get(label):
        return json.loads((directory / label).read_text(encoding="utf-8"))

    manifest = get("manifest.json")
    if manifest["frozenDigest"] != freeze_digest():
        raise ValueError("different frozen data")
    records = []
    todo = [case for case in cases() if manifest["mode"] == "offline" or case["local"]]
    with (directory / "raw.jsonl").open(encoding="utf-8") as file:
        for line, case in zip(file, todo, strict=True):
            row = json.loads(line)
            if any(row[key] != case[key] for key in ("id", "group", "local")):
                raise ValueError("case order mismatch")
            for i, (turn, prompt) in enumerate(zip(row["turns"], case["turns"], strict=True)):
                if turn["q"] != prompt["q"] or (manifest["mode"] == "offline" and turn["requests"]):
                    raise ValueError("input or provider mismatch")
                if any(turn[k] != v for k, v in evaluate(case, i, turn).items()):
                    raise ValueError(f"score mismatch in {case['id']}, turn {i + 1}")
            records.append(row)
    if summary(records, manifest) != get("summary.json"):
        raise ValueError("aggregation mismatch")
    return records


async def run(args):
    os.environ.update(
        CLIMBHUB_MODEL_MODE=args.mode,
        CLIMBHUB_JAVA_URL=BASE,
        CLIMBHUB_MODEL_URL=LOCAL,
        CLIMBHUB_PUBLIC_TOOLS="direct",  # Never let an inherited MCP setting bypass the fixture.
        CLIMBHUB_LOCAL_CONTEXT="compact",
        CLIMBHUB_SKILLS="on",
    )
    if args.mode == "local":
        os.environ["CLIMBHUB_MODEL_NAME"] = args.model
    else:
        os.environ.pop("CLIMBHUB_MODEL_NAME", None)
    os.environ.pop("CLIMBHUB_MODEL_KEY", None)
    dest = args.output
    dest.mkdir(parents=True, exist_ok=True)
    if any((dest / file).exists() for file in ARCHIVE):
        raise SystemExit("已有结果，换一个目录以保留历史证据。")
    manifest = metadata(args)
    records = []
    todo = [case for case in cases() if args.mode == "offline" or case["local"]]
    async with httpx.AsyncClient(timeout=30, trust_env=False, follow_redirects=False) as client:
        if args.mode == "local":
            ready = await client.get(LOCAL.split("/v1/", 1)[0] + "/health")
            ready.raise_for_status()
        save(dest / "manifest.json", manifest)
        with (dest / "raw.jsonl").open("x", encoding="utf-8") as file:
            for i, case in enumerate(todo, 1):
                record = await replay(case, client if args.mode == "local" else None)
                records.append(record)
                print(
                    json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                    file=file,
                    flush=True,
                )
                print(f"{i}/{len(todo)}", flush=True)
    save(dest / "summary.json", summary(records, manifest))
    audit(dest)
    print(dest / "summary.json")


def main():
    parser = argparse.ArgumentParser(description="V2.1 独立复测。只模拟本地只读业务快照。")
    parser.add_argument("--mode", choices=("offline", "local"), default="offline")
    parser.add_argument("--model", default="Qwen3-0.6B-Q4_K_M")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(".run/arena21") / datetime.now().strftime("%Y%m%d-%H%M%S-%f"),
    )
    parser.add_argument("--audit", type=Path, help="从原始档案离线重算，不请求模型或业务")
    args = parser.parse_args()
    if args.audit:
        rows = audit(args.audit)
        print("复核通过", len(rows), "个会话", sum(len(r["turns"]) for r in rows), "轮")
    else:
        asyncio.run(run(args))


if __name__ == "__main__":
    main()
