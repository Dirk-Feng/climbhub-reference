"""Offline cross-check and statistics. Read only archived records. No running services required."""
from collections import Counter, defaultdict
from math import ceil
from pathlib import Path
from statistics import median
import gzip
import json
import sys

ROOT = Path(__file__).resolve().parent


def read(path):
    with gzip.open(path, "rt") as file:
        return json.load(file)


def lines(path):
    with (gzip.open(path, "rt") if path.suffix == ".gz" else path.open()) as file:
        yield from map(json.loads, file)


def latency(rows):
    ms = sorted(r["ms"] for r in rows)
    return [ms[ceil(len(rows)*q/100)-1] for q in (50, 95, 99, 100)] + [
        sum(v > limit for v in ms) for limit in (2000, 5000, 10000, 20000)]


def group(records, key):
    groups = defaultdict(list)
    for row in records:
        groups[key(row)].append(row)
    return groups


def host(data, start, stop):
    samples = [r for r in data["hostSamples"] if start <= r["at"] <= stop]
    if len(samples) < 2:
        return
    a, b = samples[0], samples[-1]
    interval = b["at"] - a["at"]
    used = {key:v-a["cpu"][key] for key,v in b["cpu"].items()}
    print("cgroup CPU equivalents", round(used["usage_usec"]/interval, 3),
          "throttled periods", used["nr_throttled"], "/", used["nr_periods"],
          "throttle counter seconds", round(used["throttled_usec"]/1e6, 3),
          "max sample gap s", round(max(y["at"]-x["at"] for x,y in zip(samples,samples[1:]))/1e6, 3))
    if "cpuTicks" in a and "cpuTicks" in b:
        delta = {k:v-a["cpuTicks"][k] for k,v in b["cpuTicks"].items()}
        print("guest /proc/stat fields", delta, "steal share", round(delta["steal"]/sum(delta.values()),4))
    print("main-process CPU equivalents", {name:round((v[0]-a["process"][name][0]) /
          data["procUnits"]["hz"]*1e6/interval,3) for name,v in b["process"].items() if name in a["process"]})


def metrics(points):
    valid = [p for p in points if "nodes" in p]
    if not valid:
        return
    print("probe count / gaps", len(valid), len(points)-len(valid))
    start, end = valid[0],valid[-1]
    def diff(k):
        return end.get(k,0)-start.get(k,0)
    print("mysql delta", {k:diff(k) for k in ("Innodb_row_lock_waits","Innodb_row_lock_time","Innodb_deadlocks","Slow_queries") if k in start})
    print("max", {k:max(p.get(k,0) for p in valid) for k in ("Threads_running","backlog","Innodb_row_lock_current_waits")})
    for port in sorted(end["nodes"]):
        nodes = [p["nodes"][port] for p in valid]
        def d(k):
            return nodes[-1].get(k,0)-nodes[0].get(k,0)
        print(port, "peak", {k:round(max(n[k] for n in nodes if k in n),3) for k in (
             "sqlActive","sqlWaiting","tomcat_threads_busy_threads","jvm_threads_live_threads",
             "heapBytes","threads_blocked","climb_guide_active","hikaricp_connections_acquire_seconds_max")
             if any(k in n for n in nodes)})
        print("delta", {k:round(d(k),4) for k in ("jvm_gc_pause_seconds_count","jvm_gc_pause_seconds_sum",
              "hikaricp_connections_timeout_total","cacheHits","cacheMisses","cacheBypass","eventsErrors")
              if k in nodes[0]}, "mean acquisition ms", round(d("hikaricp_connections_acquire_seconds_sum")*1000 /
              d("hikaricp_connections_acquire_seconds_count"),3) if d("hikaricp_connections_acquire_seconds_count") else None)


def mixed(path, old=False):
    data=read(path)
    raw=[]
    seconds=0
    points=[]
    print("\n",path.parent.name, path.name, data["meta"].get("version"))
    for p in data["phases"]:
        rows=p["raw"]
        assert len(rows)==p["requests"]
        if old:
            rows=[dict(kind=k,result="ok" if code=="200" else code,ms=ms) for k,code,_,ms in rows]
        else:
            assert Counter(str(r["http"]) for r in rows)==p["wire"]
            assert Counter(r["kind"]+"-"+("200" if r["result"] in ("ok","issued") else r["result"])
                           for r in rows)==p["outcomes"]
            assert all(r["endUs"]>=r["startUs"] and r["retries"]==0 for r in rows)
        raw.extend(rows)
        seconds+=p["seconds"]
        points.extend(p["resources"])
        print("phase",p["workers"],"n",len(rows),"seconds",p["seconds"],"qps",round(len(rows)/p["seconds"],3),
              "p50/p95/p99/max, >2/5/10/20 s",*latency(rows),dict(Counter(r["result"] for r in rows)))
    def ok(r):
        return r["result"] in ("ok","issued")
    print("kind good n qps good/s p50 p95 p99 max >2s >5s >10s >20s")
    for name, rows in [("ALL",raw),*sorted(group(raw,lambda r:r["kind"]).items())]:
        good=sum(map(ok,rows))
        print(name,good,len(rows),round(len(rows)/seconds,4),round(good/seconds,4),*latency(rows))
    print("seconds",round(seconds,3),"results",dict(Counter(r["result"] for r in raw)))
    print("ledger", {k:data[k] for k in ("orders","cards","visits","receipts","daily") if k in data})
    if "final" in data:
        points.append(data["final"])
    metrics(points)
    if old:
        events=list(lines(ROOT.parent/"v1.1/logs/soak-gateway.jsonl"))
        errors=[r for r in events if r.get("status")==503]
        print("old 503", Counter(r["path"] for r in errors), Counter(r["msg"] for r in errors))
        times=[r["ts"] for r in errors if r["path"]!="/api/chat"]
        print("shop error completion span s",round(max(times)-min(times),4))
        return
    start, stop=data["phases"][0]["startUs"], data["phases"][-1]["endUs"]
    host(data,start,stop)
    assert len({r["client"] for r in raw})==len(raw)
    events=[r for r in lines(path.parent/"gateway-events.jsonl.gz") if start<=r["ts"]*1e6<=stop]
    print("gateway events",Counter(r["event"] for r in events),"wire",Counter(r["http"] for r in raw))
    for key in ("pay","verify","assistant"):
        slow=max((r for r in raw if r["kind"]==key),key=lambda r:r["ms"],default={})
        print("slowest",key,slow.get("client"),slow.get("ms"),slow.get("timings"))
    if "orders" in data:
        n=data["orders"]
        print("ledger agreement", n==sum(r["kind"]=="pay" and ok(r) for r in raw)
              and data["cards"]==[n,n] and data["receipts"]==[2*n,2*n] and data["daily"]==[n,60*n]
              and data["visits"]==[sum(r["kind"]=="verify" and ok(r) for r in raw)]*3)


def campaign(path):
    records=list(lines(path))
    print(path.name,"all groups",len(records),"errors",Counter(e for r in records for e in r["failures"]))
    trials=[r for r in records if r["repeat"]]
    print("business results",Counter((x["kind"],x["result"]) for r in trials for x in r.get("raw",[])))
    for key,runs in group(trials,lambda r:(r["case"],r["flashWorkers"],r["mode"])).items():
        rows=[x for r in runs for x in r.get("raw",[])]
        if not rows:
            print(key,"no responses")
            continue
        print(key,len(runs),"median QPS/flash TPS",
              *[median(vals) if (vals:=[r[k] for r in runs if k in r]) else None for k in ("qps","flashTps")],
              *latency(rows),Counter(r["result"] for r in rows),"lock ms",
              [r.get("lockDelta",{}).get("Innodb_row_lock_time") for r in runs])


if __name__=="__main__":
    selected=sys.argv[1:]
    if not selected or "v1.1" in selected:
        mixed(ROOT.parent/"v1.1/performance/soak.json.gz",True)
    for path in sorted(ROOT.glob("*/*.gz")):
        if selected and path.parent.name not in selected:
            continue
        if path.name in ("soak.json.gz","levels.json.gz"):
            mixed(path)
        if path.name.startswith("contention-") and path.name.endswith(".jsonl.gz"):
            campaign(path)
