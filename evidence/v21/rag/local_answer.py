"""Local-only grounded generation probe. No generated assertion is served to users."""

import json
import sys
from pathlib import Path
from time import perf_counter
from urllib.request import ProxyHandler, Request, build_opener

from assistant.rag import search
from assistant.rag.index import ROOT

URL = "http://127.0.0.1:18748/v1/chat/completions"
MODEL = "Qwen3-0.6B-Q4_K_M.gguf"
SYSTEM = (
    "你是谨慎的中文攀岩教材助手。先选最能直接回答问题的段落编号。"
    "从那一段中完整抄出一句能回答问题的原句，包含句号，不续写。"
    "资料不足时编号为0，原句留空。只返回结构化结果。"
)


def generate(question, rows):
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "source": {"type": "integer", "enum": list(range(len(rows) + 1))},
            "quote": {"type": "string"},
        },
        "required": ["source", "quote"],
    }
    prompt = (
        question
        + "\n"
        + "\n".join(f"[{i}] {r['section']}。{r['text']}" for i, r in enumerate(rows, 1))
    )
    payload = {
        "model": MODEL,
        "temperature": 0,
        "seed": 17,
        "max_tokens": 100,
        "chat_template_kwargs": {"enable_thinking": False},
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": prompt},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "Evidence", "strict": True, "schema": schema},
        },
    }
    req = Request(
        URL,
        json.dumps(payload, ensure_ascii=False).encode(),
        {"Content-Type": "application/json"},
    )
    start = perf_counter()
    with build_opener(ProxyHandler({})).open(req, timeout=60) as response:
        body = json.load(response)
    return body, round((perf_counter() - start) * 1000, 3)


def probe(case):
    start = perf_counter()
    hits = search(case["query"], k=4, method="rewrite")
    row = {
        "id": case["id"],
        "query": case["query"],
        "method": "local",
        "candidates": [h["id"] for h in hits],
        "model": MODEL,
    }
    try:
        body, model_ms = generate(case["query"], hits)
        choice = body["choices"][0]
        text = choice["message"]["content"]
        row.update(
            usage=body.get("usage"),
            model_ms=model_ms,
            finish_reason=choice["finish_reason"],
            output=text,
        )
        value = json.loads(text)
        number = value["source"]
        if not number:
            row.update(hits=[], answer="证据不足，暂不作答。", decision="abstain")
        elif type(number) is int and 1 <= number <= len(hits):
            chosen = hits[number - 1]
            quote = value["quote"]
            valid = quote.endswith("。") and quote[:-1] in chosen["text"].strip(
                "。"
            ).split("。")
            answer = quote if valid else chosen["text"]
            row.update(
                hits=[chosen],
                answer=answer + " [1]",
                decision="quote" if valid else "fallback_text",
            )
        else:
            raise ValueError("rank")
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        row.update(decision="error", error=type(error).__name__, hits=[])
    row["ms"] = round((perf_counter() - start) * 1000, 3)
    return row


def main(path):
    source = ROOT / "assistant/arena/rag/holdout.jsonl"
    with path.open("x", encoding="utf-8") as target:
        for case in map(json.loads, source.read_text(encoding="utf-8").splitlines()):
            row = probe(case)
            target.write(json.dumps(row, ensure_ascii=False) + "\n")
            target.flush()
            print(row["id"], row["decision"], row["ms"], flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
