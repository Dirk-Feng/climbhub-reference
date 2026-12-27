"""Shared, bounded driver. Only local ports of this checkout, no production configuration."""
import collections
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tests'))
from common import db
import pymysql

OUT=ROOT/'evidence/performance'
OUT.mkdir(exist_ok=True,parents=True)
def connect(schema='climbhub_reference'):
    assert schema in ('climbhub_reference','climbhub_reference_perf')
    return pymysql.connect(host='127.0.0.1',port=18743,user='reference_app',password='ref-local-only',
                           database=schema,autocommit=True,read_timeout=20,connect_timeout=3)

def read(path):
    f=Path('/sys/fs/cgroup')/path
    return f.read_text().strip() if f.is_file() else None

def metadata():
    revision=subprocess.run(['git','rev-parse','HEAD'],capture_output=True,text=True,cwd=ROOT)
    digest=hashlib.sha256()
    for glob in ['experiments/*.py','experiments/*.sql','src/main/**/*.java','src/main/**/*.properties',
                 'src/main/**/*.sql','pom.xml','tests/market_lab.py','tests/http_sample.py','demo','infra/Caddyfile','infra/Caddyfile.v11','compose.yaml']:
        for f in sorted(ROOT.glob(glob)):
            digest.update(f.read_bytes())
    return dict(version=revision.stdout.strip() or 'archive',sha256=digest.hexdigest(),platform=platform.platform(),
                python=platform.python_version(),at=datetime.now(timezone.utc).isoformat(),
                host_cpus=os.cpu_count(),cgroup_cpu=read('cpu.max'),cgroup_memory=read('memory.max'),
                java='2 x JDK21 '+('custom flags' if 'JAVA_TOOL_OPTIONS' in os.environ else '-XX:ActiveProcessorCount=2 -Xms256m -Xmx512m -XX:TieredStopAtLevel=1'),mysql=db('SELECT VERSION()'))

def usage():
    cpu=dict(line.split() for line in (read('cpu.stat') or '').splitlines())
    return dict(cgroup_usec=int(cpu.get('usage_usec',0)),memory_bytes=int(read('memory.current') or 0))

def run(fn,n,workers):
    assert 1<=workers<=32 and 1<=n<=1200
    def sample(i):
        start=time.perf_counter()
        try:
            result=fn(i)
            code='ok'
        except Exception as ex:
            result=None
            code=type(ex).__name__
        return round((time.perf_counter()-start)*1000,3),code,result
    before=usage()
    start=time.perf_counter()
    if workers==1:
        raw=list(map(sample,range(n)))
    else:
        with ThreadPoolExecutor(workers) as pool:
            raw=list(pool.map(sample,range(n)))
    duration=time.perf_counter()-start
    after=usage()
    lat=sorted(s[0] for s in raw)
    codes=collections.Counter(s[1] for s in raw)
    stats=dict(workers=workers,requests=n,seconds=round(duration,5),qps=round(n/duration,2),outcomes=codes,
               success=codes['ok']/n,ms=[s[0] for s in raw],usage=[before,after])
    for p in [50,95,99]:
        stats['p'+str(p)]=lat[math.ceil(n*p/100)-1]
    return stats,[s[2] for s in raw]

def save(name,data):
    (OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str)+'\n')

def wait(fetch,timeout=55):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        value=fetch()
        if value:
            return value
        time.sleep(.2)
    raise AssertionError('deadline '+str(fetch))
