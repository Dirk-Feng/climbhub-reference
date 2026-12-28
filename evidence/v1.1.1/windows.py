"""Estimate active-health overlap. Does not assume every failed probe is an eviction."""
from collections import Counter, defaultdict
import sys

from summarize import ROOT, group, lines, read


def intervals(events, threshold, start, end):
    # Caddy logs transitions back up, not every success. Bound each completed period
    # by two models: failures accumulate since last up, or only the last failure is certain.
    windows = defaultdict(list)
    unresolved = Counter()
    failures = defaultdict(list)
    for event in sorted(events, key=lambda r:r["ts"]):
        host = event.get("host")
        what = event.get("event",event.get("msg"))
        t = event["ts"]
        if what == "HTTP request failed":
            failures[host].append(t)
        if what == "host is up":
            attempts = failures.pop(host, [])
            if len(attempts) >= threshold:
                early, late = attempts[threshold-1], attempts[-1] if threshold > 1 else attempts[0]
                if t >= start and early <= end:
                    windows[host].append((max(early,start),max(late,start),min(t,end)))
            elif start <= t <= end:
                unresolved["incomplete start"] += 1
    for pending in failures.values():
        if len(pending) >= threshold and pending[threshold-1]<=end:
            unresolved["unconfirmed end"] += 1
    print("active periods by node", {k:len(v) for k,v in windows.items()}, "missing",dict(unresolved))
    if len(windows)!=2:
        return 0,0
    left,right = windows.values()
    return tuple(round(sum(max(0,min(a[2],b[2])-max(a[i],b[i]))
                           for a in left for b in right),3) for i in (1,0))


def analyze(name):
    print(name)
    if name=="v1.1":
        events=list(lines(ROOT.parent/"v1.1/logs/soak-gateway.jsonl"))
        print("estimated overlap s",intervals(events,1,0,float("inf")))
        return
    folder=ROOT/name
    path=folder/"soak.json.gz"
    data=read(path if path.exists() else folder/"levels.json.gz")
    start,stop=data["phases"][0]["startUs"]/1e6,data["phases"][-1]["endUs"]/1e6
    events=list(lines(folder/"gateway-events.jsonl.gz"))
    print("estimated overlap s (late, early)",intervals(events,1 if name=="old" else 3,start,stop))
    print("no upstream",[(round(e["ts"]-start,3),e.get("status")) for e in events
                        if start<=e["ts"]<=stop and e["event"]=="no upstreams available"][:30])
    raw=[r for p in data["phases"] for r in p["raw"]]
    print("failures by kind/status/instance/error",Counter((r["kind"],r["http"],r["instance"],r["error"])
          for r in raw if r["result"] not in ("ok","issued")))
    print("unknown write outcomes", sum(r["unknown"] for r in raw))
    ok=sorted(r["endUs"] for r in raw if r["result"] in ("ok","issued"))
    if len(ok)>1:
        print("largest effective completion gap s",round(max(b-a for a,b in zip(ok,ok[1:]))/1e6,3))
    sample={r["trace"]:r for r in raw if r.get("trace") and r["kind"]=="assistant"}
    matched=[v for v in lines(folder/"guide.jsonl.gz") if v["id"] in sample]
    print("matched assistant turns",len(matched),"/",len(sample),Counter(x["status"] for x in matched))
    print("non-ok child reads",Counter((r["route"],r["status"],r.get("attempt"))
          for v in matched for r in v.get("reads",[]) if r["status"]!="ok"))
    print("recovered with retry",sum(v.get("retries",0)>0 and v["status"]=="ok" for v in matched))
    for p in data["phases"]:
        phase=p["workers"]
        samples=[t for t in p["resources"] if "nodes" in t]
        if samples:
            print("workers", phase, "mysql active, active/max, pool wait/max, row lock counts, ms",
                  max(t["Threads_running"] for t in samples),
                  max(n["sqlActive"] for t in samples for n in t["nodes"].values()),
                  max(n["sqlWaiting"] for t in samples for n in t["nodes"].values()),
                  *[samples[-1][k]-samples[0][k] for k in ("Innodb_row_lock_waits","Innodb_row_lock_time")])
    # Correlate slow periods without attributing all guest activity to this app.
    bins=group((s for s in data["hostSamples"] if "cpuTicks" in s and start<=s["at"]/1e6<stop),
               lambda s:int((s["at"]/1e6-start)//10))
    for i,points in bins.items():
        a,b=points[0],points[-1]
        if a==b:
            continue
        nearby=[r for r in raw if a["at"]<=r["endUs"]<=b["at"]]
        delta={k:b["cpuTicks"][k]-v for k,v in a["cpuTicks"].items()}
        if max((r["ms"] for r in nearby),default=0)>5000 and sum(delta.values()):
            print("slow interval",i*10,"s, steal share",round(delta["steal"]/sum(delta.values()),3),
                  "effective cores",round((b["cpu"]["usage_usec"]-a["cpu"]["usage_usec"])/(b["at"]-a["at"]),3),
                  "responses",len(nearby),"over5s",sum(r["ms"]>5000 for r in nearby))


if __name__=="__main__":
    for name in sys.argv[1:]:
        analyze(name)
