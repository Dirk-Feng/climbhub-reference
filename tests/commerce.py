"""Real HTTP and InnoDB acceptance tests. Only run against this project's isolated demo database."""
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from common import api, db, login


def key():
    return uuid4().hex


def parallel(*requests):
    gate = Barrier(len(requests), timeout=10)

    def execute(call):
        gate.wait()
        return call()

    with ThreadPoolExecutor(max_workers=len(requests)) as pool:
        return list(pool.map(execute, requests))


def pay(product=1, price=88, request=None, status=200):
    return api('/pay', dict(productId=product, price=price, revision=1, requestId=request or key()), user, status)


def wallet_card(card):
    return next(c for c in api('/wallet', token=user)['cards'] if c['id'] == card)


def merchant(shop, route, body=None, status=200):
    return api(f'/merchant/{shop}/{route}', body, shops[shop], status)


def verify(shop, card, request=None, status=200):
    return merchant(shop, 'verify', dict(cardId=card, requestId=request or key()), status)


def reverse(shop, visit, status=200, reason='演示误核销'):
    return merchant(shop, 'reverse', dict(visitId=visit, reason=reason), status)


def db_balance(card):
    rows = db(f"""
        SELECT c.remaining, COUNT(v.id)-COUNT(r.visit_id), COUNT(v.id)
        FROM cards c LEFT JOIN visits v ON v.card_id=c.id LEFT JOIN reversals r ON r.visit_id=v.id
        WHERE c.id={card} GROUP BY c.id
    """)
    return tuple(int(n) for n in rows.split())


def rollback():
    # Only this request's final snapshot insert gets a nonexistent shop. Foreign-key failure
    # must roll back the earlier member, order and card inserts, even on the very first buy.
    request = key()
    trigger = 'test_rollback_' + request
    snapshot = """
        SELECT (SELECT COUNT(*) FROM members WHERE consumer_id=102 AND org_id=2),
               (SELECT COUNT(*) FROM orders WHERE consumer_id=102 AND shop_id=4),
               (SELECT COUNT(*) FROM cards c JOIN orders o ON o.id=c.order_id
                WHERE o.consumer_id=102 AND o.shop_id=4),
               (SELECT COUNT(*) FROM card_scope cs JOIN cards c ON cs.card_id=c.id
                JOIN orders o ON o.id=c.order_id WHERE o.consumer_id=102 AND o.shop_id=4)
    """
    before = db(snapshot)
    db(f"""
        CREATE TRIGGER {trigger} BEFORE INSERT ON card_scope FOR EACH ROW
        SET NEW.shop_id=IF((SELECT o.request_id FROM cards c JOIN orders o ON o.id=c.order_id
                            WHERE c.id=NEW.card_id)='{request}',-1,NEW.shop_id)
    """)
    try:
        pay(7, 128, request, 409)
    finally:
        db(f'DROP TRIGGER {trigger}')
    assert db(snapshot) == before
    assert db(f"SELECT COUNT(*) FROM orders WHERE request_id='{request}'") == '0'
    print('PASS FK failure during final scope write → unchanged member/order/card/scope counts:', before.split())


def payment_and_last_use():
    request = key()
    receipts = parallel(lambda: pay(request=request), lambda: pay(request=request))
    assert sorted(r['replay'] for r in receipts) == [False, True]
    assert receipts[0]['card'] == receipts[1]['card']
    first = receipts[0]['card']
    card = first['id']
    assert first['remaining'] == 1 and first['shopIds'] == [1, 2]
    assert first['activateBy'] == first['expiresAt'] and first['activatedAt'] is None
    assert db(f"""
        SELECT COUNT(*) FROM orders o JOIN cards c ON c.order_id=o.id
        WHERE o.request_id='{request}' AND o.consumer_id=102
    """) == '1'
    pay(2, 368, request, 409)
    pay(price=1, status=409)
    other = pay()['card']
    assert other['id'] != card and other['memberId'] == first['memberId']
    assert db('SELECT COUNT(*) FROM members WHERE org_id=1 AND consumer_id=102') == '1'
    print('PASS concurrent payment confirmation → one order/card, second purchase → same member, different card')

    # Two distinct sessions, requests and shops race to consume a single, shared credit.
    ids = {1: key(), 2: key()}
    results = parallel(*(lambda s=s: verify(s, card, ids[s], (200, 409)) for s in (1, 2)))
    assert sorted(code for code, _ in results) == [200, 409], results
    assert '剩余次数' in next(r['message'] for code, r in results if code == 409)
    result = next(r for code, r in results if code == 200)
    winner, visit = result['visit']['shopId'], result['visit']['id']
    loser = 3 - winner
    assert not result['replay']
    assert db_balance(card) == (0, 1, 1)
    again = verify(winner, card, ids[winner])
    assert again['replay'] and again['visit']['id'] == visit
    verify(loser, card, ids[loser], 409)
    verify(winner, other['id'], ids[winner], 409)
    assert db_balance(card) == (0, 1, 1)
    print(f'PASS last credit card={card} shop1/2 HTTP={[s for s, _ in results]} '
          f'winner={winner} visit={visit} replay=true DB(remaining, effective, total)={db_balance(card)}')

    reverse(loser, visit, 404)
    reverse(winner, visit, 400, ' ')
    reversed_visit = reverse(winner, visit)
    assert reversed_visit['reversed'] and reversed_visit['reason'] == '演示误核销'
    reverse(winner, visit, 409)
    assert db_balance(card) == (1, 0, 1)
    assert wallet_card(card) == first
    old = verify(winner, card, ids[winner])
    assert old['replay'] and old['visit']['reversed']
    assert db_balance(card) == (1, 0, 1)
    # Same request sent simultaneously must produce a receipt and its replay, not two competing uses.
    retry = key()
    duplicate = parallel(lambda: verify(loser, card, retry), lambda: verify(loser, card, retry))
    assert sorted(r['replay'] for r in duplicate) == [False, True]
    assert duplicate[0]['visit'] == duplicate[1]['visit']
    assert db_balance(card) == (0, 1, 2)
    print('PASS original shop reverses once, original request stays reversed, other shop concurrent retry replays')


def scope_and_ledger():
    product = dict(name='跨店验证 · 演示', type='COUNT', price=167, uses=2, days=60,
                   enabled=True, shopIds=[1, 2])
    merchant(1, 'products', product | dict(shopIds=[1, 4]), 403)
    merchant(1, 'products', product | dict(shopIds=[2]), 400)
    merchant(1, 'products', product | dict(uses=0), 400)
    api('/merchant/1/products', product, platform, 403)
    api('/merchant/1/products', product, shops[2], 403)
    before_a, before_b = merchant(1, 'ledger'), merchant(2, 'ledger')
    offer = merchant(1, 'products', product)
    request = key()
    try:
        card = pay(offer['id'], offer['price'], request)['card']
    finally:
        merchant(1, 'products', offer | dict(enabled=False, shopIds=[1], price=210, days=1, uses=1))
    assert not any(p['id'] == offer['id'] for p in api('/shops/1/products'))
    pay(offer['id'], 210, status=404)
    assert pay(offer['id'], 167, request)['card'] == card
    assert card['shopIds'] == [1, 2] and card['price'] == 167 and card['days'] == 60 and card['uses'] == 2
    cid = card['id']
    members_c = merchant(3, f'members?q={cid}')
    mid = card['memberId']
    assert all('cards' not in m and 'visits' not in m for m in members_c)
    assert any(m['id'] == mid and m['matchedCardId'] == cid and m['match'] in ('BOTH','CARD') for m in members_c)
    detail = f'members/{mid}'
    assert merchant(3, detail)['id'] == mid
    assert merchant(3, detail + f'/cards?cardId={cid}') == {'items':[card], 'next':None}
    page = merchant(3, detail + '/cards?size=1')
    assert page['items'] == [card] and page['next'] == card['orderId']
    older = merchant(3, detail + f"/cards?size=1&before={page['next']}")
    assert len(older['items']) == 1 and older['items'][0]['orderId'] < page['next']
    verify(3, cid, status=403)
    assert not any(m['matchedCardId'] == cid for m in merchant(4, f'members?q={cid}'))
    for suffix in ('','/cards','/visits','/reversals'):
        merchant(4, detail + suffix, status=404)
    for suffix in ('/cards','/visits','/reversals'):
        merchant(3, detail + suffix + '?size=101', status=400)
        merchant(3, detail + suffix + '?before=0', status=400)
    verify(4, cid, status=404)
    api('/merchant/3/members', token=shops[4], status=403)
    api('/wallet', token=platform, status=403)
    assert not any(c['id'] == cid for c in api('/wallet', token=second_user)['cards'])

    a = verify(1, cid)['visit']
    b = verify(2, cid)['visit']
    assert db_balance(cid) == (0, 2, 2)
    reverse(2, a['id'], 404)
    reverse(1, a['id'])
    active = wallet_card(cid)
    assert active['activatedAt'] == b['usedAt'] and active['status'] == 'ACTIVE' and active['remaining'] == 1
    assert db_balance(cid) == (1, 1, 2)
    reverse(2, b['id'])
    assert wallet_card(cid) == card
    assert db_balance(cid) == (2, 0, 2)
    for kind in ('visits', 'reversals'):
        first = merchant(3, detail + f'/{kind}?size=1')
        assert first['next'] == first['items'][0]['id'] == b['id']
        following = merchant(3, detail + f"/{kind}?size=1&before={first['next']}")
        assert following['items'][0]['id'] == a['id']
        assert first['items'][0]['reversed'] and following['items'][0]['reversed']
    after_a, after_b = merchant(1, 'ledger'), merchant(2, 'ledger')
    for before, after, visit, amount in [(before_a, after_a, a, 167), (before_b, after_b, b, 0)]:
        assert after['sales'] == before['sales'] + amount
        assert after['orderCount'] == before['orderCount'] + int(amount > 0)
        assert after['visitCount'] == before['visitCount'] + 1
        assert after['reversalCount'] == before['reversalCount'] + 1
        assert after['validCount'] == before['validCount']
        assert next(v for v in after['visits'] if v['id'] == visit['id'])['reversed']
    assert any(o['cardId'] == cid and o['id'] == card['orderId'] for o in after_a['orders'])
    assert not any(o['cardId'] == cid for o in after_b['orders'])
    print('PASS frozen order/scope, shop3 read-only, shop4 isolated, reversal recomputes activation, '
          'sales Δ(167,0) net visits Δ(0,0)')
    # Leave this test user without usable count cards for later guide tests.
    verify(1, cid)
    verify(2, cid)


def review_counts():
    feedback = '/shops/1/reviews'

    def bucket():
        return next((g for g in api(feedback)['groups'] if g['discipline'] == 'BOULDER'
                     and g['level'] == 'V3'), dict(samples=0, tags={}))

    baseline = bucket()
    card = pay(3, 498)['card']
    cid = card['id']
    assert card['remaining'] is None
    verify(2, cid, status=403)
    first, second = (verify(1, cid)['visit'] for _ in range(2))
    assert wallet_card(cid)['remaining'] is None
    assert wallet_card(cid)['status'] == 'ACTIVE'
    data = dict(visitId=first['id'], discipline='BOULDER', level='v3',
                tags=['静态平衡', '友好', '友好'], text='演示评价')
    api('/reviews', data, second_user, 404)
    api('/reviews', data, shops[1], 403)
    review = api('/reviews', data, user)
    api('/reviews', data, user, 409)
    assert review['level'] == 'V3' and review['tags'] == ['静态平衡', '友好']
    visible = next(r for r in api(feedback)['reviews'] if r['id'] == review['id'])
    assert visible['visitId'] is None
    assert bucket()['samples'] == baseline['samples'] + 1
    assert bucket()['tags']['友好'] == baseline['tags'].get('友好', 0) + 1
    route = f"/platform/reviews/{review['id']}"
    api(route, dict(hidden=True), shops[1], 403)
    api(route, dict(hidden=True), platform)
    assert bucket() == baseline
    api(route, dict(hidden=False), platform)
    assert bucket()['samples'] == baseline['samples'] + 1
    reverse(1, first['id'])
    assert bucket() == baseline
    assert not api(route, dict(hidden=False), platform)['valid']
    assert not any(r['id'] == review['id'] for r in api(feedback)['reviews'])
    assert wallet_card(cid)['activatedAt'] == second['usedAt']
    reverse(1, second['id'])
    api('/reviews', data | dict(visitId=second['id']), user, 409)
    assert wallet_card(cid) == card
    print('PASS time card, own visit only, sample/tag counts, hide/restore, reversal invalidates review and eligibility')


def change_at_checkout():
    offer = merchant(2, 'products', dict(name='同价变更提示', type='COUNT', price=95, uses=4, days=8,
                                         enabled=True, shopIds=[1, 2]))
    for bad in ([2, 4], [2, 9999999], [2, None]):
        merchant(2, 'products', offer | dict(shopIds=bad, price=120), 403)
        original = next(p for p in merchant(2, 'products') if p['id'] == offer['id'])
        assert original == offer, (bad, original)
    merchant(2, 'products', {k:v for k,v in offer.items() if k != 'revision'}, 400)
    confirmed = dict(productId=offer['id'], price=offer['price'], requestId=key(), revision=offer['revision'])
    original = api('/pay', confirmed, user)
    changed = merchant(2, 'products', offer | dict(shopIds=[2], uses=3, days=6))
    assert changed['revision'] == offer['revision'] + 1
    merchant(2, 'products', offer, 409)
    attempt = dict(productId=offer['id'], price=offer['price'], requestId=key(), revision=offer['revision'])
    api('/pay', attempt, user, 409)
    api('/pay', {k:v for k,v in attempt.items() if k != 'revision'}, user, 400)
    for replay in (confirmed, {k:v for k,v in confirmed.items() if k != 'revision'}):
        fetched = api('/pay', replay, user)
        assert fetched['replay'] and fetched['card'] == original['card']
        assert fetched['card']['shopIds'] == [1,2] and fetched['card']['days'] == 8 and fetched['card']['uses'] == 4
    for _ in range(4):
        verify(2, original['card']['id'])
    assert db("SELECT COUNT(*) FROM orders WHERE request_id='%s'" % attempt['requestId']) == '0'
    merchant(2, 'products', changed | dict(enabled=False))
    print('PASS same-price change of scope and uses rejects stale web checkout and update')


def concurrent_reversal():
    card = pay()['card']
    a = verify(1, card['id'])['visit']
    action = lambda: reverse(1, a['id'], (200, 409))
    results = parallel(action, action)
    assert sorted(code for code, _ in results) == [200, 409]
    assert wallet_card(card['id']) == card and db_balance(card['id']) == (1, 0, 1)
    b = verify(2, card['id'])['visit']
    review = dict(visitId=b['id'],discipline='ROPE',level='5.10a',tags=['耐力'],text='测试')
    outcome, _ = parallel(lambda: api('/reviews', review, user, (200,409)), lambda: reverse(2, b['id']))
    if outcome[0] == 200:
        assert not any(r['id']==outcome[1]['id'] for r in api('/shops/2/reviews')['reviews'])
    api('/reviews', review, user, 409)
    assert wallet_card(card['id']) == card and db_balance(card['id']) == (1, 0, 2)
    print('PASS concurrent reversal restores once, review/reversal race retains no visible feedback')


def closed_site():
    path = '/manage/shops/1/events'
    def expected():
        return '?expectedVersion='+str(api('/manage/shops/1/schedule',token=shops[1])['version'])
    event = api(path+expected(),dict(start='2026-06-10T09:00',end='2026-06-10T11:00',reason='演示临时闭馆'),shops[1])
    try:
        assert api('/public/shops/1')['status'] == 'CLOSED'
        card = pay()['card']
        visit = verify(1,card['id'])['visit']
        reverse(1,visit['id'])
        assert wallet_card(card['id']) == card
    finally:
        api(path+f"/{event['id']}/remove"+expected(),{},shops[1])
    print('PASS business hours do not gate sale or verification')


def expiry():
    # At the exact boundary an unused card cannot activate. Use only a fixture created in this run.
    card = pay()['card']['id']
    db(f'UPDATE cards c JOIN orders o ON o.id=c.order_id SET c.activate_by=o.purchased_at WHERE c.id={card}')
    assert wallet_card(card)['status'] == 'EXPIRED'
    verify(1, card, status=409)
    assert db_balance(card) == (1, 0, 0)
    print('PASS activation deadline is exclusive, expired request leaves no visit')


if __name__ == '__main__':
    print('Testing commerce via HTTP on MySQL', db('SELECT VERSION()'))
    user, second_user, platform = login('user2'), login('user1'), login('platform')
    shops = {n: login(f'shop{n}') for n in (1, 2, 3, 4)}
    rollback()
    payment_and_last_use()
    if '--core' not in sys.argv:
        scope_and_ledger()
        review_counts()
        expiry()
        concurrent_reversal()
        closed_site()
        change_at_checkout()
