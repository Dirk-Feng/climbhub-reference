"""Repeat one-key expiry on two JVMs. Run with identical fixed fixtures on each revision."""
from collections import Counter
from http.client import HTTPConnection
import re
import os
import hashlib
import json
from threading import Barrier
import time

import redis

from bench import ROOT, db, metadata
from common import login
from nodes import ensure_lab, fetch, restart, instances
from reads import profile


def contention(operator):
    """Two snapshots outside all timed requests. Process-wide counters require an idle demo."""
    sample = Counter()
    for port in instances:
        connection = HTTPConnection('127.0.0.1',port,timeout=10)
        try:
            connection.request('GET','/actuator/prometheus',headers={'Authorization':'Bearer '+operator})
            response = connection.getresponse()
            assert response.status == 200
            for line in response.read().decode().splitlines():
                if line.startswith('climb_cache_total{'):
                    outcome = re.search(r'outcome="(\w+)"',line).group(1)
                    sample[outcome] += int(float(line.split()[-1]))
                elif line.startswith(('climb_cache_wait_seconds_count{','climb_cache_wait_seconds_sum{')):
                    scope = re.search(r'scope="(\w+)"',line).group(1)
                    field = 'Waits' if '_count{' in line else 'WaitSeconds'
                    sample[scope+field] += float(line.split()[-1])
        finally:
            connection.close()
    return sample


def measure(mode):
    ensure_lab()
    operator = login("platform")
    path = "/public/shops/1"
    expected = fetch(path)
    version = db("SELECT schedule_version FROM shops WHERE id=1")
    key = f"chref:demo:plan:v1:1:{version}"
    cache = redis.Redis(host="127.0.0.1", port=18745, socket_timeout=2)
    data = dict(meta=metadata(), path=path, key=key, warmup=32, trials=[],
                bodySha256=hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest())
    for _ in range(32):
        assert fetch(path) == expected
    before = contention(operator)
    for i in range(9):
        # One synchronized burst per expiry. Include waiting at the client barrier on both revisions.
        assert cache.pexpire(key, 5)
        time.sleep(.02)
        assert not cache.exists(key)
        gate = Barrier(24, timeout=5)
        trial = profile(operator, "expiry", path, expected, 24, 24, gate.wait)
        assert trial["counters"]["venueQueries"] >= 3 and cache.exists(key)
        data["trials"].append(trial)
        time.sleep(.15)
    data['contention'] = contention(operator) - before
    data['mode']=mode
    output = ROOT / (".run/hotspot-"+mode+".json")
    output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    ensure_lab()
    for mode in ('distributed','local'):
        os.environ['CLIMB_CACHE_DISTRIBUTED']='true' if mode=='distributed' else 'false'
        for node in instances:
            restart(node)
        time.sleep(3)
        measure(mode)
    os.environ['CLIMB_CACHE_DISTRIBUTED']='true'
    for node in instances:
        restart(node)
