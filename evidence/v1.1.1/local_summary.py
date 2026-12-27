"""Read one local soak.json/levels.json without Docker, secrets or Linux-only counters."""
from collections import Counter
import json
from pathlib import Path
import sys

from summarize import group, latency, read


def report(path):
    data = read(path) if path.suffix == ".gz" else json.loads(path.read_bytes())
    phases = data["phases"]
    if data.get("schema") != 2 or not phases:
        raise SystemExit("需要 V1.1.1 混合负载或分级负载的非空记录")
    raw = [row for p in phases for row in p["raw"]]
    seconds = sum(p["seconds"] for p in phases)
    if not raw or seconds <= 0:
        raise SystemExit("未找到完整的请求样本")
    if any(p["requests"] != len(p["raw"]) for p in phases):
        raise SystemExit("阶段样本数不一致")
    print("version", data["meta"]["version"], "s", round(seconds, 3))
    print("planned", [s[0] for s in data["steps"]], "observed", [p["phase"] for p in phases])
    print("kind valid n req/s valid/s p50 p95 p99 max >2s >5s >10s >20s")
    for name, rows in [("ALL", raw), *sorted(group(raw, lambda r: r["kind"]).items())]:
        valid = sum(r["result"] in ("ok", "issued") for r in rows)
        print(name, valid, len(rows), round(len(rows)/seconds, 4), round(valid/seconds, 4), *latency(rows))
    print("results", dict(Counter(r["result"] for r in raw)))
    print("503 by instance (0 = no header)", dict(Counter(r["instance"] for r in raw if r["http"] == 503)))
    print("unknown", [(r["kind"],r["client"]) for r in raw if r["unknown"]])
    print("paid and verified by client", sum(r["kind"]=="pay" and r["result"]=="issued" for r in raw),
          sum(r["kind"]=="verify" and r["result"]=="ok" for r in raw))
    print("database", {k:data.get(k) for k in ("orders","cards","visits","receipts","daily")})
    if "final" not in data or phases[-1]["phase"] != "recovery":
        print("记录不完整，核对原始命令日志")
    print("仅重算样本，严格断言与全库核账请看原命令输出和退出码。")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("python3 -B evidence/v1.1.1/local_summary.py /path/to/soak.json")
    report(Path(sys.argv[1]))
