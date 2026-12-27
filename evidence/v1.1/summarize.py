"""Recalculate comparisons locally from the checked-in raw drivers. No network or database."""
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from math import ceil
import gzip
import json

ROOT=Path(__file__).resolve().parent


def load(name):
    file=ROOT/'performance'/(name+'.json')
    if file.is_file():
        return json.loads(file.read_text())
    with gzip.open(str(file)+'.gz','rt') as source:
        return json.load(source)


def pct(values,p):
    return sorted(values)[ceil(len(values)*p/100)-1]


def summarize(name,rows):
    lat=[ms for row in rows for ms in row['ms']]
    print(name,'n',len(lat),'p50/95/99',*[pct(lat,p) for p in [50,95,99]],
          'median req/s',median(row['qps'] for row in rows))


def grouped(data,key):
    groups=defaultdict(list)
    for row in data:
        groups[key(row)].append(row)
    return groups.items()


def db(name='a'):
    data=load(name)
    print(data['scale'])
    for name,pair in data['comparisons'].items():
        assert pair['equal']
        for side in ('before','after'):
            group=pair[side]
            summarize(name+' '+side,group['trials'])
            print('  handler calls',sum(group['handler_read_one_operation'].values()))


def cache():
    for mode in ('distributed','local'):
        raw=load('hotspot-'+mode)
        print(mode,raw['contention'])
        rows=raw['trials']
        summarize(mode,[r['stats'] for r in rows])
        print('  total schedule SQL',sum(r['counters']['venueQueries'] for r in rows))
    for kind,rows in grouped(load('b')['trials'],lambda r:r['kind']):
        summarize(kind,[r['stats'] for r in rows])
        print('  total schedule SQL',sum(r['counters']['venueQueries'] for r in rows))


def workers():
    for key,rows in grouped(load('juc')['trials'],lambda r:(r['stats']['workers'],r['kind'])):
        samples=[v for row in rows for point in row['activeAndWaitingByNode'] for v in point.values()]
        stats=[r['stats'] for r in rows]
        summarize(key,stats)
        cpu=sum(x['usage'][1]['cgroup_usec']-x['usage'][0]['cgroup_usec'] for x in stats)
        print('  sampled peak active/waiting per node',*[max(v[i] for v in samples) for i in (0,1)],
              'cgroup ms/req',round(cpu/1000/sum(x['requests'] for x in stats),2),
              'memory MiB',max(x['usage'][1]['memory_bytes'] for x in stats)//2**20)


def flash(name):
    print('flash',name)
    measured=[t for t in load(name)['trials'] if not t['warmup']]
    for key,rows in grouped(measured,lambda r:(r['concurrency'],r['mode'])):
        summarize(key,[dict(ms=[s['ms'] for s in r['raw']],qps=r['requestsPerSec']) for r in rows])
        print('  median TPS',median(r['ordersPerSec'] for r in rows),
              'results',sum((Counter(r['results']) for r in rows),Counter()))


def orders():
    flash('c')
    if any((ROOT/'performance').glob('flash-final.json*')):
        flash('flash-final')
    for key,rows in grouped(load('d')['trials'],lambda r:r['mode']):
        summarize(key,[r['stats'] for r in rows])
        print('  median drained events/s',median(r['eventsPerSecThroughDrain'] for r in rows),
              'pending after HTTP',[r['pendingAfterHTTP'] for r in rows])


def mixed():
    data=load('soak')
    total=0
    for p in data['phases']:
        total+=p['requests']
        print({k:v for k,v in p.items() if k not in ('resources','raw')})
        points=p['resources']
        start=points[0]
        end=points[-1]
        elapsed=end['elapsed']-start['elapsed']
        cores=(end['system']['cgroup_usec']-start['system']['cgroup_usec'])/1e6/elapsed if elapsed else None
        print('  cgroup cores',round(cores,2) if cores is not None else 'n/a',
              'max backlog',max(row['backlog'] for row in points))
        print('  node maxima',{key:max((n[key] for row in points for n in row['nodes'].values() if key in n),default=None)
              for key in ('sqlActive','sqlWaiting','jvm_memory_used_bytes','jvm_threads_live_threads')})
    print('total',total,'orders',data['orders'],'drain probe ms',data['drainIncludingProbeMs'])
    start=data['phases'][0]['resources'][0]
    end=data['final']
    print('lock waits / ms',*[end[k]-start[k] for k in ('Innodb_row_lock_waits','Innodb_row_lock_time')])
    print('GC count',sum(end['nodes'][node].get('jvm_gc_pause_seconds_count',0)-
                         n.get('jvm_gc_pause_seconds_count',0) for node,n in start['nodes'].items()))


if __name__=='__main__':
    for part in (db,lambda:db('event-search'),cache,workers,orders,mixed):
        part()
