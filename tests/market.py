"""Business, race, failure, recovery and HTTP authorization checks. Requires both Java instances."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

from common import api, db, login
from market_lab import Lab, burst, claim, buy_path, check, digest, key, reconcile, request

ROOT = Path(__file__).resolve().parents[1]
CHECKPOINT = Path(os.getenv('CH_ACCEPTANCE_DIR', ROOT / '.run')) / 'market-check.json'


def expect(c, response, token, req=None, status=409):
    result = api(buy_path(c), req or claim(c), token, status)
    assert response in result['message'], result


def business(lab):
    first, second = lab.users[:2]
    platform = login('platform')
    product = lab.product
    pid = product['id']
    stock = f"/products/{pid}/stock"
    profile = f'/public/shops/{lab.shop}'
    assert api(profile)['minPrice'] == 60
    listed = {key: value for key, value in product.items() if key != 'sold'}
    assert api('/public/products?shopId=' + str(lab.shop))['items'] == [listed]
    assert api(profile)['products'] == [listed]
    api('/public/products?size=101', status=400)
    api('/orders', token=lab.shopper, status=403)
    api('/platform/orders', token=first, status=403)
    api('/merchant/1/analytics', token=lab.shopper, status=403)
    api('/merchant/1' + stock, {'stock': 20, 'revision': 1}, lab.shopper, 403)
    api(lab.merchant + stock, {'stock': 20, 'revision': 1}, platform, 403)
    lab.merch(stock, {'revision': product['revision']}, 400)
    lab.product = lab.merch(stock, {'stock': 1, 'revision': product['revision']})
    lab.merch(stock, {'stock': 3, 'revision': product['revision']}, 409)
    payment = dict(productId=pid, price=60, requestId=key(), revision=lab.product['revision'])
    bought = api('/pay', payment, first)
    assert api('/pay', payment, first)['replay']
    assert api(f'/public/products/{pid}')['remaining'] == 0
    assert api(profile)['minPrice'] is None
    api('/pay', payment | {'requestId': key()}, second, 409)
    lab.merch(stock, {'stock': 0, 'revision': lab.product['revision']}, 400)
    ordinary = bought['card']['orderId']
    api(f'/orders/{ordinary}', token=second, status=404)
    detail = api(f'/orders/{ordinary}', token=first)
    assert detail['order']['status'] == 'PAID' and detail['card'] == bought['card']
    assert api('/orders/request/' + payment['requestId'], token=first) == detail
    print('PASS ordinary stock of one, quote revision, sold-out search freshness, role and order isolation')

    c = lab.campaign(stock=3)
    public = f"/public/campaigns/{c['id']}"
    path = f"/campaigns/{c['id']}/eligibility"
    public_view = {k:v for k,v in c.items() if k not in ('sold', 'revenue')}
    public_view['product'] = {k:v for k,v in c['product'].items() if k != 'sold'}
    assert c['status'] == 'LIVE' and public_view == api(public)
    api(f'/platform/shops/{lab.shop}/publish', {'published':False}, platform)
    assert lab.merch('/campaigns')[0]['status'] == 'DISABLED'
    api(public, status=404)
    api(buy_path(c), claim(c), first, 404)
    api(f'/platform/shops/{lab.shop}/publish', {'published':True}, platform)
    assert api(path, token=first)['eligible']
    assert api('/public/campaigns?shopId=' + str(lab.shop))['items'] == [public_view]
    api(path, token=lab.shopper, status=403)
    api(buy_path(c), claim(c), platform, 403)
    api(buy_path(c), claim(c), None, 401)
    api(buy_path(c), claim(c) | dict(consumerId=102), first, 400)
    api(buy_path(c), claim(c) | dict(price=1), first, 409)
    data = claim(c)
    api(buy_path(c), data | dict(requestId=payment['requestId']), first, 409)
    purchase = api(buy_path(c), data, first)
    assert not purchase['replay'] and purchase['card']['price'] == 39
    assert api(path, token=first)['status'] == 'LIMIT_REACHED'
    expect(c, '限购', first)
    assert api(buy_path(c), data, first)['replay']
    assert 'revenue' not in api(public)
    assert lab.merch('/campaigns')[0]['revenue'] == 39
    check(reconcile(c['id']), 3, 1, 1)
    assert api('/orders?page=2&size=1', token=first)['items'][0]['id'] == ordinary
    assert api('/wallet?page=2&size=1', token=first)['cards'][0]['orderId'] == ordinary
    assert lab.merch('/ledger?orderPage=2&size=1')['orders'][0]['id'] == ordinary
    analytics = lab.merch('/analytics')
    assert analytics['sales'] == 99 and analytics['orderCount'] == 2
    assert len(analytics['trend']) == 7 and analytics['trend'][-1]['sales'] == 99
    assert any(x['kind'] == '商品余量' for x in analytics['exceptions'])
    assert api('/platform/analytics', token=platform)['sales'] >= 99
    assert api('/platform/orders?shopId=' + str(lab.shop), token=platform)['total'] == 2
    assert api('/platform/orders?orderId=' + str(ordinary), token=platform)['items'][0]['id'] == ordinary
    print('PASS independent campaign pool, eligibility, spoof rejection, SQL pagination, ledger & reporting')

    edit = {k: c[k] for k in ('id', 'revision', 'title', 'productId', 'price', 'start', 'end',
                             'stock', 'limitPerUser', 'enabled')}
    lab.merch('/campaigns', edit | dict(price=37), 400)
    lab.merch('/campaigns', edit | dict(limitPerUser=2), 400)
    revised = lab.merch('/campaigns', edit | dict(stock=4))
    assert revised['remaining'] == 3
    lab.merch('/campaigns', edit, 409)
    api(buy_path(c), claim(c), second, 409)
    for kind, id_ in [('products', pid), ('campaigns', c['id'])]:
        route = f'/platform/{kind}/{id_}'
        hidden = dict(hidden=True, reason='演示审核')
        api(route, hidden, lab.shopper, 403)
        api(route, hidden, platform)
        assert api(f'/platform/{kind}?shopId={lab.shop}', token=platform)['items'][0]['hidden']
        api(public, status=404)
        api(buy_path(c), claim(revised), second, 404)
        assert api(buy_path(c), data, first)['replay']
        if kind == 'products':
            api(f'/public/products/{pid}', status=404)
            assert not api(profile)['products']
        api(route, hidden | dict(hidden=False), platform)
        revised = api(public)
    lab.product = api(f'/public/products/{pid}')
    assert lab.product['remaining'] == 0
    assert api(buy_path(c), claim(revised), second)['card']['price'] == 39
    check(reconcile(c['id']), 4, 2, 2)
    print('PASS platform hides product or campaign independently, blocks new claims, preserves replay')

    upcoming = lab.campaign(start='2026-06-10T10:00:01')
    ended = lab.campaign(start='2026-06-10T09:00', end='2026-06-10T10:00')
    assert upcoming['status'] == 'UPCOMING' and ended['status'] == 'ENDED'
    expect(upcoming, '尚未开始', first)
    expect(ended, '已结束', first)
    check(reconcile(upcoming['id']), 10, 0, 0)
    check(reconcile(ended['id']), 10, 0, 0)
    lab.product = lab.merch(stock, {'stock': None, 'revision': lab.product['revision']})
    assert lab.product['remaining'] is None and lab.product['sold'] == 1
    assert 'sold' not in api(f'/public/products/{pid}')
    print('PASS 10:00 boundary accepts start=10:00, rejects end=10:00 or start=10:00:01')


def race(lab, n, stock, pattern):
    same_user = pattern in ('replay', 'per-user')
    c = lab.campaign(stock=stock)
    shared = key() if pattern == 'replay' else None
    calls = [(lab.users[0 if same_user else i], claim(c, shared)) for i in range(n)]
    rows, elapsed = burst(buy_path(c), calls)
    states = Counter(r['result'] for r in rows)
    successful = {r['orderId'] for r in rows if r['result'] in ('issued', 'replay')}
    assert {r['instance'] for r in rows} == {18740, 18744}
    issued = 1 if same_user else stock
    assert len(successful) == issued and None not in successful
    reason = {'replay': 'replay', 'per-user': 'quota'}.get(pattern, 'sold_out')
    assert states == Counter({'issued': issued, reason: n-issued}), states
    actual = reconcile(c['id'])
    check(actual, stock, issued, issued)
    print('PASS', pattern, '2 JVMs', n, 'requests', round(elapsed*1000), 'ms', dict(states), 'MySQL', actual)
    return c, rows, calls


def multi_unit_limit(lab):
    c, buyer = lab.campaign(stock=5, limitPerUser=2), lab.users[0]
    rows, _ = burst(buy_path(c), [(buyer, claim(c)) for _ in range(12)])
    assert Counter(r['result'] for r in rows) == {'issued': 2, 'quota': 10}
    check(reconcile(c['id']), 5, 2, 1)
    # Exercise the database backstop directly, never committing the intentionally invalid change.
    for sql, constraint in [
        (f"UPDATE orders SET quota_no=3 WHERE campaign_id={c['id']} AND quota_no=2", 'ck_order_limit'),
        (f"UPDATE campaigns SET per_user=3 WHERE id={c['id']}", 'fk_order_limit'),
    ]:
        try:
            db('START TRANSACTION;' + sql + ';ROLLBACK;')
        except subprocess.CalledProcessError as error:
            assert constraint in error.stderr, error.stderr
        else:
            raise AssertionError(f'MySQL failed to enforce {constraint}')
    print('PASS limit=2 allows exactly 2 of 12 requests; MySQL refuses excess slot and retroactive limit update')


def rollback_and_recover(lab):
    buyer = lab.users[0]
    c = lab.campaign(stock=1)
    data = claim(c)
    trigger = 'lab_fail_' + key()
    # Fail after the campaign counter, membership, order and card have all been written.
    db(f"""
        CREATE TRIGGER {trigger} BEFORE INSERT ON card_scope FOR EACH ROW
        SET NEW.shop_id=IF((SELECT o.campaign_id FROM cards k JOIN orders o ON o.id=k.order_id
                            WHERE k.id=NEW.card_id)={c['id']},-1,NEW.shop_id)
    """)
    try:
        api(buy_path(c), data, buyer, 409)
    finally:
        db(f'DROP TRIGGER {trigger}')
    check(reconcile(c['id']), 1, 0, 0)
    api('/orders/request/' + data['requestId'], token=buyer, status=404)
    a, code, response = request(18744, buy_path(c), buyer, data)
    assert code == 200 and not response['replay'] and a == 18744
    b, code, other = request(18740, buy_path(c), buyer, data)
    assert b == 18740 and code == 200 and other['replay'] and other['card'] == response['card']
    check(reconcile(c['id']), 1, 1, 1)
    print('PASS injected FK error during scope copy rolled back stock, payment and card before Outbox; other JVM retried, then replayed')


def rate_limiter(lab):
    # A cold Compose CLI can outlast the entire 1000ms window. Probe the same local Redis directly.
    from redis import Redis
    cache = Redis(host='127.0.0.1', port=18745, socket_timeout=2, decode_responses=True)

    c = lab.campaign(stock=2)
    # Place *this synthetic campaign only* at 299/300. The real Lua script decides who gets slot 300.
    rate_key = f"chref:promo:rate:{c['id']}"
    assert cache.set(rate_key, '299', px=5000)
    calls = [(user, claim(c)) for user in lab.users[:2]]
    rows, _ = burst(buy_path(c), calls)
    tags = [r['result'] for r in rows]
    assert set(tags) == {'issued', 'throttled'}, rows
    assert cache.get(rate_key) == '301'
    winner, loser = tags.index('issued'), tags.index('throttled')
    assert api(buy_path(c), calls[winner][1], calls[winner][0])['replay']
    assert cache.pexpire(rate_key, 20)
    time.sleep(.05)
    assert not api(buy_path(c), calls[loser][1], calls[loser][0])['replay']
    assert 0 < cache.pttl(rate_key) <= 1000
    check(reconcile(c['id']), 2, 2, 2)
    print('PASS shared Redis Lua gate 299+2 → 1 issued, 1 throttled, committed replay allowed, TTL retry succeeded')


def cross_store(lab):
    """Use two independent shop sessions in the synthetic org, and force execution on different JVMs."""
    other = secrets.token_urlsafe(32)
    shop_b = int(db(f"""
        START TRANSACTION;
        INSERT INTO staff(org_id,name) VALUES({lab.org},'异店前台');
        SET @manager=LAST_INSERT_ID();
        INSERT INTO shops(org_id,name,city,address,lat,lng,published,manager_id)
            VALUES({lab.org},'跨店馆 {lab.tag}','压测城','演示街二号',0,0,1,@manager);
        SET @shop=LAST_INSERT_ID();
        INSERT INTO accounts(username,name,role,org_id,shop_id)
            VALUES('{lab.tag}_west','异店前台','SHOP',{lab.org},@shop);
        INSERT INTO sessions VALUES('{digest(other)}',LAST_INSERT_ID(),UTC_TIMESTAMP()+INTERVAL 15 MINUTE);
        COMMIT;
        SELECT @shop;
    """))
    p = lab.merch('/products', dict(name='跨店单次测试', type='SINGLE', price=55,
                   uses=1, days=1, enabled=True, shopIds=[lab.shop, shop_b]))
    card = api('/pay', dict(productId=p['id'], revision=p['revision'], price=55, requestId=key()), lab.users[0])['card']
    shops, actors = [lab.shop, shop_b], [lab.shopper, other]
    ports = [18740, 18744]
    commands = [dict(cardId=card['id'], requestId=key()) for _ in range(2)]
    barrier = Barrier(2, timeout=10)

    def redeem(i):
        barrier.wait()
        return request(ports[i], f'/merchant/{shops[i]}/verify', actors[i], commands[i])

    def balance():
        return tuple(map(int, db(f"""
            SELECT k.remaining,COUNT(v.id)-COUNT(r.visit_id),COUNT(v.id)
            FROM cards k LEFT JOIN visits v ON v.card_id=k.id LEFT JOIN reversals r ON r.visit_id=v.id
            WHERE k.id={card['id']} GROUP BY k.id
        """).split()))

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(redeem, range(2)))
    assert [r[0] for r in results] == ports
    codes = [r[1] for r in results]
    assert sorted(codes) == [200, 409]
    winner, loser = codes.index(200), codes.index(409)
    visit = results[winner][2]['visit']['id']
    assert '剩余次数' in results[loser][2]['message'] and balance() == (0,1,1)
    won = f'/merchant/{shops[winner]}'
    other_store = f'/merchant/{shops[loser]}'
    _, status, repeated = request(ports[loser], won + '/verify', actors[winner], commands[winner])
    assert status == 200 and repeated['replay'] and repeated['visit']['id'] == visit and balance() == (0,1,1)
    api(won + '/verify', commands[winner], actors[loser], 403)
    undo = dict(visitId=visit, reason='多实例误核销')
    api(other_store + '/reverse', undo, actors[loser], 404)
    assert request(ports[loser], won + '/reverse', actors[winner], undo)[1] == 200
    assert balance() == (1,0,1)
    assert request(ports[winner], other_store + '/verify', actors[loser], commands[loser])[1] == 200
    assert balance() == (0,1,2)
    print('PASS cross-store last credit 18740/18744 HTTP', codes, 'winner replay on opposite JVM,',
          'original shop reversal, losing shop retries → DB (remaining,valid,total)', balance())


def restart():
    checkpoint = json.loads(CHECKPOINT.read_text())
    cid, oid = int(checkpoint['campaign']), int(checkpoint['order'])
    check(reconcile(cid), 1, 1, 1)
    # Renew a test-only read session for this synthetic consumer, without writing credentials to the checkpoint.
    token = secrets.token_urlsafe(32)
    hashed = digest(token)
    uid = int(db(f"""
        SELECT a.id FROM accounts a JOIN orders o ON o.consumer_id=a.id
        WHERE o.campaign_id={cid} AND o.id={oid} AND a.role='USER'
          AND a.username REGEXP '^lab[a-f0-9]{{12}}_[0-9]+$'
    """))
    db(f"UPDATE accounts SET enabled=1 WHERE id={uid};"
       f"INSERT INTO sessions VALUES('{hashed}',{uid},UTC_TIMESTAMP()+INTERVAL 1 MINUTE)")
    try:
        for port in [18740, 18744]:
            server, code, result = request(port, f'/orders/{oid}', token)
            assert server == port and code == 200
            assert result['order']['campaignId'] == cid and result['card']['orderId'] == oid
    finally:
        db(f"DELETE FROM sessions WHERE digest='{hashed}'; UPDATE accounts SET enabled=0 WHERE id={uid}")
    print('PASS durable checkpoint across both JVMs', checkpoint, reconcile(cid))


def run():
    with Lab(100) as lab:
        business(lab)
        rollback_and_recover(lab)
        multi_unit_limit(lab)
        race(lab, 100, 10, 'different-users')
        race(lab, 50, 20, 'per-user')
        race(lab, 50, 20, 'replay')
        rate_limiter(lab)
        cross_store(lab)
        c, rows, _ = race(lab, 2, 1, 'last-unit')
        winner = next(r for r in rows if r['result'] == 'issued')
        CHECKPOINT.parent.mkdir(exist_ok=True)
        CHECKPOINT.write_text(json.dumps({'campaign': c['id'], 'order': winner['orderId']}))
        print('Checkpoint ready; run tests/market.py --restart-check after restarting the instances')


if __name__ == '__main__':
    if sys.argv[1:] == ['--restart-check']:
        restart()
    elif sys.argv[1:] == ['--cross-store']:
        with Lab(2) as lab:
            cross_store(lab)
    elif not sys.argv[1:]:
        run()
    else:
        raise SystemExit("Usage: python3 tests/market.py [--restart-check|--cross-store]")
