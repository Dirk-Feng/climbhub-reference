"""Experiment A. Replay equivalent result contracts, including client fetch time, on a private schema."""
import argparse
import hashlib
import math
from bench import ROOT,connect,db,metadata,run,save

schema='climbhub_reference_perf'
tables='shops accounts schedule_rules walls events products members orders cards visits card_scope reversals reviews sale_events'.split()
columns='shop_id,id,wall_id,start_at,end_at,reason'
distance='12742*ASIN(SQRT(LEAST(1,POW(SIN(RADIANS(s.lat-30.25)/2),2)+COS(RADIANS(30.25))*COS(RADIANS(s.lat))*POW(SIN(RADIANS(s.lng-120.16)/2),2))))'
where="FROM shops s JOIN orgs o ON s.org_id=o.id WHERE s.published AND o.active AND s.city='测试城1'"
def closest(rows):
    def rank(r):
        i,x,y=r
        lat,lng=math.radians(x-30.25),math.radians(y-120.16)
        return (math.sin(lat/2)**2+math.cos(math.radians(30.25))*math.cos(math.radians(x))*math.sin(lng/2)**2,i)
    return [r[0] for r in sorted(rows,key=rank)[:20]]

def cases(cur):
    def anchor(sql):
        cur.execute(sql)
        return int(cur.fetchone()[0])
    # Same 20 ids. Anchor obtained from the preceding page, never by guessing a row number.
    member = "FROM visits {} WHERE member_id=1 {} ORDER BY id DESC LIMIT 20 {}"
    yield 'member-history', (
        ["SELECT id " + member.format("IGNORE INDEX(ix_member_visit)","","OFFSET 4000")],list), (
        ["SELECT id " + member.format("", "AND id<%d" % anchor("SELECT id FROM visits WHERE member_id=1 ORDER BY id DESC LIMIT 1 OFFSET 3999"),"")],list)
    order = "SELECT id,price FROM orders WHERE shop_id=1 {} ORDER BY id DESC LIMIT 20 {}"
    yield 'deep-shop-page', (
        [order.format("","OFFSET 15000")],list), (
        [order.format("AND id<%d" % anchor("SELECT id FROM orders WHERE shop_id=1 ORDER BY id DESC LIMIT 1 OFFSET 14999"),"")],list)
    scope = """SELECT c.id FROM cards c JOIN orders o ON c.order_id=o.id
        WHERE o.member_id=1 AND {} ORDER BY c.id DESC LIMIT 20"""
    yield 'card-scope', (
        [scope.format("EXISTS (SELECT 1 FROM card_scope s WHERE s.card_id=c.id AND s.shop_id=2)")],list), (
        ["""SELECT c.id FROM orders o JOIN cards c ON c.order_id=o.id
        JOIN card_scope s ON s.card_id=c.id AND s.shop_id=2 WHERE o.member_id=1
        ORDER BY c.id DESC LIMIT 20"""],list)
    events = """SELECT id,order_id,trace_id,kind,status,attempts,failure AS error,created_at
                FROM sale_events {} ORDER BY {} DESC,id DESC LIMIT 100"""
    yield 'event-priority', (
        [events.format("IGNORE INDEX(ix_event_priority)", "status='DEAD'")], list), (
        [events.format("", "needs_replay")], list)
    ids=','.join(map(str,range(1,51)))
    yield 'events-50',(
        [f'SELECT {columns} FROM events WHERE shop_id={i} ORDER BY start_at DESC,id DESC' for i in range(1,51)],sorted),(
        [f'SELECT {columns} FROM events WHERE shop_id IN ({ids}) ORDER BY start_at DESC,id DESC'],sorted)
    yield 'distance-page',(
        ['SELECT s.id,s.lat,s.lng '+where.replace('shops s','shops s IGNORE INDEX(city_search)')],closest),(
        [f'SELECT s.id,{distance} AS km {where} ORDER BY km,s.id LIMIT 20 OFFSET 0'],lambda rows:[r[0] for r in rows])
    yield 'sales-total',(
        ['SELECT price FROM orders'],lambda rows:[sum(r[0] for r in rows),len(rows)]),(
        ['SELECT COALESCE(SUM(price),0),COUNT(*) FROM orders'],lambda rows:list(map(int,rows[0])))
    trend="""SELECT DATE(purchased_at),SUM(price),COUNT(*) FROM orders {}
           WHERE purchased_at>='2026-04-01' AND purchased_at<'2026-05-01' AND shop_id=11 GROUP BY DATE(purchased_at)"""
    yield 'sales-range',([trend.format('IGNORE INDEX(ix_sale_by_date,ix_all_sale_by_date)')],sorted),([trend.format('')],sorted)
    yield 'user-page',(
        ['SELECT id,price FROM orders IGNORE INDEX(consumer_history) WHERE consumer_id=77 ORDER BY id DESC'],lambda rows:rows[:5]),(
        ['SELECT id,price FROM orders WHERE consumer_id=77 ORDER BY id DESC LIMIT 5'],lambda rows:rows)

def event_filters(cur):
    # Keep V1 dispatch and priority indexes available. Change only V14.3's search keys.
    page = """SELECT e.id,e.order_id,e.trace_id,e.kind,e.status,e.attempts,e.failure AS error,
                  e.created_at,r.instance AS receiver,
                  TIMESTAMPDIFF(MICROSECOND,e.enqueued_at,r.received_at) DIV 1000 AS lag_ms
              FROM sale_events e {} LEFT JOIN event_receipts r ON r.event_id=e.id
              WHERE {} ORDER BY {} LIMIT 21"""
    for name,predicate,sort in (
            ('dead-page',"e.status='DEAD'","e.id DESC"),
            ('notice-page',"e.kind='NOTICE'","e.needs_replay DESC,e.id DESC")):
        old = page.format('IGNORE INDEX(ix_event_state,ix_event_kind,ix_event_created)',predicate,sort)
        yield name, ([old],list), ([page.format('',predicate,sort)],list)


def measure(cur,queries,finish):
    def select(sql):
        cur.execute(sql)
        return cur.fetchall()
    def workload(_):
        return finish([r for q in queries for r in select(q)])
    plan=select('EXPLAIN ANALYZE '+queries[0])[0][0]
    def handlers():
        return {k:int(v) for k,v in select("SHOW SESSION STATUS LIKE 'Handler_read%'")}
    start=handlers()
    expected=workload(None)
    reads={k:v-start[k] for k,v in handlers().items()}
    assert expected
    result=dict(sql=queries,explain_first=plan,handler_read_one_operation=reads,returned=len(expected),
                fingerprint=hashlib.sha256(repr(expected).encode()).hexdigest(),trials=[])
    for _ in range(3):
        stats,answers=run(workload,4 if 'SELECT price FROM orders' in queries else 16,1)
        assert all(v==expected for v in answers)
        result['trials'].append(stats)
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--generate',action='store_true',help='recreate isolated perf schema')
    p.add_argument('--events-only',action='store_true',help='compare V14.3 event filters on existing fixture')
    args=p.parse_args()
    if args.generate:
        db((ROOT/'experiments/scale.sql').read_text())
    if args.events_only:
        assert db('SELECT DATABASE()')=='climbhub_reference'
        db(f'''USE {schema};
            CREATE TABLE IF NOT EXISTS event_receipts LIKE climbhub_reference.event_receipts;
            INSERT INTO event_receipts(event_id,instance,received_at)
            SELECT e.id,'fixture',e.created_at+INTERVAL 1 SECOND FROM sale_events e
            LEFT JOIN event_receipts r ON r.event_id=e.id WHERE e.status='DONE' AND r.event_id IS NULL;
            ANALYZE TABLE event_receipts;''')
    data=dict(meta=metadata(),warmup='EXPLAIN ANALYZE first statement + 1 full call',comparisons={})
    with connect(schema) as conn, conn.cursor() as cur:
        data['scale']={}
        for table in tables:
            cur.execute('SELECT COUNT(*) FROM '+table)
            data['scale'][table]=cur.fetchone()[0]
        assert data['scale']['orders']==100000
        if args.events_only:
            cur.execute('SELECT COUNT(*) FROM event_receipts')
            data['scale']['event_receipts']=cur.fetchone()[0]
            assert data['scale']['event_receipts']>0
        for title,old,new in (event_filters(cur) if args.events_only else cases(cur)):
            before=measure(cur,*old)
            after=measure(cur,*new)
            assert before['fingerprint']==after['fingerprint'],title
            data['comparisons'][title]=dict(before=before,after=after,equal=True)
            print(title,[t['p50'] for group in (before,after) for t in group['trials']],flush=True)
    save('event-search.json' if args.events_only else 'a.json',data)

if __name__=='__main__':
    main()
