"""Loopback-only Qwen probe and optional verified GGUF download. No API key used."""

import argparse
import asyncio
import json
import os
import tarfile
import tempfile
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from urllib.request import urlopen

import httpx

from .copilot import Turn, execute
from .copilot.provider import local_url, usage
from .runtime.io import receive

MODEL = Path(".run/models/Qwen3-0.6B-Q4_K_M.gguf")
HASH = "ac2d97712095a558e31573f62f466a3f9d93990898b0ec79d7c974c1780d524a"


def install():
    # Reassemble only the publisher's five data files. Do not execute npm hooks.
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=MODEL.parent) as folder:
        path = Path(folder) / "weights"
        digest = sha256()
        with path.open("wb") as dst:
            for i in range(1, 6):
                package = f"tripilot-model-qwen-part-{i}"
                url = f"https://registry.npmjs.org/{package}/-/{package}-0.1.0-alpha.1.tgz"
                with (
                    urlopen(url, timeout=120) as src,
                    tarfile.open(mode="r|gz", fileobj=src) as tar,
                ):
                    for member in tar:
                        if (
                            member.name == "package/artifacts/weights.part"
                            and member.isfile()
                        ):
                            if member.size > 80000000:
                                raise ValueError("invalid fragment")
                            data = tar.extractfile(member).read()
                            digest.update(data)
                            dst.write(data)
                            break
        if digest.hexdigest() != HASH:
            raise ValueError("GGUF SHA-256 mismatch")
        os.replace(path, MODEL)
    print("已校验", MODEL, HASH)


async def probe(question):
    """Separate unconstrained language smoke test from the evidence-bound UI."""
    os.environ["CLIMBHUB_MODEL_MODE"] = "local"
    async with httpx.AsyncClient(trust_env=False, timeout=45) as client:
        data = (await execute(Turn(message=question), client))["data"]
        trace = data["trace"]
        if not trace.get("usage") or trace.get("fallback") or not data["citations"]:
            raise SystemExit(
                "模型决策或教材检索未通过。请检查 llama-server、Java 和索引。"
            )
        first = data["citations"][0]
        payload = {
            "model": trace["modelName"],
            "temperature": 0,
            "max_tokens": 160,
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [
                {
                    "role": "system",
                    "content": "只根据引文，用一句中文回答，句末注明 [1]。不要推理过程。",
                },
                {
                    "role": "user",
                    "content": question + "\n引文 [1] " + first["text"] + " /no_think",
                },
            ],
        }
        start = perf_counter()
        result, _ = await receive(client, "POST", local_url(), 65536, json=payload)
        response = result["choices"][0]["message"]["content"].strip()
        if "<think" in response or "</think" in response:
            raise SystemExit("请关闭模型思考输出")
        return {
            "model": trace["modelName"],
            "question": question,
            "mode": "local",
            "actions": trace["calls"],
            "actionUsage": trace["usage"],
            "decisionMs": trace["ms"],
            "firstResponseMs": trace.get("firstResponseMs"),
            "source": first,
            "generated": response,
            "generationUsage": usage(result),
            "generationMs": round((perf_counter() - start) * 1000, 2),
            "citationMarker": "[1]" in response,
            "note": "独立生成探针，需人工核实引文支持程度。产品回答单独由证据合成。",
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--download",
        action="store_true",
        help="从公开 npm 下载并校验约 397 MB Qwen3-0.6B GGUF",
    )
    parser.add_argument("--question", default="小脚点总踩不稳，先观察什么？")
    args = parser.parse_args()
    if args.download:
        install()
    else:
        print(
            json.dumps(asyncio.run(probe(args.question)), ensure_ascii=False, indent=2)
        )
