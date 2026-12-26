"""Experiment D. Compare equal sale facts, outbox, receipts and projections, not broker acceptance alone."""
import threading
import time
from bench import connect,metadata,run,save,wait
from common import login
from market_lab import Lab,key
from nodes import ensure_lab,fetch,pay,metrics,diff

def trial(lab,sync,count,operator):
    points=[]
    stop=threading.Event()
    def backlog(cur):
        cur.execute("""SELECT COUNT(*),COALESCE(SUM(e.status='DONE'),0) FROM orders o
            JOIN sale_events e ON e.order_id=o.id WHERE o.shop_id=%s""",(lab.shop,))
        return tuple(map(int,cur.fetchone()))
    def sample():
        with connect() as c,c.cursor() as k:
            while not stop.is_set():
                total,done=backlog(k)
                points.append([round(time.perf_counter()-start,4),total-base,done-base])
                stop.wait(.05)
    with connect() as c,c.cursor() as cur:
        cur.execute("DELETE FROM lab_switches WHERE point='SYNC'")
        base,done=backlog(cur)
        assert done==base
        if sync:
            cur.execute("INSERT INTO lab_switches(point) VALUES('SYNC')")
        mode='sync' if sync else 'async'
        before=metrics(operator)
        start=time.perf_counter()
        worker=threading.Thread(target=sample)
        worker.start()
        try:
            stats,orders=run(lambda i:pay(lab,i,key()),count,6)
            assert stats['success']==1 and len(set(orders))==count,stats
            at_response=backlog(cur)
            wait(lambda:backlog(cur)==(base+2*count,)*2,70)
            end=time.perf_counter()
        finally:
            stop.set()
            worker.join()
            cur.execute("DELETE FROM lab_switches WHERE point='SYNC'")
        assert points
        target=base//2+count
        cur.execute("""SELECT COUNT(*),COUNT(c.id),COUNT(n.id),SUM(o.price) FROM orders o
          LEFT JOIN cards c ON c.order_id=o.id LEFT JOIN notices n ON n.order_id=o.id WHERE o.shop_id=%s""",(lab.shop,))
        totals=tuple(map(int,cur.fetchone()))
        assert totals==(target,target,target,60*target),totals
        cur.execute("""SELECT COUNT(*) FROM orders o JOIN sale_events e ON e.order_id=o.id
          JOIN event_receipts r ON e.id=r.event_id WHERE o.shop_id=%s""",(lab.shop,))
        assert cur.fetchone()[0]==2*target
        report=fetch(lab.merchant+'/reports',lab.shopper)[0]
        assert (report['orders'],report['amount'])==(target,target*60)
        counters=diff(before,metrics(operator))
        if sync:
            assert at_response[0]==at_response[1] and counters['eventsSent']==0
        else:
            assert counters['eventsSent']>=count*2
        total_s=end-start
        print(mode,count,stats['p95'],stats['qps'],at_response[0]-at_response[1],round(total_s,2),flush=True)
        return dict(mode=mode,stats=stats,eventsPerSecThroughDrain=round(2*count/total_s,2),
                    elapsedWithDrain=round(total_s,4),pendingAfterHTTP=at_response[0]-at_response[1],
                    sampledPeak=max(p[1]-p[2] for p in points),sampleSecondsTotalDone=points,
                    counters=counters,orderRange=[min(orders),max(orders)],cumulativeFacts=totals,report=report)

if __name__=='__main__':
    ensure_lab()
    operator=login('platform')
    with Lab(12) as lab:
        data=dict(meta=metadata(),shop=lab.shop,buyers=12,workers=6,preheat=[],trials=[])
        for sync in (True,False):
            data['preheat'].append(trial(lab,sync,12,operator))
        for iteration in range(3):
            for sync in (iteration%2==0,iteration%2==1):
                data['trials'].append(trial(lab,sync,48,operator))
                save('d.json',data)
