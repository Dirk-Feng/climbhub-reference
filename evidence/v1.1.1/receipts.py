"""Follow unknown client writes into Java and the two projections. Never turn a timeout into a success."""
from collections import Counter, defaultdict
import sys

from summarize import ROOT, lines, read


def inspect(name):
    root = ROOT/name
    source = root/"soak.json.gz"
    data = read(source if source.exists() else root/"levels.json.gz")
    rows = [r for p in data["phases"] for r in p["raw"]]
    spans = {r["client"]:r for r in lines(root/"spans.jsonl.gz")}
    http = {r["traceId"]:r for r in lines(root/"http.jsonl.gz") if r.get("message")=="http" and r.get("traceId")}
    commits = defaultdict(list)
    events = Counter()
    duplicates = Counter()
    for r in lines(root/"events.jsonl.gz"):
        if r.get("duplicate"):
            duplicates[r["kind"]] += 1
        if r["message"] == "projection-committed":
            events[r["event"]] += 1
            commits[r["traceId"]].append((r["order"],r["kind"]))
    acknowledged = 0
    produced = []
    print(name, "delivery duplicates by kind",dict(duplicates),"commits by event multiplicity",dict(Counter(events.values())))
    for row in rows:
        if row["kind"] not in ("pay","verify"):
            continue
        span=spans.get(row["client"],{})
        trace=row["trace"] or span.get("traceId")
        if row["trace"] and span:
            assert row["trace"]==span["traceId"]
        request=http.get(trace,{})
        receipts=commits.get(trace,[]) if trace else []
        if row["unknown"] or row["result"] not in ("issued","ok"):
            print("check",row["kind"],row["client"],row["http"],row["ms"],"trace",trace,
                  "java",request.get("status"),request.get("ms"),"projections",receipts)
        if row["kind"]=="pay":
            acknowledged+=row["result"]=="issued"
            if receipts:
                if len({order for order,kind in receipts})!=1 or sorted(kind for order,kind in receipts)!=["NOTICE","REPORT"]:
                    print("incomplete pair",trace,receipts)
                else:
                    produced.append(receipts[0][0])
    print("paid per client / linked receipt pairs / distinct order ids / mysql",
          acknowledged,len(produced),len(set(produced)),data.get("orders"))


if __name__=="__main__":
    for arg in sys.argv[1:]:
        inspect(arg)
