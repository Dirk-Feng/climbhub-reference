"""Run only against the unmodified, fixed June stack at 6df6831, in offline mode.

Usage on that checkout with challenge.py and this script present:
    .run/venv/bin/python -m evidence.agent.challenge_baseline > initial.json
Never update the pinned initial result when evaluating a changed service.
"""

import hashlib
import json
from pathlib import Path

import httpx

from evidence.agent import evaluate as e
from evidence.agent.challenge import EXTRA, check


def main():
    assert len(EXTRA) >= 40
    assert len(set(c.name for c in EXTRA)) == len(set(c.turns for c in EXTRA)) == len(EXTRA)
    assert not set(c.turns for c in EXTRA).intersection(c.turns for c in e.CASES)
    assert e.client.get("http://127.0.0.1:18741/health").json()["mode"] == "offline"
    assert e.endpoint("public/clock")["now"].startswith("2026-06-10T10:00")
    sources = [Path(__file__), Path(__file__).with_name("challenge.py"), e.DIR / "evaluate.py"]
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    rows = {"dynamic": [], "full": []}
    token = e.login("user1")
    try:
        for index, case in enumerate(EXTRA):
            for strategy in list(rows)[:: (-1 if index % 2 else 1)]:
                result = e.run_case(case, strategy, token)
                record = e.record(case, strategy, result)
                record["issues"] += check(case, result)
                record["conditions"] = result.get("conditions")
                rows[strategy].append(record)
    finally:
        e.endpoint("logout", {}, token)
    print(json.dumps({
        "serviceCommit": "6df68310f1b231bd2c06c2ba956bf8b39f154425",
        "mode": "offline", "fixedClock": True, "sourceSHA256": hashes,
        "scope": "final turn counters, visible state and independent Java reads; unmodified v2 services",
        "summary": {k: e.summarize(v) for k, v in rows.items()}, "rows": rows,
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    with httpx.Client(timeout=30, trust_env=False) as e.client:
        main()
