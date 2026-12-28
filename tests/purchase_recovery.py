"""Ordinary payment recovery with real HTTP, locks, outbox and projections in one isolated shop."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import sys
from threading import Barrier
import time
from uuid import uuid4

from market_lab import Lab, key, request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'experiments'))
from bench import connect, wait
from pymysql.err import MySQLError

FIRST, SECOND = 18740, 18744


def exercise(lab, reader, evidence):
    p = lab.product
    product, shop = p['id'], lab.shop
    offer = lab.merch(f'/products/{product}/stock', {'revision': p['revision'], 'stock': 5})
    buyer, other = lab.users
    evidence.update(shop=shop, product=product)

    def quote():
        return dict(productId=product, price=p['price'], requestId=key(), revision=offer['revision'])

    def scalar(sql, *args):
        reader.execute(sql, args)
        return reader.fetchone()[0]

    def call(node, body, *, get=False, code=200, token=buyer):
        path = '/orders/request/' + body['requestId'] if get else '/pay'
        record = {}
        evidence['requests'].append(record)
        actual, status, result = request(node, path, token, None if get else body,
                                         kind='lookup' if get else 'pay', phase='recovery', record=record)
        assert (actual, status) == (node, code), (node, actual, status, code)
        if code == 200:
            record['orderId'] = result['card']['orderId']
        else:
            record['businessCode'] = result.get('code')
        return result

    def lookup(body, node=SECOND):
        receipt = call(node, body, get=True)
        order, card = receipt['order'], receipt['card']
        assert order['status'] == 'PAID' and order['productId'] == product
        assert (order['id'], order['cardId'], order['price']) == (card['orderId'], card['id'], p['price'])
        assert card['shopIds'] == [shop] and card['remaining'] == card['uses'] == 1
        return card

    def committed(body):
        return scalar('SELECT COUNT(*) FROM orders WHERE shop_id=%s AND request_id=%s', shop, body['requestId'])

    def snapshot(label, count):
        reader.execute("""SELECT p.stock,p.sold,COUNT(o.id),COUNT(DISTINCT o.member_id),COUNT(DISTINCT o.request_id),
            COUNT(c.id),COUNT(cs.card_id),
            (SELECT COUNT(*) FROM members WHERE org_id=%s),
            (SELECT COUNT(*) FROM sale_events e JOIN orders x ON x.id=e.order_id WHERE x.shop_id=%s)
            FROM products p LEFT JOIN orders o ON o.product_id=p.id LEFT JOIN cards c ON c.order_id=o.id
            LEFT JOIN card_scope cs ON cs.card_id=c.id AND cs.shop_id=p.shop_id
            WHERE p.id=%s GROUP BY p.id""", (lab.org, shop, product))
        stats = reader.fetchone()
        names = 'stock sold orders distinctMembers distinctKeys cards scopes members outbox'.split()
        evidence['database'][label] = dict(zip(names, stats, strict=True))
        assert stats == (5, count, count, int(count > 0), count, count, count, int(count > 0), 2 * count), stats

    assert scalar('SELECT DATABASE()') == 'climbhub_reference'
    # Remove only this unused fixture's scope. The error occurs after stock, member, order and card writes.
    broken = quote()
    reader.execute('DELETE FROM product_scope WHERE product_id=%s AND shop_id=%s', (product, shop))
    assert reader.rowcount == 1
    try:
        assert '适用门店' in call(FIRST, broken, code=409)['message']
        assert not committed(broken)
        snapshot('rolledBack', 0)
    finally:
        reader.execute('INSERT INTO product_scope(product_id,shop_id) VALUES(%s,%s)', (product, shop))
    first = quote()
    paid = call(FIRST, first)
    assert not paid['replay'] and paid['card'] == lookup(first)
    assert call(SECOND, first) == {'replay': True, 'card': paid['card']}
    call(SECOND, first, get=True, code=404, token=other)
    assert call(SECOND, first | {'price': 1}, code=409)['code'] == 'PURCHASE_REJECTED'
    rejected = quote() | {'revision': offer['revision'] - 1}
    assert call(FIRST, rejected, code=409)['code'] == 'PURCHASE_REJECTED'
    assert not committed(rejected)
    snapshot('oneSaleAfterReplayAndRejections', 1)

    def start_unread(body):
        # Do not parse or account for a response which never reached the simulated caller.
        conn = HTTPConnection('127.0.0.1', FIRST, timeout=10)
        sample = dict(kind='pay', client=str(uuid4()), startUs=time.time_ns()//1000, target=FIRST,
                      unknown=True, http=None, retries=0, result='no_confirmation')
        evidence['requests'].append(sample)
        try:
            conn.request('POST', '/api/pay', json.dumps(body).encode(), {
                'Authorization': 'Bearer ' + buyer, 'Content-Type': 'application/json', 'X-Lab-Id': sample['client']})
        except BaseException:
            conn.close()
            raise
        return conn, sample

    lost = quote()
    conn, lost_row = start_unread(lost)
    try:
        wait(lambda: committed(lost) == 1, 25)
        lost_row.update(result='discarded_after_commit', endUs=time.time_ns()//1000)
    finally:
        conn.close()
    recovered = lookup(lost)
    assert call(SECOND, lost) == {'replay': True, 'card': recovered}
    snapshot('replyDiscarded', 2)

    # A product lock keeps the original transaction live. A separate NOWAIT probe on the
    # dedicated buyer proves that the request really entered its transaction before timeout.
    account = scalar('SELECT id FROM accounts WHERE username=%s', lab.tag + '_0')

    def buyer_locked():
        reader.connection.begin()
        try:
            reader.execute('SELECT id FROM accounts WHERE id=%s FOR UPDATE NOWAIT', (account,))
        except MySQLError as error:
            if error.args[0] == 3572:
                return True
            raise
        finally:
            reader.connection.rollback()
        return False

    delayed = quote()
    with connect() as blocker, blocker.cursor() as cur:
        blocker.begin()
        try:
            cur.execute('SELECT id FROM products WHERE id=%s FOR UPDATE', (product,))
            assert cur.fetchone() == (product,)
            conn, timed_out = start_unread(delayed)
            try:
                wait(buyer_locked, 6)
                conn.sock.settimeout(.25)
                start = time.monotonic()
                try:
                    conn.getresponse()
                except TimeoutError:
                    timed_out.update(result='timeout_before_commit', endUs=time.time_ns()//1000,
                                     readMs=round((time.monotonic()-start)*1000, 3))
                else:
                    raise AssertionError('payment returned before the fixture released product lock')
            finally:
                conn.close()
            assert not committed(delayed)
            call(SECOND, delayed, get=True, code=404)
            snapshot('uncommittedAtTimeout', 2)
        finally:
            blocker.rollback()
    wait(lambda: committed(delayed) == 1, 25)
    after_timeout = lookup(delayed)
    assert call(SECOND, delayed) == {'replay': True, 'card': after_timeout}
    assert lookup(delayed, FIRST) == after_timeout
    snapshot('lateCommit', 3)

    fresh = [quote(), quote()]
    gate = Barrier(2, timeout=10)

    def confirm(index):
        gate.wait()
        return call((FIRST, SECOND)[index], fresh[index])

    with ThreadPoolExecutor(2) as pool:
        receipts = list(pool.map(confirm, range(2)))
    assert all(not r['replay'] for r in receipts)
    cards = [paid['card'], recovered, after_timeout, *(r['card'] for r in receipts)]
    assert len({c['id'] for c in cards}) == len({c['orderId'] for c in cards}) == 5
    assert len({c['memberId'] for c in cards}) == 1
    assert call(FIRST, quote(), code=409)['code'] == 'PURCHASE_REJECTED'
    assert call(FIRST, delayed) == {'replay': True, 'card': after_timeout}
    snapshot('twoNewSalesThenSoldOut', 5)

    wait(lambda: scalar("""SELECT COUNT(*) FROM sale_events e JOIN orders o ON o.id=e.order_id
        WHERE o.shop_id=%s AND e.status<>'DONE'""", shop) == 0, 45)
    reader.execute("""SELECT o.id,COUNT(r.event_id),COUNT(DISTINCT e.kind),COUNT(DISTINCT n.id)
        FROM orders o JOIN sale_events e ON e.order_id=o.id LEFT JOIN event_receipts r ON r.event_id=e.id
        LEFT JOIN notices n ON n.order_id=o.id AND n.consumer_id=o.consumer_id
        WHERE o.shop_id=%s GROUP BY o.id ORDER BY o.id""", (shop,))
    rows = reader.fetchall()
    evidence['receiptsPerOrder'] = rows
    assert rows == tuple((oid, 2, 2, 1) for oid in sorted(c['orderId'] for c in cards))
    reader.execute("SELECT n,amount FROM daily_sales WHERE shop_id=%s AND sales_day='2026-06-10'", (shop,))
    evidence['daily'] = reader.fetchone()
    assert evidence['daily'] == (5, 5*p['price'])
    print('PASS purchase recovery, two client outcomes remained unknown until lookup,',
          '5 orders, 5 cards, 10 receipts, daily', evidence['daily'], flush=True)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('请启用 Python 断言')
    evidence = dict(runId=os.environ.get('CH_RUN_ID'), requests=[], database={}, passed=False)
    try:
        with Lab(2) as lab, connect() as conn, conn.cursor() as cur:
            exercise(lab, cur, evidence)
        evidence['passed'] = True
    finally:
        folder = Path(os.environ.get('CH_ACCEPTANCE_DIR', ROOT)) / 'evidence/performance'
        folder.mkdir(exist_ok=True, parents=True)
        (folder / 'purchase-recovery.json').write_text(json.dumps(evidence, indent=2) + '\n')
