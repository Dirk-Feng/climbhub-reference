import os
"""Real broker outage, application SIGKILL at durable barriers, invalid input and replay."""
import json
import time
from bench import connect,metadata,save,wait
from common import login
from market_lab import Lab,key,request,claim,buy_path
from nodes import compose,diff,ensure_lab,fetch,instances,kill,metrics,pay,restart

def exercise(lab,cur):
    def query(sql,*args):
        cur.execute(sql,args)
        return cur.fetchall()
    def value(sql,*args):
        return query(sql,*args)[0][0]
    def switch(label):
        cur.execute('INSERT INTO lab_switches(point) VALUES(%s)',(label,))
    def off():
        cur.execute('DELETE FROM lab_switches')
    def states(order):
        return query('''SELECT e.id,e.kind,e.status,e.attempts,e.failure,COUNT(r.event_id),MAX(r.instance),e.trace_id
                    FROM sale_events e LEFT JOIN event_receipts r ON r.event_id=e.id
                    WHERE e.order_id=%s GROUP BY e.id ORDER BY e.kind''',order)
    def complete(order):
        rows=states(order)
        return len(rows)==2 and all(r[2]=='DONE' and r[5]==1 for r in rows)
    def done(order):
        wait(lambda:complete(order),80)
        assert value('SELECT COUNT(*) FROM notices WHERE order_id=%s',order)==1
        return states(order)
    def disappear(label):
        point=wait(lambda:query('SELECT port,event_id FROM lab_switches WHERE point=%s AND port IS NOT NULL',label),25)
        port,event=point[0]
        kill(port)
        off()
        return port,event
    def health(port):
        target=next(p for p in instances if p!=port)
        wait(lambda:request(18749,'/me',operator)[0]==target,8)
        seen=[request(18749,'/me',operator)[:2] for _ in range(6)]
        assert all(row==(target,200) for row in seen)
        return seen
    def duplicate():
        return sum(m['eventsDuplicate'] for m in metrics(operator).values())
    def produce(payload,kind='notice',copies=1):
        compose('exec','-T','kafka','/opt/kafka/bin/kafka-console-producer.sh',
                '--bootstrap-server','kafka:29092','--topic',f'climbhub-reference.{os.environ["CLIMB_INSTANCE"]}.{kind}.v1',stdin=(str(payload)+'\n')*copies)
    operator=login('platform')
    data=dict(meta=metadata(),shop=lab.shop,fields=['id','kind','status','attempts','failure','receipts','node','trace'])
    off()
    try:
        data['healthy']=done(pay(lab,0,key()))
        compose('stop','kafka')
        try:
            order=pay(lab,1,key())
            wait(lambda:any(r[4]=='BROKER_UNAVAILABLE' for r in states(order)),25)
            during=states(order)
            assert all(r[2]=='PENDING' and r[5]==0 for r in during)
            assert value('SELECT COUNT(*) FROM cards WHERE order_id=%s',order)==1
        finally:
            compose('up','-d','--wait','kafka')
        data['outage']=dict(order=order,during=during,after=done(order))
        print('PASS broker outage and durable retry',flush=True)
        for label in ('BEFORE_SEND','BEFORE_ACK'):
            switch(label)
            order=pay(lab,2,key())
            wait(lambda:value('SELECT port FROM lab_switches WHERE point=%s',label),25)
            during=states(order)
            port,event=disappear(label)
            try:
                target=next(row for row in during if row[0]==event)
                seen=health(port)
                if label=='BEFORE_SEND':
                    assert target[2]=='PENDING' and target[5]==0
                else:
                    assert target[1]=='NOTICE' and target[2]=='DONE' and target[5]==1
            finally:
                restart(port)
            after=done(order)
            if label=='BEFORE_ACK':
                # Receipt guard can only run again for this same ID if the offset was not committed.
                def redelivery():
                    for n in ('backend','backend2'):
                        for line in open('.run/'+n+'.log'):
                            if 'project-sale' in line:
                                row=json.loads(line)
                                if row.get('event')==event and row.get('duplicate'):
                                    return dict(node=row['instance'],event=event,duplicate=True)
                data['offsetRedelivery']=wait(redelivery,45)
            data[label]=dict(order=order,during=during,killed=port,barrierEvent=event,proxyAfterKill=seen,after=after)
            print('PASS',label,flush=True)
        original=duplicate()
        produce(event)
        wait(lambda:duplicate()>original)
        data['duplicate']=dict(initial=original,current=duplicate(),after=done(order))
        # 重投同一 REPORT 到真实 broker，核对具体事件号的重复日志、回执与营业额。
        report_id=next(r[0] for r in states(order) if r[1]=='REPORT')
        def snapshot():
            return dict(events=states(order),sales=query(
                'SELECT sales_day,n,amount FROM daily_sales WHERE shop_id=%s ORDER BY sales_day',lab.shop),
                notifications=value('SELECT COUNT(*) FROM notices WHERE order_id=%s',order))
        def duplicate_log():
            hits=[]
            for name in instances.values():
                with open('.run/'+name+'.log') as log:
                    for line in log:
                        if 'project-sale' in line:
                            row=json.loads(line)
                            if row.get('event')==report_id and row.get('duplicate') and row.get('kind')=='REPORT':
                                hits.append(row['instance'])
            return hits
        before=snapshot()
        seen=len(duplicate_log())
        produce(report_id,'report',3)
        wait(lambda:len(duplicate_log())>=seen+3,25)
        after=snapshot()
        assert before==after and before['notifications']==1
        data['reportDuplicate']=dict(event=report_id,observed=duplicate_log()[seen:],before=before,after=after)
        print('PASS repeated REPORT x3 without extra revenue or receipts',flush=True)
        rejected=value('SELECT COUNT(*) FROM message_rejections')
        produce('invalid-envelope')
        wait(lambda:value('SELECT COUNT(*) FROM message_rejections')>rejected,25)
        data['quarantine']=query('SELECT channel,shard,position_id,reason FROM message_rejections ORDER BY received_at DESC LIMIT 1')
        switch('POISON_NOTICE')
        order=pay(lab,3,key())
        wait(lambda:any(r[2]=='DEAD' for r in states(order)),30)
        during=states(order)
        dead=next(r[0] for r in during if r[2]=='DEAD')
        assert fetch('/platform/events',operator)['failed']>=1
        off()
        path='/platform/events/'+str(dead)+'/replay'
        fetch(path,lab.shopper,{},status=403)
        fetch(path,operator,{})
        data['poison']=dict(order=order,during=during,after=done(order))
        fetch(path,operator,{},status=409)
        assert value("SELECT COUNT(*) FROM audit WHERE action='EVENT_REPLAY' AND detail=%s",'事件 #'+str(dead))==1
        notice=fetch('/notifications',lab.users[3])[0]
        assert notice['orderId']==order and not notice['read']
        path=f"/notifications/{notice['id']}/read"
        fetch(path,lab.users[2],{},status=404)
        fetch(path,lab.users[3],{})
        assert fetch('/notifications',lab.users[3])[0]['read']
        data['inbox']='owner read, other principal rejected'
        # Different buyer keys and two consumer instances in the same group.
        for i in range(12):
            done(pay(lab,i,key()))
        report=fetch(lab.merchant+'/reports',lab.shopper)[0]
        totals=query('SELECT COUNT(*),SUM(price) FROM orders WHERE shop_id=%s',lab.shop)[0]
        assert (report['orders'],report['amount'])==totals
        data['report']=report
        data['latencyMs']=query('''SELECT e.order_id,e.kind,
            TIMESTAMPDIFF(MICROSECOND,e.enqueued_at,r.received_at)/1000
            FROM sale_events e JOIN event_receipts r ON r.event_id=e.id
            JOIN orders o ON e.order_id=o.id WHERE o.shop_id=%s ORDER BY e.id''',lab.shop)
        assert len(data['latencyMs'])==2*totals[0] and all(r[2]>=0 for r in data['latencyMs'])
        data['receiptsByNode']=query('''SELECT r.instance,e.kind,COUNT(*) FROM event_receipts r
          JOIN sale_events e ON r.event_id=e.id JOIN orders o ON o.id=e.order_id
          WHERE o.shop_id=%s GROUP BY r.instance,e.kind''',lab.shop)
        assert len(set(r[0] for r in data['receiptsByNode']))==2
        print('PASS duplicate, malformed, DEAD, replay, ownership, projection reconciliation',flush=True)
        save('faults.json',data)
    finally:
        off()

if __name__=='__main__':
    ensure_lab()
    with Lab(12) as lab,connect() as conn,conn.cursor() as cur:
        exercise(lab,cur)
