"""Mixed, paced closed-loop workload. No remote destination or non-demo accounts."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
import argparse
import json
import math
import os
import threading
import time

from bench import connect, db, metadata, save, wait
from common import login
from market_lab import Lab, key, request
from nodes import ensure_lab, gateway
from telemetry import micros, sample, Watch

def summary(rows):
    values=sorted(r['ms'] for r in rows)
    return dict(count=len(values), maximum=values[-1], **{
        'p'+str(q):values[math.ceil(len(values)*q/100)-1] for q in (50,95,99)},
        aboveMs={str(t):sum(ms>t for ms in values) for t in (2000,5000,10000,20000)})


def phase(lab,operator,name,workers,seconds):
    output=[]
    points=[]
    start_us=micros()
    started=time.monotonic()
    end=started+seconds
    done=threading.Event()

    def monitor():
        while not done.is_set():
            try:
                points.append(dict(elapsed=round(time.monotonic()-started,2), **sample(operator)))
            except Exception as exc:
                points.append(dict(at=micros(),probeError=type(exc).__name__))
            done.wait(10)

    def worker(i):
        buyer=lab.users[i]
        product=lab.product
        pending=None
        turn=i*3
        while time.monotonic()<end:
            slot=turn%20
            turn+=1
            if pending is not None:
                kind,path,actor,body='verify',lab.merchant+'/verify',lab.shopper,dict(cardId=pending,requestId=key())
                pending=None
            elif slot==0:
                kind,path,actor,body='pay','/pay',buyer,dict(productId=product['id'],price=product['price'],
                    revision=product['revision'],requestId=key())
            elif slot==2:
                kind,path,actor,body='members',lab.merchant+'/members?q=&size=10',lab.shopper,None
            elif slot==3:
                kind,path,actor,body='board','/platform/events?size=10&kind=NOTICE&status=DONE',operator,None
            elif slot==4:
                kind,path,actor,body='assistant','/chat','',dict(message='杭州明天下午抱石，预算100元')
            elif slot<12:
                kind,path,actor,body='list','/public/shops?size=5','',None
            else:
                kind,path,actor,body='detail','/public/shops/1','',None
            row=dict(worker=i)
            try:
                _,status,data=request(gateway,path,actor,body,record=row,kind=kind,phase=name,workers=workers)
                if status==200 and kind=='pay':
                    pending=data['card']['id']
            except (ValueError,KeyError,OSError,TypeError,HTTPException):
                # Transport and protocol failures already carry the wire status and uncertainty flag.
                pass
            output.append(row)
            time.sleep(.2)

    with ThreadPoolExecutor(workers+1) as pool:
        watch=pool.submit(monitor)
        try:
            list(pool.map(worker,range(workers)))
        finally:
            done.set()
        watch.result()
    duration=time.monotonic()-started
    def status(r):
        return '200' if r['result'] in ('ok','issued') else r['result']
    ok=[r for r in output if status(r)=='200']
    result=dict(phase=name,workers=workers,startUs=start_us,endUs=micros(),seconds=round(duration,3),requests=len(output),
                httpPerSecond=round(len(output)/duration,2),okPerSecond=round(len(ok)/duration,2),
                orderTps=round(sum(r['kind']=='pay' for r in ok)/duration,3),
                outcomes=Counter(r['kind']+'-'+status(r) for r in output),
                wire=Counter(str(r['http']) for r in output), **summary(output))
    print(result,flush=True)
    grouped={k:summary([r for r in output if r['kind']==k]) for k in sorted({r['kind'] for r in output})}
    return dict(**result,routes=grouped,resources=points,raw=output)


def main():
    ensure_lab()
    duration=int(os.getenv('CLIMB_SOAK_SECONDS','900'))
    assert 60<=duration<=1800
    parser=argparse.ArgumentParser()
    parser.add_argument('--levels',action='store_true')
    levels=parser.parse_args().levels
    filename='levels.json' if levels else 'soak.json'
    steps=[('warm',1,45),('ramp',4,60),('eight',8,60),('twelve',12,60),
           ('sixteen',16,60),('recovery',2,45)] if levels else [
           ('warm',1,.05*duration),('ramp',4,.1*duration),('steady',8,.8*duration),('recovery',2,.05*duration)]
    operator=login('platform')
    data=dict(meta=metadata(),thinkMs=200,phases=[],steps=steps,schema=2)
    with Watch(data), Lab(max(n for _,n,_ in steps)) as lab:
        db(f"""UPDATE sessions s JOIN accounts a ON a.id=s.account_id
               SET s.expires_at=UTC_TIMESTAMP()+INTERVAL 40 MINUTE
               WHERE LEFT(a.username,{len(lab.tag)+1})='{lab.tag}_'""")
        for name,n,seconds in steps:
            if 'saturatedAt' in data and name!='recovery':
                continue
            result=phase(lab,operator,name,n,seconds)
            data['phases'].append(result)
            if levels and name!='recovery' and (result['okPerSecond'] < .98*result['httpPerSecond']
                    or result['p95']>3000 or any(r.get('sqlWaiting',0)>=4
                    for point in result['resources'] for r in point.get('nodes',{}).values())):
                data['saturatedAt']=n
            save(filename,data)
        start=time.monotonic()
        wait(lambda:db("SELECT COUNT(*) FROM sale_events WHERE status<>'DONE'")=='0',75)
        data['drainIncludingProbeMs']=round((time.monotonic()-start)*1000,2)
        total=int(db(f'SELECT COUNT(*) FROM orders WHERE shop_id={lab.shop}'))
        data['orders']=total
        data['final']=sample(operator)
        with connect() as conn,conn.cursor() as c:
            for key_name,sql in {
                'cards':'SELECT COUNT(*),COUNT(DISTINCT o.id) FROM cards c JOIN orders o ON o.id=c.order_id WHERE o.shop_id=%s',
                'visits':'SELECT COUNT(*),COUNT(DISTINCT request_id),COUNT(DISTINCT card_id) FROM visits WHERE shop_id=%s',
                'receipts':'SELECT COUNT(*),COUNT(r.event_id) FROM sale_events e JOIN orders o ON o.id=e.order_id LEFT JOIN event_receipts r ON r.event_id=e.id WHERE o.shop_id=%s',
                'daily':'SELECT COALESCE(SUM(n),0),COALESCE(SUM(amount),0) FROM daily_sales WHERE shop_id=%s',
            }.items():
                c.execute(sql,(lab.shop,))
                data[key_name]=list(map(int,c.fetchone()))
    save(filename,data)
    assert total==sum(p['outcomes']['pay-200'] for p in data['phases'])
    assert data['cards']==[total,total] and data['receipts']==[2*total,2*total]
    assert data['daily']==[total,60*total]
    assert data['visits']==[sum(p['outcomes']['verify-200'] for p in data['phases'])]*3
    print('PASS sales, cards, visits, receipts, projection',total)
    assert all(k.endswith('-200') for p in data['phases'] for k in p['outcomes'])


if __name__=='__main__':
    main()
