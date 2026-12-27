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
