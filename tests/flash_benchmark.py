"""Experiment C. Cross-instance HTTP bursts through the local proxy; raw rows contain no identities."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import subprocess
import time
from urllib.request import Request, urlopen

from market_lab import Lab, burst, buy_path, claim, check, reconcile
from common import db, login

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    file = Path(path)
    return file.read_text().strip() if file.is_file() else None


def fingerprint():
    paths = [*sorted(ROOT.glob('src/main/java/**/*.java')), *sorted(ROOT.glob('src/main/resources/**/*')),
             ROOT / 'pom.xml', ROOT / 'tests/market_lab.py', ROOT / 'tests/http_sample.py', Path(__file__).resolve()]
    version = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    # The runtime under .run is ignored by Git. Check tracked paths from the source checkout.
    checkout = Path(subprocess.check_output(['git','rev-parse','--show-toplevel'],cwd=ROOT,text=True).strip())
    digest = hashlib.sha256()
    for path in paths:
        if path.is_file():
            digest.update(str(path.relative_to(ROOT)).encode())
            digest.update(path.read_bytes())
    return {'checkout': version, 'sourcesSha256': digest.hexdigest(),
            'gitTrackedSourcesDirty': bool(subprocess.call(['git', 'diff', '--quiet', 'HEAD', '--',
                                        'src/main', 'pom.xml', 'tests/market_lab.py', 'tests/flash_benchmark.py'], cwd=checkout))}


def machine():
    cpu = next((line.partition(':')[2].strip() for line in (read('/proc/cpuinfo') or '').splitlines()
                if line.startswith('model name')), platform.processor())
    return dict(platform=platform.platform(), cpu=cpu, logicalCores=os.cpu_count(),
                affinity=len(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else None,
                cpuQuota=read('/sys/fs/cgroup/cpu.max'), memoryLimitBytes=read('/sys/fs/cgroup/memory.max'),
                mysql=db('SELECT VERSION()'), python=platform.python_version())


def snapshot(token):
    """Two point measurements. Values are neither per-request attribution nor true instantaneous peaks."""
    resources = {}
    for port in (18740, 18744):
        req = Request(f'http://127.0.0.1:{port}/actuator/prometheus',
                      headers={'Authorization': 'Bearer ' + token})
        with urlopen(req, timeout=10) as r:
            data = r.read().decode().splitlines()
        gauges = {}
        for name in ('process_cpu_usage', 'process_cpu_time_ns_total', 'process_cpu_time_seconds_total',
                     'hikaricp_connections_active', 'jvm_memory_used_bytes', 'jvm_threads_live_threads'):
            values = [float(line.rsplit(maxsplit=1)[1]) for line in data if re.match('^' + name + r'(?:\{| )', line)]
            if values:
                gauges[name] = sum(values)
        resources[str(port)] = gauges
    cpu = read('/sys/fs/cgroup/cpu.stat')
    if cpu:
        resources['cgroupCpuUs'] = int(dict(line.split() for line in cpu.splitlines())['usage_usec'])
    resources['cgroupMemoryBytes'] = read('/sys/fs/cgroup/memory.current')
    resources['clientCpuSeconds'] = time.process_time()
    return resources


def percentile(values, q):
    return sorted(values)[math.ceil(len(values) * q) - 1]


def settle(campaign):
    # Exclude Kafka drain time from HTTP latency and avoid systematically loading the next variant.
    deadline = time.monotonic() + 30
    while True:
        pending = int(db(f"""
            SELECT COUNT(*) FROM sale_events e JOIN orders o ON e.order_id=o.id
            WHERE o.campaign_id={campaign} AND e.status<>'DONE'
        """))
        if not pending or time.monotonic() >= deadline:
            return pending
        time.sleep(.25)


def trial(lab, token, n, direct, warmup, index):
    c = lab.campaign(stock=10, direct=direct)
    calls = [(token, claim(c)) for token in lab.users[:n]]
    before = snapshot(token)
    rows, duration = burst(buy_path(c), calls, via_proxy=True, phase='warm' if warmup else f'trial-{index}')
    after = snapshot(token)
    state = reconcile(c['id'])
    timings = [r['ms'] for r in rows]
    results = Counter(r['result'] for r in rows)
    item = dict(mode='DIRECT' if direct else 'GUARDED', warmup=warmup, repeat=index, concurrency=n,
                campaignId=c['id'], elapsedSeconds=round(duration, 6), requestsPerSec=round(n/duration, 2),
                ordersPerSec=round(results['issued']/duration, 2),
                orderSuccessRate=results['issued']/n, results=results, mysql=state,
                instances=Counter(str(r['instance']) for r in rows),
                latencyMs={f'p{p}': percentile(timings, p/100) for p in (50, 95, 99)},
                before=before, after=after, unconsumedAfterDrain=settle(c['id']), raw=rows)
    print(json.dumps({k:v for k,v in item.items() if k not in ('raw','before','after')}), flush=True)
    return item


def experiment(args):
    token = login('platform')
    assert db('SELECT COUNT(*) FROM lab_switches') == '0', 'finish any fault experiment first'
    report = {
        'version': fingerprint(), 'machine': machine(),
        'startedUtc': datetime.now(timezone.utc).isoformat(), 'repetitions': args.repeat,
        'warmup': 'one unmeasured-in-summary campaign of 30 clients per mode',
        'workload': 'single synchronized burst; 10 units per fresh campaign; 1 per registered buyer, no retries; '
                    'HTTP 127.0.0.1:18749, app ports 18740/18744; alternate DIRECT/GUARDED order by repetition',
        'trials': []
    }
    target = ROOT / 'evidence/performance/c.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    levels = [100, 200] if args.extended else [100]
    with Lab(max(levels)) as lab:
        db(f"""
            INSERT INTO members(org_id,consumer_id,joined_at)
            SELECT {lab.org},id,'2026-06-09 08:00:00' FROM accounts
            WHERE LEFT(username,{len(lab.tag)+1})='{lab.tag}_' AND role='USER'
        """)
        report['fixture'] = {'consumers': len(lab.users), 'preexistingMembers': len(lab.users),
                             'stock': 10, 'initialTotalOrders': int(db('SELECT COUNT(*) FROM orders'))}
        plan = [(30, True, 0), (30, False, 0)]
        plan += [(n, direct, r) for n in levels for r in range(1, args.repeat+1)
                 for direct in ([True,False] if r % 2 else [False,True])]
        for n, direct, repeat in plan:
            run = trial(lab, token, n, direct, repeat == 0, repeat)
            report['trials'].append(run)
            target.write_text(json.dumps(report, ensure_ascii=False, separators=(',',':')) + '\n')
            # Preserve raw evidence before failing any assertion. A rejection is not a transport success.
            assert set(run['instances']) == {'18740','18744'}
            assert run['results'] == {'issued': 10, 'sold_out': n-10}, run['results']
            check(run['mysql'], 10, 10, 10)
            assert not run['unconsumedAfterDrain'], 'outbox not settled'
    print('PASS all campaign snapshots reconciled', target)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repeat', default=3, type=int, choices=range(1, 6))
    parser.add_argument('--extended', action='store_true', help='also run with 200 concurrent buyers')
    experiment(parser.parse_args())
