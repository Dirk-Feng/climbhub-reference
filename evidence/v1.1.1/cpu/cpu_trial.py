from pathlib import Path
import time, os, sys, runpy, subprocess, json
from http.client import HTTPConnection
from collections import Counter
from math import ceil
d=runpy.run_path('demo')
assert os.getenv('CLIMB_INSTANCE')=='release111' and d['GATEWAY']=='http://127.0.0.1:28749'
allowed=os.sched_getaffinity(0)
def pin(cpus):
    assert cpus and cpus<=allowed
    for name in ('backend','backend2','gateway','assistant'):
        pid=d['owned'](name)
        assert pid and Path('/proc',str(pid),'cwd').resolve()==Path.cwd()
        subprocess.run(['taskset','-apc',','.join(map(str,sorted(cpus))),str(pid)],stdout=subprocess.DEVNULL,check=True)
    os.sched_setaffinity(0,cpus)
def sample():
    with open('/proc/stat') as f: cpu=list(map(int,f.readline().split()[1:9]))
    cg={k:int(v) for k,v in (r.split() for r in Path('/sys/fs/cgroup/cpu.stat').read_text().splitlines())}
    return dict(at=time.time_ns()//1000,cpu=cpu,cgroup=cg)
def reads(affinity):
    pin(affinity)
    time.sleep(1)
    begin=sample()
    end=time.monotonic()+20
    results=[]
    while time.monotonic()<end:
        for i,path in enumerate(('clock','shops?page=1&size=26','shops/1?summary=true')):
            conn=HTTPConnection('127.0.0.1',28749,timeout=2)
            t=time.monotonic_ns()
            try:
                conn.request('GET','/api/public/'+path)
                r=conn.getresponse()
                json.loads(r.read())
                code=r.status
            except Exception as e:code=type(e).__name__
            finally:conn.close()
            results.append([i,code,round((time.monotonic_ns()-t)/1e6,3)])
        time.sleep(.12)
    stop=sample()
    lat=sorted(r[2] for r in results)
    print(json.dumps(dict(cpus=sorted(affinity),start=begin,end=stop,count=len(results),p95=lat[ceil(.95*len(lat))-1],maximum=max(lat),ok=sum(r[1]==200 for r in results),raw=results)),flush=True)
if len(sys.argv)>1:
    pin(set(map(int,sys.argv[1].split(','))))
else:
    try:
        for subset in (allowed,{0,1},{0},{0,1},allowed,{0},{0},allowed,{0,1}):
            reads(subset)
    finally:
        pin(allowed)
