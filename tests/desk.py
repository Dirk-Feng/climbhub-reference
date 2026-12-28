"""Playwright + InnoDB on the isolated, fixed-clock ClimbHub demo only."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from functools import partial
import json
import os
from pathlib import Path
import secrets
from select import select
import subprocess
import sys
import time

from common import api, db as run_sql, login
from market_lab import digest, key, request

ROOT = Path(__file__).resolve().parents[1]
db = partial(run_sql, timeout=20)


def buy(token):
    return api('/pay', dict(productId=2, price=368, revision=1, requestId=key()), token)['card']


def collision():
    # A second buyer owns a usable *different* card. Deliberately arrange for the
    # new membership number to coincide with user1's newly issued card number.
    buyer = login('user1')
    for _ in range(5):
        target = buy(buyer)
        number = target['id']
        if not db(f'SELECT id FROM members WHERE id={number}'):
            break
    else:
        raise AssertionError('Run on a fresh fixed-clock demo')
    token = secrets.token_urlsafe(32)
    try:
        db(f"""
            START TRANSACTION;
            INSERT INTO accounts(username,name,role) VALUES('desk_{key()[:12]}','夏宁','USER');
            SET @other=LAST_INSERT_ID();
            INSERT INTO sessions VALUES('{digest(token)}',@other,UTC_TIMESTAMP()+INTERVAL 10 MINUTE);
            INSERT INTO members(id,org_id,consumer_id,joined_at) VALUES({number},1,@other,'2026-06-10 09:00');
            COMMIT;
        """)
        other = buy(token)
    finally:
        db(f"DELETE FROM sessions WHERE digest='{digest(token)}'")
    assert other['memberId'] == number != target['memberId']
    return target, other


def balance(card, query=db):
    row = query(f"""
        SELECT c.remaining,COUNT(v.id)-COUNT(r.visit_id),COUNT(v.id),COUNT(DISTINCT v.request_id)
        FROM cards c LEFT JOIN visits v ON v.card_id=c.id LEFT JOIN reversals r ON r.visit_id=v.id
        WHERE c.id={card} GROUP BY c.id
    """)
    return list(map(int, row.split()))


def cleanup(action, *args):
    """An unwinding test keeps its original error, including when cleanup also fails."""
    original = sys.exception()
    try:
        action(*args)
    except Exception as error:
        if original is None:
            raise
        original.add_note(f'清理失败 {getattr(action, "__name__", "resource")} {type(error).__name__}')


@contextmanager
def connection(user, password):
    import pymysql
    # The disposable local container generates its own certificate. TLS also supports
    # MySQL 8 caching_sha2_password on a newly provisioned account without an RSA plugin.
    conn = pymysql.connect(host='127.0.0.1', port=18743, database='climbhub_reference',
                           user=user, password=password, autocommit=True,
                           ssl={'check_hostname': False}, connect_timeout=8, read_timeout=5, write_timeout=5)
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT DATABASE(), @@autocommit')
            assert cur.fetchone() == ('climbhub_reference', 1)
        yield conn
    finally:
        cleanup(conn.close)


@contextmanager
def hold_card(card):
    # This connection is deliberately separate from the observer's autocommit reads.
    with connection('reference_app', 'ref-local-only') as conn, conn.cursor() as cur:
        conn.begin()
        try:
            cur.execute('SELECT id FROM cards WHERE id=%s FOR UPDATE NOWAIT', (card,))
            assert cur.fetchone() == (card,)
            yield
        finally:
            cleanup(conn.rollback)


@contextmanager
def observer():
    """Provision a short-lived reader before holding a lock. No CLI in the polling loop."""
    user, password = 'desk_obs_'+key()[:16], secrets.token_urlsafe(24)
    account = f"'{user}'@'%'"
    started = time.monotonic()
    try:
        db(f"""
            CREATE USER {account} IDENTIFIED BY '{password}' REQUIRE SSL WITH MAX_USER_CONNECTIONS 1;
            GRANT SELECT ON performance_schema.data_locks TO {account};
            GRANT SELECT ON climbhub_reference.cards TO {account};
            GRANT SELECT ON climbhub_reference.visits TO {account};
            GRANT SELECT ON climbhub_reference.reversals TO {account};
        """)
        provisioned = time.monotonic()
        with connection(user, password) as conn, conn.cursor() as cur:
            def single_row(sql):
                if not sql.lstrip().upper().startswith('SELECT ') or ';' in sql:
                    raise ValueError('expected a single observer query')
                cur.execute(sql)
                if cur.rowcount != 1:
                    raise AssertionError(f'expected one observer row, got {cur.rowcount}')
                return ' '.join(map(str, cur.fetchone()))

            single_row('SELECT COUNT(*) FROM performance_schema.data_locks')
            print('desk observer ready', dict(provisionMs=round(1000*(provisioned-started)),
                    connectAndCheckMs=round(1000*(time.monotonic()-provisioned))), flush=True)
            yield single_row
    finally:
        cleanup(db, f"DROP USER IF EXISTS {account}")


def stop_browser(child):
    try:
        child.stdin.close()
        try:
            code = child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.terminate()
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=3)
            raise
        if code:
            raise RuntimeError(f'desk browser exited {code}')
    finally:
        child.stdout.close()


@contextmanager
def browser(result):
    child = subprocess.Popen(['node', 'desk.e2e.mjs', json.dumps(result)], cwd=ROOT/'web',
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
    try:
        yield child
    finally:
        cleanup(stop_browser, child)


def checkpoints(child):
    # The browser must wait for an acknowledgement between lines. A partial line
    # must not bypass the deadline by blocking in a text wrapper's readline().
    buffer = bytearray()
    deadline = time.monotonic()+90
    while True:
        if not select([child.stdout], [], [], max(0, deadline-time.monotonic()))[0]:
            raise TimeoutError('desk browser checkpoint stalled')
        chunk = os.read(child.stdout.fileno(), 4096)
        if not chunk:
            if buffer:
                raise RuntimeError('desk browser checkpoint truncated')
            return
        buffer.extend(chunk)
        if len(buffer)>4096:
            raise ValueError('desk browser checkpoint too large')
        if buffer.endswith(b'\n'):
            yield json.loads(buffer)
            buffer.clear()
            deadline = time.monotonic()+90


def await_writers(card, count, query):
    deadline = time.monotonic()+8
    while True:
        waiting = query(f"""
            SELECT COUNT(DISTINCT l.ENGINE_TRANSACTION_ID)
            FROM performance_schema.data_locks l
            WHERE l.OBJECT_SCHEMA='climbhub_reference' AND l.OBJECT_NAME='cards'
              AND l.INDEX_NAME='PRIMARY' AND l.LOCK_STATUS='WAITING' AND l.LOCK_DATA='{card}'
        """)
        remaining = deadline-time.monotonic()
        assert remaining > 0, ('waiting writers', count, waiting)
        if int(waiting) == count:
            return
        time.sleep(min(.1, remaining))


def cancel_in_flight(owner):
    """Two JVMs wait on the same row. InnoDB may select either writer first."""
    with observer() as query, ThreadPoolExecutor(max_workers=2) as pool:
        for cancel_first in (True, False):
            card = buy(login('user1'))
            cid = card['id']
            rid = key()
            body = dict(cardId=cid, memberId=card['memberId'], orderId=card['orderId'], requestId=rid)
            route = '/merchant/1/verify'
            paths = [route + '/cancel', route] if cancel_first else [route, route + '/cancel']
            with hold_card(cid):
                first = pool.submit(request, 18740, paths[0], owner, body)
                await_writers(cid, 1, query)
                assert request(18744, route + '/' + rid, owner)[1] == 404
                second = pool.submit(request, 18744, paths[1], owner, body)
                await_writers(cid, 2, query)
                assert request(18740, route + '/' + rid, owner)[1] == 404
                assert balance(cid, query) == [5,0,0,0]
            results = [first.result(), second.result()]
            assert [r[0] for r in results] == [18740, 18744]
            _, cancel_code, cancelled = results[0 if cancel_first else 1]
            _, post_code, posted = results[1 if cancel_first else 0]
            assert cancel_code == 200 and cancelled['status'] == posted['status']
            assert api(route + '/cancel', body, owner)['replay']
            if post_code == 200:
                assert cancelled['status'] == 'SUCCEEDED' and cancelled['visit'] == posted['visit']
                assert balance(cid) == [4,1,1,1]
                undo = dict(visitId=posted['visit']['id'], reason='并发核对后纠错')
                api('/merchant/1/reverse', undo, owner)
                for path in paths:
                    result = api(path, body, owner)
                    assert result['status'] == 'REVERSED' and result['visit']['id'] == undo['visitId']
                assert balance(cid) == [5,0,1,1]
            else:
                assert post_code == 409 and cancelled['status'] == 'CANCELLED' and posted['visit'] is None
                assert api(route, body, owner, 409)['status'] == 'CANCELLED'
                assert balance(cid, query) == [5,0,0,0]
            assert db(f"SELECT activated_at IS NULL FROM cards WHERE id={cid}") == '1'
            assert db(f"SELECT COUNT(*) FROM redemption_attempts WHERE request_id='{rid}'") == '1'
            print('PASS locked verify/cancel', paths[0], 'first,', cancelled['status'], balance(cid))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', action='store_true', help='Only against the unmodified R2 release')
    baseline = parser.parse_args().baseline
    if not __debug__:
        raise SystemExit("请启用 Python 断言")
    assert db('SELECT DATABASE()') == 'climbhub_reference'
    assert api('/public/clock') == {'now': '2026-06-10T10:00:00', 'fixed': True}
    target, other = collision()
    card = target['id']
    owner = login('owner1')
    shop = login('shop1')
    members = f'/merchant/1/members?q={card}'
    assert {m['id'] for m in api(members, token=owner)} == {target['memberId'], other['memberId']}
    if not baseline:
        for mode, expected in [('CARD', target), ('MEMBER', other)]:
            found = api(members + f'&by={mode}', token=owner)
            assert [m['id'] for m in found] == [expected['memberId']]
            assert found[0]['match'] == mode
            assert found[0]['matchedCardId'] == (card if mode == 'CARD' else None)
            assert 'cards' not in found[0] and 'visits' not in found[0]
        assert not api(members + '&by=NAME', token=owner)
        api('/merchant/1/verify', dict(cardId=card, memberId=other['memberId'], requestId=key()), owner, 409)
        api('/merchant/1/verify', dict(cardId=card, orderId=other['orderId'], requestId=key()), owner, 409)
        api('/merchant/1/verify/bad!', token=owner, status=400)
        api('/merchant/1/members?q=abc&by=CARD', token=owner, status=400)
        api(members + '&by=OTHER', token=owner, status=400)
        assert not api(f'/merchant/4/members?q={card}&by=CARD', token=login('shop4'))

    result = dict(runId=os.getenv('CH_RUN_ID'), card=card, member=target['memberId'], otherCard=other['id'], otherMember=other['memberId'],
                  baseline=baseline)
    if not baseline:
        extra = api('/pay', dict(productId=1, price=88, requestId=key(), revision=1), login('user1'))['card']
        result['extraCard'] = extra['id']
    # Check MySQL at each stop before Playwright proceeds to another action.
    snapshots = []
    with observer() as query, browser(result) as child, ThreadPoolExecutor(3) as reads, ExitStack() as locks:
        for checkpoint in checkpoints(child):
            if checkpoint.get('phase') == 'release':
                await_writers(card, 2, query)
            actual = balance(card, query)
            assert actual == checkpoint['expected'], (actual, checkpoint)
            assert balance(other['id'], query) == [5, 0, 0, 0]
            if not baseline:
                rid = checkpoint['request']
                path = f'/merchant/1/verify/{rid}'
                # Check authorization concurrently so independent lookups do not
                # consume the application's real eight-second row-lock wait in series.
                lookup = reads.submit(request, 18744, path, owner)
                wrong_user = reads.submit(api, path, token=shop, status=404)
                wrong_shop = reads.submit(api, f'/merchant/2/verify/{rid}', token=owner, status=404)
                instance, code, receipt = lookup.result()
                assert instance == 18744 and code == (404 if checkpoint['missing'] else 200)
                wrong_user.result()
                wrong_shop.result()
                if lost := checkpoint.get('lost'):
                    if instance == lost['instance']:
                        instance, code, receipt = request(18740, path, owner)
                    assert instance in (18740, 18744) and instance != lost['instance']
                    assert code == 200 and receipt['replay'] and receipt['visit']['id'] == lost['visit']
                    lost['recoveredOn'] = instance
            if checkpoint.get('phase') in ('rejected','cancelled'):
                expected = checkpoint['phase'].upper()
                receipt = api(path, token=owner)
                assert receipt['status'] == expected and receipt['visit'] is None
                cid = extra['id']
                assert balance(cid) == [0,1,1,1]
                body = dict(cardId=cid, memberId=extra['memberId'], orderId=extra['orderId'], requestId=rid)
                for change in (dict(cardId=card, orderId=target['orderId']), dict(memberId=other['memberId']),
                               dict(orderId=target['orderId'])):
                    for suffix in ('','/cancel'):
                        api('/merchant/1/verify'+suffix, body | change, owner, 409)
                if expected == 'CANCELLED':
                    assert api('/merchant/1/verify/cancel', body, owner)['replay']
                    assert api('/merchant/1/verify', body, owner, 409)['status'] == expected
                    visit = int(db(f'SELECT id FROM visits WHERE card_id={cid} AND shop_id=2'))
                    api('/merchant/2/reverse', dict(visitId=visit, reason='跨店冲突演示'), owner)
                    assert api('/merchant/1/verify', body, owner, 409)['status'] == expected
                    assert db(f"SELECT COUNT(*) FROM audit WHERE action='VERIFY_CANCEL' AND detail LIKE '%request={rid}%'") == '1'
                    assert balance(cid) == [1,0,1,1]
                    assert db(f"SELECT activated_at IS NULL FROM cards WHERE id={cid}") == '1'
            if checkpoint.get('phase') == 'release':
                locks.close()
            snapshots.append(dict(step=checkpoint['step'], balance=actual, lost=checkpoint.get('lost')))
            print('PASS', checkpoint['step'], actual, flush=True)
            if checkpoint.get('phase') == 'hold':
                locks.enter_context(hold_card(card))
            child.stdin.write(b'ok\n')
    assert len(snapshots) == (2 if baseline else 13)
    if not baseline:
        # Three distinct committed browser responses were intentionally lost.
        assert len({s['lost']['visit'] for s in snapshots if s['lost']}) == 3
        cancel_in_flight(owner)
    if os.getenv('CAPTURE') == '1':
        folder = Path(os.getenv('CH_ACCEPTANCE_DIR', ROOT))/'evidence/round3/desk'
        folder.mkdir(parents=True, exist_ok=True)
        result.update(columns=['remaining', 'active', 'visits', 'uniqueRequests'], checks=snapshots)
        name = 'before' if baseline else 'after'
        (folder/f'{name}.json').write_text(json.dumps(result, indent=2, ensure_ascii=False)+'\n')


if __name__ == '__main__':
    main()
