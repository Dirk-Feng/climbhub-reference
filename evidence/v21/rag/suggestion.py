"""Offline study only. Unreviewed model drafts must not feed the UI or runtime."""

import json
import sys
from pathlib import Path
from time import perf_counter
from urllib.request import ProxyHandler, Request, build_opener

from .local_answer import MODEL, URL
from .study import HERE, read, save

SYSTEM = (
    "只根据给定的两场演示教材，用自己的话给出第一场的一句中文建议和一项注意事项。"
    "每项不超过二十五字。保留限制条件。不要承诺现场有对应线路。"
    "source是支持本次回答的材料编号。证据不足填0且两项留空。"
)
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "source": {"type": "integer", "enum": [0, 1, 2]},
        "advice": {"type": "string"},
        "caution": {"type": "string"},
    },
    "required": ["source", "advice", "caution"],
}


def probe(question, plan):
    refs = [item["citationId"] for item in plan["sessions"]]
    prompt = (
        question
        + "第一场怎么练，需要注意什么？\n"
        + "\n".join(
            f"[{i}] 第{i}场，{item['topic']}。{item['exercise']}"
            for i, item in enumerate(plan["sessions"], 1)
        )
    )
    payload = {
        "model": MODEL,
        "temperature": 0,
        "seed": 17,
        "max_tokens": 96,
        "chat_template_kwargs": {"enable_thinking": False},
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": prompt},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "Advice", "strict": True, "schema": SCHEMA},
        },
    }
    row = {"question": question, "source_ids": refs, "request": payload}
    req = Request(
        URL,
        json.dumps(payload, ensure_ascii=False).encode(),
        {"Content-Type": "application/json"},
    )
    start = perf_counter()
    try:
        with build_opener(ProxyHandler({})).open(req, timeout=60) as response:
            body = json.load(response)
        choice = body["choices"][0]
        row.update(
            output=choice["message"]["content"],
            usage=body.get("usage"),
            finish_reason=choice["finish_reason"],
        )
        decoded = json.loads(row["output"])
        row["first_session"] = decoded["source"] == 1
    except (OSError, KeyError, IndexError, TypeError, ValueError) as error:
        row["error"] = type(error).__name__
    row["ms"] = round((perf_counter() - start) * 1000, 3)
    return row


def main(out):
    cases = read(HERE / "training.jsonl")
    pairs = [
        (c["message"], d["plan"])
        for c, d in zip(cases[:6:2], cases[1:6:2], strict=True)
    ]
    assert len(pairs) == 3 and all(len(p["sessions"]) == 2 for _, p in pairs)
    save(out / "drafts.jsonl", (probe(q, p) for q, p in pairs))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
