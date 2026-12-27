"""Exercise a lost reply and reverse-vs-retry on one synthetic card, across both live JVMs."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
import json
import os
import sys
import time

from common import api
from desk import ROOT, await_writers, observer
from market_lab import Lab, key, request

sys.path.insert(0, str(ROOT / 'experiments'))
from bench import connect

FIRST, SECOND = 18740, 18744


@contextmanager
def hold_card(card):
    with connect() as conn, conn.cursor() as cur:
        conn.begin()
        try:
            cur.execute('SELECT id FROM cards WHERE id=%s FOR UPDATE', (card,))
            assert cur.fetchone() == (card,)
            yield
        finally:
            conn.rollback()


def exercise(lab, evidence, cur):
    def read(sql, *args):
        cur.execute(sql, args)
        return cur.fetchone()

    p = lab.product
    card = api('/pay', dict(productId=p['id'], price=p['price'], revision=p['revision'], requestId=key()),
               lab.users[0])['card']
    cid = card['id']
    route = lab.merchant + '/verify'
    original = dict(cardId=cid, memberId=card['memberId'], orderId=card['orderId'], requestId=key())
    evidence.update(card=cid, order=card['orderId'])

    def call(node, path, body=None, code=200):
        row = {}
        evidence['calls'].append(row)
        action = 'lookup' if body is None else path.split('/')[-1]
        instance, status, reply = request(node, path, lab.shopper, body, record=row, kind=action,
                                          phase='redemption-recovery')
        assert instance == node and status in (code if isinstance(code, tuple) else (code,)), (action, instance, status)
        row.update(decision=reply.get('status'), replay=reply.get('replay'), retry=reply.get('retry'))
        return reply

    def lookup(node, body, code=200):
        return call(node, route + '/' + body['requestId'], code=code)

    def snapshot(name, expected):
        state = list(map(int, read("""SELECT c.remaining,COUNT(v.id)-COUNT(r.visit_id),COUNT(v.id),COUNT(DISTINCT v.request_id)
            FROM cards c LEFT JOIN visits v ON v.card_id=c.id LEFT JOIN reversals r ON r.visit_id=v.id
            WHERE c.id=%s GROUP BY c.id""", cid)))
        evidence['balances'][name] = state
        assert state == expected, (name, state)
        return state

    # Deliberately never call getresponse(). Only a committed InnoDB decision tells us
    # when the first write finished. This simulates loss at the client, not packet loss.
    pending = HTTPConnection('127.0.0.1', FIRST, timeout=10)
    try:
        with observer() as query, hold_card(cid):
            pending.request('POST', '/api' + route, json.dumps(original).encode(), {
                'Authorization': 'Bearer ' + lab.shopper, 'Content-Type': 'application/json'})
            await_writers(cid, 1, query)
            lookup(SECOND, original, 404)
            snapshot('inFlight', [1, 0, 0, 0])
        end = time.monotonic() + 15
        while not (row := read("""SELECT v.id FROM visits v JOIN redemption_attempts a ON a.visit_id=v.id
            WHERE v.card_id=%s AND a.card_id=v.card_id AND a.request_id=%s
              AND v.request_id=a.request_id AND a.shop_id=%s AND v.member_id=%s""",
                cid, original['requestId'], lab.shop, card['memberId'])):
            assert time.monotonic() < end, 'commit not observed'
            time.sleep(.1)
        visit = row[0]
        evidence['firstVisit'] = visit
        committed = time.monotonic()
        snapshot('committedNoReply', [0, 1, 1, 1])
        time.sleep(2)  # Client-side delay after the commit. No database lock held.
        evidence['unreadAfterCommitMs'] = round((time.monotonic()-committed)*1000, 3)
    finally:
        pending.close()

    for port in (SECOND, FIRST, SECOND):
        for receipt in (lookup(port, original), call(port, route, original),
                        call(port, route + '/cancel', original)):
            assert receipt['status'] == 'SUCCEEDED' and receipt['replay'] and receipt['remaining'] == 0
            assert receipt['visit']['id'] == visit
    snapshot('replayed', [0, 1, 1, 1])

    retry = original | {'requestId': key()}
    abandon = original | {'requestId': key()}
    for command in (retry, abandon):
        denied = call(SECOND, route, command, 409)
        assert denied['status'] == 'REJECTED' and denied['visit'] is None
        assert lookup(FIRST, command)['status'] == 'REJECTED'
    assert call(FIRST, route + '/cancel', abandon)['status'] == 'CANCELLED'

    # Both HTTP transactions are actually queued on the same card. The lock scheduler
    # is free to run either first. A retry before the reversal must still be rejected.
    with ThreadPoolExecutor(2) as pool:
        with observer() as query, hold_card(cid):
            attempt = pool.submit(call, SECOND, route, retry, (200, 409))
            reversal = pool.submit(call, FIRST, lab.merchant + '/reverse',
                                   dict(visitId=visit, reason='双节点并发核销纠错'))
            await_writers(cid, 2, query)
            assert lookup(FIRST, retry)['status'] == 'REJECTED'
        posted, reversed_visit = attempt.result(), reversal.result()
    assert reversed_visit['id'] == visit and reversed_visit['reversed']
    evidence['racingDecision'] = posted['status']
    if posted['status'] == 'REJECTED':
        snapshot('reversedBeforeRetry', [1, 0, 1, 1])
        posted = call(FIRST, route, retry)
    assert posted['status'] == 'SUCCEEDED' and posted['retry'] and not posted['replay']
    second_visit = evidence['secondVisit'] = posted['visit']['id']
    assert second_visit != visit and lookup(SECOND, original)['status'] == 'REVERSED'
    assert call(FIRST, route, retry)['visit']['id'] == second_visit
    snapshot('afterConcurrentReverse', [0, 1, 2, 2])

    call(SECOND, lab.merchant + '/reverse', dict(visitId=second_visit, reason='校验余额恢复后取消仍生效'))
    for port in (FIRST, SECOND):
        assert call(port, route, abandon, 409)['status'] == 'CANCELLED'
        assert call(port, route, retry)['status'] == 'REVERSED'
        assert lookup(port, original)['status'] == 'REVERSED'
    snapshot('restored', [1, 0, 2, 2])
    assert read("SELECT activated_at IS NULL FROM cards WHERE id=%s", cid) == (1,)
    facts = read("""SELECT COUNT(*),COUNT(a.visit_id),COUNT(r.visit_id),SUM(a.cancelled),COUNT(a.rejection)
        FROM redemption_attempts a LEFT JOIN reversals r ON r.visit_id=a.visit_id WHERE a.card_id=%s""", cid)
    evidence['attemptsVisitsReversalsCancelledRejected'] = list(map(int, facts))
    assert evidence['attemptsVisitsReversalsCancelledRejected'] == [3, 2, 2, 1, 0]
    print('PASS lost reply after commit, repeated JVM recovery and concurrent reversal',
          evidence['racingDecision'], evidence['balances'], flush=True)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('请启用 Python 断言')
    evidence = dict(calls=[], balances={})
    try:
        with Lab(2) as lab, connect() as conn, conn.cursor() as cur:
            exercise(lab, evidence, cur)
    finally:
        if os.getenv('CAPTURE') == '1':
            folder = Path(os.getenv('CH_ACCEPTANCE_DIR', ROOT)) / 'evidence/performance'
            folder.mkdir(exist_ok=True, parents=True)
            (folder / 'redeem-recovery.json').write_text(json.dumps(evidence, indent=2) + '\n')
