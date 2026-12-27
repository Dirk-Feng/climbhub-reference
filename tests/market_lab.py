"""Bounded test driver against the local ClimbHub Reference instances only.

All requests go through the normal Bearer filter and transactional controllers.
The fixture's synthetic accounts have no login password. Only digests of the
ephemeral session tokens reach MySQL; evidence never contains credentials.
"""
import hashlib
import json
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from threading import Barrier
from uuid import uuid4

from common import api, db


def key():
    return uuid4().hex


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def request(port, path, token, body=None):
    assert port in (18740, 18744, 18749)
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization']='Bearer '+token
    data = json.dumps(body).encode() if body is not None else None
    conn = HTTPConnection('127.0.0.1', port, timeout=30)
    try:
        conn.request('POST' if data else 'GET', '/api' + path, body=data, headers=headers)
        response = conn.getresponse()
        result = json.loads(response.read())
        return int(response.headers['X-Instance']), response.status, result
    finally:
        conn.close()


def outcome(code, result):
    if code == 200:
        return 'replay' if result['replay'] else 'issued'
    if code == 409 and result.get('message') == '已售罄':
        return 'sold_out'
    if code == 409 and '限购' in result.get('message', ''):
        return 'quota'
    if code == 429:
        return 'throttled'
    return 'system_error' if code >= 500 else 'other_rejection'


def burst(path, calls, via_proxy=False):
    """Release N independent connections together; no retries, dry runs or sleeps in the measured interval."""
    n = len(calls)
    assert 1 <= n <= 250
    gate = Barrier(n + 1, timeout=30)

    def submit(i):
        token, body = calls[i]
        port = 18749 if via_proxy else (18740, 18744)[i % 2]
        gate.wait()
        start = time.perf_counter()
        try:
            instance, status, result = request(port, path, token, body)
            tag = outcome(status, result)
        except (KeyError, OSError, ValueError) as error:
            instance, status, result, tag = 0, 0, {}, 'client_' + type(error).__name__
        elapsed = round((time.perf_counter() - start) * 1000, 3)
        return {'instance': instance, 'http': status, 'result': tag, 'ms': elapsed,
                'orderId': result.get('card', {}).get('orderId')}

    with ThreadPoolExecutor(max_workers=n) as pool:
        tasks = [pool.submit(submit, i) for i in range(n)]
        while gate.n_waiting < n:
            if gate.broken:
                raise RuntimeError('benchmark barrier timed out')
            time.sleep(.001)
        start = time.perf_counter()
        gate.wait()
        rows = [task.result() for task in tasks]
        elapsed = time.perf_counter() - start
    return rows, elapsed


def reconcile(id_):
    """Only committed transactions exist. The outbox may still be dispatching after this check."""
    assert type(id_) is int
    row = db(f"""
        SELECT c.stock,c.sold,c.stock-c.sold,COUNT(o.id),COUNT(DISTINCT o.consumer_id),COUNT(k.id),
               COUNT(o.id)-COUNT(k.id),COALESCE(SUM(o.quota_no>c.per_user),0),
               COALESCE(SUM(o.price<>c.price),0),
               (SELECT COUNT(*) FROM sale_events e JOIN orders od ON od.id=e.order_id WHERE od.campaign_id={id_}),
               (SELECT COUNT(*) FROM orders od JOIN cards ca ON ca.order_id=od.id
                   WHERE od.campaign_id={id_} AND NOT EXISTS (
                      SELECT 1 FROM card_scope cs WHERE cs.card_id=ca.id AND cs.shop_id=od.shop_id)),
               (SELECT COUNT(*) FROM (
                    SELECT consumer_id FROM orders WHERE campaign_id={id_} GROUP BY consumer_id
                    HAVING COUNT(*)>(SELECT per_user FROM campaigns WHERE id={id_})
                ) excessive)
        FROM campaigns c LEFT JOIN orders o ON o.campaign_id=c.id LEFT JOIN cards k ON k.order_id=o.id
        WHERE c.id={id_} GROUP BY c.id
    """)
    names = ('stock sold remaining orders buyers cards incomplete overLimitSlots priceMismatch '
             'outbox missingScope duplicateBuyers').split()
    return dict(zip(names, map(int, row.split()), strict=True))


def check(state, stock, orders, buyers):
    assert state == dict(stock=stock, sold=orders, remaining=stock-orders,
                         orders=orders, buyers=buyers, cards=orders, incomplete=0,
                         overLimitSlots=0, priceMismatch=0, outbox=2*orders, missingScope=0,
                         duplicateBuyers=0), state


def claim(campaign, req=None):
    return dict(productId=campaign['productId'], price=campaign['price'], requestId=req or key(),
                revision=campaign['revision'], productRevision=campaign['product']['revision'])


def buy_path(c):
    return f"/campaigns/{c['id']}/buy"


class Lab:
    def __init__(self, n):
        assert 2 <= n <= 250
        self.tag = 'lab' + key()[:12]
        self.shopper = secrets.token_urlsafe(32)
        self.users = [secrets.token_urlsafe(32) for _ in range(n)]

    def __enter__(self):
        assert db('SELECT DATABASE()') == 'climbhub_reference'
        assert api('/public/clock') == {'now': '2026-06-10T10:00:00', 'fixed': True}, 'use default fixed clock'
        users = ','.join(f"('{self.tag}_{i}','虚构岩友{i}','USER')" for i in range(len(self.users)))
        sessions = ','.join(
            f"('{digest(t)}',(SELECT id FROM accounts WHERE username='{self.tag}_{i}'),UTC_TIMESTAMP()+INTERVAL 15 MINUTE)"
            for i, t in enumerate(self.users))
        result = db(f"""
            START TRANSACTION;
            INSERT INTO orgs(name) VALUES('隔离实验 {self.tag}');
            SET @org=LAST_INSERT_ID();
            INSERT INTO staff(org_id,name) VALUES(@org,'演示前台');
            SET @manager=LAST_INSERT_ID();
            INSERT INTO shops(org_id,name,city,address,lat,lng,published,manager_id)
                VALUES(@org,'压测馆 {self.tag}','压测城','演示街',0,0,1,@manager);
            SET @shop=LAST_INSERT_ID();
            INSERT INTO accounts(username,name,role,org_id,enabled)
                VALUES('{self.tag}_owner','演示负责人','OWNER',@org,0);
            INSERT INTO accounts(username,name,role,org_id,shop_id)
                VALUES('{self.tag}_shop','演示前台','SHOP',@org,@shop);
            INSERT INTO sessions VALUES('{digest(self.shopper)}',LAST_INSERT_ID(),UTC_TIMESTAMP()+INTERVAL 15 MINUTE);
            INSERT INTO accounts(username,name,role) VALUES {users};
            INSERT INTO sessions VALUES {sessions};
            COMMIT;
            SELECT @org,@shop;
        """)
        self.org, self.shop = map(int, result.split())
        self.merchant = f'/merchant/{self.shop}'
        self.product = self.merch('/products', dict(name='体验单次票', type='SINGLE', uses=1, days=1, price=60,
                                                    shopIds=[self.shop], enabled=True))
        return self

    def merch(self, suffix, data=None, status=200):
        return api(self.merchant + suffix, data, self.shopper, status)

    def campaign(self, stock=10, direct=False, **changes):
        c = self.merch('/campaigns', dict(productId=self.product['id'], title='限时首攀',
                       price=39, start='2026-06-10T10:00', end='2026-06-10T11:00',
                       stock=stock, limitPerUser=1, enabled=True) | changes)
        if direct:
            db(f"UPDATE campaigns SET strategy='DIRECT' WHERE id={c['id']} AND product_id={self.product['id']}")
        return c

    def __exit__(self, *args):
        # Retain immutable orders and their delivery history for inspection. Deactivate only this run's fixtures.
        db(f"""
            START TRANSACTION;
            UPDATE orgs SET active=0 WHERE id={self.org} AND name='隔离实验 {self.tag}';
            UPDATE shops SET published=0 WHERE org_id={self.org};
            UPDATE accounts SET enabled=0 WHERE LEFT(username,{len(self.tag)+1})='{self.tag}_';
            DELETE s FROM sessions s JOIN accounts a ON s.account_id=a.id
                WHERE LEFT(a.username,{len(self.tag)+1})='{self.tag}_';
            COMMIT;
        """)
