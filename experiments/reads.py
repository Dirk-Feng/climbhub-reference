"""Experiment B and event dashboard fan-out. Compare identical JSON through the same proxy."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import hashlib
import json
import time
import redis
from bench import db,metadata,run,save
from common import login
from market_lab import request
from nodes import diff,ensure_lab,fetch,instances,metrics,restart

def profile(operator,kind,path,expected,count,workers,prepare=None,port=18749):
    before=metrics(operator)
    def read(_):
        if prepare:
            prepare()
        node,status,data=request(port,path,operator if path.startswith('/platform') else '')
        assert status==200 and expected==data
        return node
    stats,nodes=run(read,count,workers)
    counters=diff(before,metrics(operator))
    result=dict(kind=kind,stats=stats,nodes=Counter(nodes),counters=counters)
    print(kind,stats['p50'],stats['p95'],stats['qps'],counters['venueQueries'],flush=True)
    assert stats['success']==1,stats
    if port==18749:
        assert set(nodes)==set(instances)
    return result

def cache_benchmark(operator):
    path='/public/shops/1'
    cache=redis.Redis(host='127.0.0.1',port=18745,socket_timeout=2)
    version=db('SELECT schedule_version FROM shops WHERE id=1')
    key=f'chref:demo:plan:v1:1:{version}'
    expected=fetch(path)
    assert expected['id']==1 and expected['walls']
    digest=hashlib.sha256(json.dumps(expected,sort_keys=True).encode()).hexdigest()
    data=dict(meta=metadata(),path=path,cacheKey=key,sha256Body=digest,
              scale=db('SELECT COUNT(*),SUM(published) FROM shops').split(),
              warmup='24 detail + 8 board per mode, cold DEL counted in each sample',trials=[])
    def warm():
        for _ in range(24):
            assert fetch(path)==expected
    try:
        for port in instances:
            restart(port,False)
        time.sleep(3)
        warm()
        for _ in range(3):
            trial=profile(operator,'off',path,expected,96,8)
            assert trial['counters']['venueQueries']==288
            data['trials'].append(trial)
    finally:
        for port in instances:
            restart(port,True)
    time.sleep(3)
    warm()
    for _ in range(3):
        cold=profile(operator,'cold',path,expected,18,1,lambda:cache.delete(key))
        assert cold['counters']['cacheMisses']==18 and cold['counters']['venueQueries']==54
        data['trials'].append(cold)
        for mode,port in [('hot',18749),('one-node-direct',18740)]:
            hot=profile(operator,mode,path,expected,96,8,port=port)
            assert hot['counters']['cacheHits']==96 and hot['counters']['venueQueries']==0
            data['trials'].append(hot)
        assert cache.pexpire(key,5)
        time.sleep(.02)
        expiry=profile(operator,'expiry',path,expected,96,16)
        assert expiry['counters']['cacheMisses']>=1 and expiry['counters']['venueQueries']>=3
        data['trials'].append(expiry)
    assert fetch(path)==expected
    save('b.json',data)

def dashboard(operator):
    base='/platform/events'
    expected=fetch(base,operator)
    assert expected['pending']==expected['sent']==expected['failed']==0
    data=dict(meta=metadata(),records=expected['delivered'],returned=len(expected['events']),
              preheat='8 each, rotate trial order, compare every field',trials=[])
    modes=['serial','pool','virtual']
    def with_sample(mode,workers):
        ending=Event()
        points=[]
        def sampler():
            while not ending.is_set():
                points.append({port:[m['sqlActive'],m['sqlWaiting']] for port,m in metrics(operator).items()})
                ending.wait(.08)
        with ThreadPoolExecutor(1) as pool:
            job=pool.submit(sampler)
            try:
                result=profile(operator,'mode='+mode,base+'?mode='+mode,expected,72,workers)
            finally:
                ending.set()
            job.result()
        result['activeAndWaitingByNode']=points
        return result
    for mode in modes:
        for _ in range(8):
            assert expected==fetch(base+'?mode='+mode,operator)
    for legacy in ['false','true']:
        assert expected==fetch(base+'?parallel='+legacy,operator)
    for workers in (1,6):
        for i in range(3):
            for mode in modes[i:]+modes[:i]:
                data['trials'].append(with_sample(mode,workers))
    save('juc.json',data)

if __name__=='__main__':
    ensure_lab()
    operator=login('platform')
    cache_benchmark(operator)
    dashboard(operator)
