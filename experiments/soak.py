"""Mixed, paced closed-loop workload. No remote destination or non-demo accounts."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, HTTPException
import json
import math
import os
import threading
import time

from bench import connect, db, metadata, save, usage, wait
from common import login
from market_lab import Lab, key, request
from nodes import ensure_lab, gateway, instances, metrics


def sample(operator):
    row = dict(system=usage(), nodes=metrics(operator))
    for port in instances:
        conn = HTTPConnection('127.0.0.1',port,timeout=10)
        try:
            conn.request('GET','/actuator/prometheus',headers={'Authorization':'Bearer '+operator})
            r = conn.getresponse()
            assert r.status == 200
            for line in r.read().decode().splitlines():
                if line.startswith(('jvm_gc_pause_seconds_count{','jvm_memory_used_bytes{',
                                    'jvm_threads_live_threads{','process_cpu_usage{')):
                    name=line.split('{')[0]
                    row['nodes'][port][name]=row['nodes'][port].get(name,0)+float(line.split()[-1])
        finally:
            conn.close()
    with connect() as conn,conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM sale_events WHERE status<>'DONE'")
        row['backlog']=cur.fetchone()[0]
        cur.execute("SHOW GLOBAL STATUS WHERE Variable_name IN ('Innodb_row_lock_waits','Innodb_row_lock_time')")
        row.update({k:int(v) for k,v in cur.fetchall()})
    return row


def phase(lab,operator,name,workers,seconds):
    output=[]
    points=[]
    started=time.monotonic()
    end=started+seconds
    done=threading.Event()

    def monitor():
        while not done.is_set():
            points.append(dict(elapsed=round(time.monotonic()-started,2), **sample(operator)))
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
            t=time.monotonic()
            try:
                node,status,data=request(gateway,path,actor,body)
                if status==200 and kind=='pay':
                    pending=data['card']['id']
                if status==200 and kind=='assistant' and data['trace']['status']!='ok':
                    status='assistant-'+data['trace']['status']
                if status==200 and kind=='board' and data['partial']:
                    status='partial'
            except (ValueError,KeyError,OSError,TypeError,HTTPException) as exc:
                node,status=0,type(exc).__name__
            output.append([kind,str(status),node,round(1000*(time.monotonic()-t),3)])
            time.sleep(.2)

    with ThreadPoolExecutor(workers+1) as pool:
        watch=pool.submit(monitor)
        try:
            list(pool.map(worker,range(workers)))
        finally:
            done.set()
        watch.result()
    duration=time.monotonic()-started
    lat=sorted(r[-1] for r in output)
    ok=[r for r in output if r[1]=='200']
    result=dict(phase=name,workers=workers,seconds=round(duration,3),requests=len(output),
                httpPerSecond=round(len(output)/duration,2),okPerSecond=round(len(ok)/duration,2),
                orderTps=round(sum(r[0]=='pay' for r in ok)/duration,3),
                outcomes=Counter(r[0]+'-'+r[1] for r in output),
                **{'p'+str(q):lat[math.ceil(len(lat)*q/100)-1] for q in (50,95,99)})
    print(result,flush=True)
    return dict(**result,resources=points,raw=output)


def main():
    ensure_lab()
    duration=int(os.getenv('CLIMB_SOAK_SECONDS','900'))
    assert 60<=duration<=1800
    operator=login('platform')
    data=dict(meta=metadata(),thinkMs=200,rawFields=['route','status','instance','ms'],phases=[])
    with Lab(8) as lab:
        # Only the new fixtures get an extended lifetime for the soak.
        db(f"""UPDATE sessions s JOIN accounts a ON a.id=s.account_id
               SET s.expires_at=UTC_TIMESTAMP()+INTERVAL 40 MINUTE
               WHERE LEFT(a.username,{len(lab.tag)+1})='{lab.tag}_'""")
        for name,n,part in [('warm',1,.05),('ramp',4,.1),('steady',8,.8),('recovery',2,.05)]:
            data['phases'].append(phase(lab,operator,name,n,duration*part))
            save('soak.json',data)
        start=time.monotonic()
        wait(lambda:db("SELECT COUNT(*) FROM sale_events WHERE status<>'DONE'")=='0',75)
        data['drainIncludingProbeMs']=round((time.monotonic()-start)*1000,2)
        total=int(db(f'SELECT COUNT(*) FROM orders WHERE shop_id={lab.shop}'))
        assert total==sum(p['outcomes']['pay-200'] for p in data['phases'])
        data['orders']=total
        data['final']=sample(operator)
        save('soak.json',data)
        assert all(k.endswith('-200') for p in data['phases'] for k in p['outcomes'])


if __name__=='__main__':
    main()
