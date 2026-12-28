"""Single-client, warmed HTTP comparison. Run on the isolated fixed-clock demo only."""
import argparse
import json
import math
import time
from http.client import HTTPConnection

from common import api, db
from market_lab import Lab, key


def fixture(lab):
    offer = lab.merch('/products', dict(name='高频月卡', type='TIME', uses=None, price=300,
                                        days=30, enabled=True, shopIds=[lab.shop]))
    card = api('/pay', dict(productId=offer['id'], price=300, revision=offer['revision'],
                            requestId=key()), lab.users[0])['card']
    cid = card['id']
    indexed = db("""SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE()
                    AND table_name='visits' AND column_name='member_id'""") == '1'
    member_column = ',member_id' if indexed else ''
    member_value = f",{card['memberId']}" if indexed else ''
    attempts = f"""
        INSERT INTO redemption_attempts(operator_id,request_id,card_id,shop_id,visit_id,cancelled,decided_at)
        SELECT operator_id,request_id,card_id,shop_id,id,FALSE,used_at FROM visits WHERE card_id={cid};
    """ if indexed else ''
    # The card and shop are unique to this run. Never reset global statistics or existing records.
    db(f"""
        START TRANSACTION;
        SET @staff=(SELECT id FROM accounts WHERE shop_id={lab.shop});
        INSERT INTO visits(card_id,shop_id,operator_id,request_id,used_at{member_column})
        WITH digits(n) AS (SELECT 0 UNION SELECT 1 UNION SELECT 2 UNION SELECT 3 UNION SELECT 4
                           UNION SELECT 5 UNION SELECT 6 UNION SELECT 7 UNION SELECT 8 UNION SELECT 9)
        SELECT {cid},{lab.shop},@staff,CONCAT('fixture-',a.n,b.n,c.n,d.n),'2026-06-10 10:00:00'{member_value}
        FROM digits a CROSS JOIN digits b CROSS JOIN digits c CROSS JOIN digits d;
        {attempts}
        INSERT INTO reversals(visit_id,operator_id,reversed_at,reason)
        SELECT id,@staff,used_at,'高频会员模拟撤销' FROM visits WHERE card_id={cid} AND MOD(id,10)=0;
        UPDATE cards SET activated_at='2026-06-10 10:00:00' WHERE id={cid};
        COMMIT;
    """)
    assert db(f"""SELECT COUNT(*),COUNT(r.visit_id) FROM visits v
                  LEFT JOIN reversals r ON r.visit_id=v.id WHERE v.card_id={cid}""").split() == ['10000', '1000']
    return card['memberId']


def counters():
    # Digest deltas include application SELECTs only. Outbox tasks, connection setup and the
    # measuring SQL have other digests. Run with no other front-end traffic on this schema.
    result = db("""
        SELECT DIGEST,COUNT_STAR,SUM_ROWS_EXAMINED,SUM_ROWS_SENT
        FROM performance_schema.events_statements_summary_by_digest
        WHERE SCHEMA_NAME=DATABASE()
          AND LOWER(REPLACE(DIGEST_TEXT,'`','')) REGEXP '^select .*from (sessions|shops|members|cards|visits|card_scope) '
    """)
    parsed = {}
    for row in result.splitlines():
        digest, *values = row.split()
        parsed[digest] = list(map(int, values))
    return parsed


def measure(path, token, samples):
    latencies = []
    conn = HTTPConnection('127.0.0.1', 18740, timeout=30)
    try:
        for i in range(-10, samples):
            if i == 0:
                before = counters()
            start = time.perf_counter()
            conn.request('GET', '/api' + path, headers={'Authorization': 'Bearer ' + token})
            response = conn.getresponse()
            body = response.read()
            assert response.status == 200
            if i >= 0:
                latencies.append(round(1000 * (time.perf_counter() - start), 3))
        after = counters()
    finally:
        conn.close()
    delta = [[x-y for x,y in zip(values, before.get(digest,[0]*3))]
             for digest,values in after.items() if values != before.get(digest)]
    assert delta and all(count == samples for count, _, _ in delta), ('unexpected concurrent SELECTs', delta)
    totals = [sum(column) / samples for column in zip(*delta)]
    result = dict(bodyBytes=len(body), selects=totals[0], rowsExamined=totals[1], rowsSent=totals[2],
                  latencyMs={f'p{p}': sorted(latencies)[math.ceil(p*samples/100)-1] for p in (50,95,99)},
                  digestDeltas=delta, samplesMs=latencies)
    return result, json.loads(body)


def plans(member, reversed_only):
    # Mirror the two CommerceStore.memberVisits shapes, after the HTTP samples.
    # Do not publish result rows. The control and candidate must return the same page.
    columns = """v.id,v.shop_id,s.name shop_name,v.card_id,o.member_id,o.name,v.used_at,
        r.visit_id IS NOT NULL reversed,r.reversed_at,r.reason,w.visit_id IS NOT NULL reviewed"""
    joins = """JOIN cards c ON c.id=v.card_id JOIN orders o ON o.id=c.order_id JOIN shops s ON s.id=v.shop_id
        LEFT JOIN reversals r ON r.visit_id=v.id LEFT JOIN reviews w ON w.visit_id=v.id"""
    condition = "AND r.visit_id IS NOT NULL" if reversed_only else ""
    prior = f"""SELECT {columns} FROM visits v {joins}
        WHERE v.member_id={int(member)} AND o.member_id=v.member_id {condition} ORDER BY v.id DESC LIMIT 21"""
    reversal = "STRAIGHT_JOIN reversals rx ON rx.visit_id=x.id" if reversed_only else ""
    current = f"""SELECT STRAIGHT_JOIN {columns} FROM (
        SELECT x.id FROM visits x FORCE INDEX (ix_member_visit) {reversal}
        WHERE x.member_id={int(member)} ORDER BY x.id DESC LIMIT 21
        ) page_ids JOIN visits v ON v.id=page_ids.id {joins}
        WHERE o.member_id=v.member_id ORDER BY v.id DESC"""
    first = db(prior)
    assert len(first.splitlines()) == 21 and first == db(current)
    return {name: dict(sql=sql, plan=db("EXPLAIN ANALYZE " + sql).replace("\\n", "\n"))
            for name, sql in [('beforePageJoin',prior), ('afterPageJoin',current)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--variant', choices=['before','after'], required=True)
    parser.add_argument('--samples', type=int, default=100)
    parser.add_argument('--output')
    args = parser.parse_args()
    if not __debug__ or not 1 <= args.samples <= 500:
        raise SystemExit('Enable Python assertions and use 1..500 samples')
    with Lab(2) as lab:
        member = fixture(lab)
        search = lab.merchant + f'/members?q={member}&by=MEMBER&size=20'
        result = dict(variant=args.variant, visitRows=10000, reversalRows=1000, warmup=10, samples=args.samples)
        result['search'], found = measure(search, lab.shopper, args.samples)
        assert len(found) == 1 and found[0]['id'] == member
        if args.variant == 'before':
            assert len(found[0]['visits']) == 10000 and len(found[0]['cards']) == 1
        else:
            assert 'visits' not in found[0] and 'cards' not in found[0]
            route = lab.merchant + f'/members/{member}'
            assert lab.merch(f'/members/{member}')['id'] == member
            for name in ('cards','visits','reversals'):
                result[name], page = measure(route + '/' + name + '?size=20', lab.shopper, args.samples)
                if name == 'cards':
                    assert len(page['items']) == 1 and page['next'] is None
                else:
                    assert len(page['items']) == 20 and page['next'] == page['items'][-1]['id']
                    following = api(route + '/' + name + '?size=20&before=' + str(page['next']), token=lab.shopper)
                    entries = page['items'] + following['items']
                    ids = [v['id'] for v in entries]
                    assert len(ids) == 40 and ids == sorted(set(ids), reverse=True)
                    assert name != 'reversals' or all(v['reversed'] for v in entries)
            result['plans'] = dict(visits=plans(member,False), reversals=plans(member,True))
        report=json.dumps(result,ensure_ascii=False,indent=2)
        if args.output:
            with open(args.output,'w') as result_file:
                result_file.write(report+'\n')
        else:
            print(report)


if __name__ == '__main__':
    main()
