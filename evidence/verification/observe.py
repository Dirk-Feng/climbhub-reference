"""Run from the reference root after CAPTURE=1 E2E and before restarting the Java processes."""
import json
from pathlib import Path
import re
import sys
from urllib.request import build_opener,ProxyHandler,Request
sys.path.insert(0,str(Path.cwd()/'tests'))
from common import api,db,login

assert __debug__
http=build_opener(ProxyHandler({}))
token=login('platform')
out={'nodes':{},'linkedOrders':[]}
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
    browser=json.loads(Path('evidence/screens/browser.json').read_text())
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
finally:
    api('/logout',{},token)
Path('evidence/verification/observed.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
print('PASS two local Prometheus exports and browser → audit → sale_events → receipts, including lost response')

# Only allowlisted fields. The actor's id, grant, session and the question never leave the lab.
def logs(name):
    with Path('.run',name+'.log').open() as source:
        for line in source:
            try:
                yield json.loads(line)
            except ValueError:
                continue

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
for turn in logs('assistant'):
    if turn.get('status')!='ok' or 'id' not in turn:
        continue
    reads=[{k:r[k] for k in ('traceId','parentTrace','status','instance')}
           for r in java if r.get('parentTrace')==turn['id']]
    origin=[r for r in java if r.get('traceId')==turn['id'] and r['message']=='http']
    if reads and origin:
        traces['guide']=dict(trace=turn['id'],httpCalls=turn['httpCalls'],reads=reads,
                             entry=origin[0]['instance'],route=origin[0]['route'])
        break
assert traces['guide']['reads']
traces['purchase']=out['linkedOrders'][0]
Path('evidence/verification/traces.json').write_text(json.dumps(traces,indent=2,ensure_ascii=False)+'\n')
print('PASS trace correlation across Java, Python, HTTP, redemption, reversal and asynchronous receipts')
