"""Run from the reference root after CAPTURE=1 E2E and before restarting the Java processes."""
import json
import os
from pathlib import Path
import re
import sys
from urllib.request import build_opener,ProxyHandler,Request
sys.path.insert(0,str(Path.cwd()/'tests'))
from common import api,db,login

assert __debug__
http=build_opener(ProxyHandler({}))

# Never consume a capture left in the checkout or in a previous run.
folder=Path(os.environ['CH_ACCEPTANCE_DIR'])
assert folder.name == os.environ['CH_RUN_ID']
target=folder/'evidence/verification'
target.mkdir(parents=True,exist_ok=True)


def metrics():
    token=login('platform')
    out={'nodes':{}}
    try:
        for port in (18740,18744):
            req=Request(f'http://127.0.0.1:{port}/actuator/prometheus',headers={'Authorization':'Bearer '+token})
            with http.open(req,timeout=10) as response:
                lines=response.read().decode().splitlines()
            # Only low-cardinality metric labels. Never archive contents of a request.
            keep=re.compile(r'^(climb_|climbhub_|hikaricp_connections_(active|idle)|http_server_requests_seconds_(sum|count)|kafka_consumer_fetch_manager_records_lag_max)')
            out['nodes'][port]=[s for s in lines if keep.match(s)]
            assert any(s.startswith('http_server_requests_seconds_count') for s in out['nodes'][port])
            assert any(s.startswith('hikaricp_connections_active') for s in out['nodes'][port])
    finally:
        api('/logout',{},token)
    return out


def purchase():
    out={'linkedOrders':[]}
    browser=json.loads((folder/'evidence/screens/browser.json').read_text())
    assert browser['runId']==folder.name and browser['passed'] is True
    for field in ('order','flashOrder','recoveredOrder'):
        order=int(browser['newBusiness'][field])
        rows=db(f"""SELECT e.trace_id,e.id,e.kind,e.status,r.instance,a.id FROM sale_events e
            JOIN event_receipts r ON r.event_id=e.id JOIN audit a ON a.trace_id=e.trace_id AND a.action='MOCK_PAY'
            WHERE e.order_id={order} ORDER BY e.id""").splitlines()
        assert len(rows)==2
        trace=rows[0].split()[0]
        # Browser intentionally drops the last response. Even then the durable traces survive.
        hits=[r for r in browser['requests'] if r.get('trace')==trace]
        if field!='recoveredOrder':
            assert len(hits)==1
        out['linkedOrders'].append({'order':order,'trace':trace,'http':hits,
            'events':[dict(zip(('trace','event','kind','status','instance','audit'),s.split())) for s in rows]})
    return out


# Only allowlisted fields. The actor's id, grant, session and the question never leave the lab.
def logs(name):
    with Path('.run',name+'.log').open() as source:
        for line in source:
            try:
                yield json.loads(line)
            except ValueError:
                continue


def cross_store():
    audit=db("""SELECT v.id,v.shop_id,v.card_id,a.trace_id,b.trace_id
        FROM visits v JOIN reversals r ON r.visit_id=v.id JOIN cards c ON c.id=v.card_id
        JOIN orders o ON o.id=c.order_id JOIN audit a ON a.action='VERIFY'
           AND a.detail LIKE CONCAT('% visit=',v.id)
        JOIN audit b ON b.action='REVERSE' AND b.detail LIKE CONCAT('% visit=',v.id)
        WHERE o.shop_id<>v.shop_id ORDER BY v.id DESC LIMIT 1""")
    if not audit:
        # A cross-store card may have been consumed at the issuing shop first.
        audit=db("""SELECT v.id,v.shop_id,v.card_id,a.trace_id,b.trace_id
            FROM visits v JOIN reversals r ON r.visit_id=v.id JOIN audit a ON a.action='VERIFY'
               AND a.detail LIKE CONCAT('% visit=',v.id)
            JOIN audit b ON b.action='REVERSE' AND b.detail LIKE CONCAT('% visit=',v.id)
            WHERE EXISTS(SELECT 1 FROM visits w WHERE w.card_id=v.card_id AND w.shop_id<>v.shop_id)
            ORDER BY v.id DESC LIMIT 1""")
    visit,shop,card,verify,reverse=audit.split()
    other=db(f"SELECT shop_id FROM visits WHERE card_id={int(card)} AND shop_id<>{int(shop)} LIMIT 1")
    java=[row for node in ('backend','backend2') for row in logs(node)]
    traces={'crossStore':dict(visit=visit,shop=shop,card=card,other=other,logs=[])}
    for event in java:
        if event.get('traceId') in (verify,reverse) and event['message']=='http':
            traces['crossStore']['logs'].append({k:event[k] for k in ('traceId','route','status','instance','ms')})
    assert len(traces['crossStore']['logs'])==2
    return traces


def guide():
    traces={}
    java=[row for node in ('backend','backend2') for row in logs(node)]
    for turn in logs('assistant'):
        if turn.get('status')!='ok' or 'id' not in turn:
            continue
        reads=[{k:r[k] for k in ('traceId','parentTrace','status','instance','readId','route','ms')}
               for r in java if r.get('parentTrace')==turn['id']]
        origin=[r for r in java if r.get('traceId')==turn['id'] and r['message']=='http']
        if reads and origin:
            assert turn.get('clockSource')=='bridge'
            assert all(row['route']!='public/clock' for row in turn['reads'])
            successful={(r['readId'],r['trace']) for r in turn['reads'] if r['status']=='ok'}
            assert successful and successful <= {(r['readId'],r['traceId']) for r in reads}
            traces['guide']=dict(trace=turn['id'],httpCalls=turn['httpCalls'],reads=reads,
                                 entry=origin[0]['instance'],route=origin[0]['route'])
            break
    assert traces['guide']['reads']
    return traces


checks={'metrics':metrics, 'guide-trace':guide, 'purchase-trace':purchase, 'cross-store-trace':cross_store}
for name in sys.argv[1:] or checks:
    result=checks[name]()
    (target/(name+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print('PASS',name,folder.name)
# Keep the original combined format available only for a complete observation.
if all((target/(name+'.json')).is_file() for name in checks):
    merged={}
    for name in checks:
        merged.update(json.loads((target/(name+'.json')).read_text()))
    observed={key:merged.pop(key) for key in ('nodes','linkedOrders')}
    merged['purchase']=observed['linkedOrders'][0]
    for name, data in [('observed',observed),('traces',merged)]:
        (target/(name+'.json')).write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n')
