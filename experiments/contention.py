"""Synchronized two-JVM campaign trials. Use the isolated demo lab with a fixed business clock."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import math
from statistics import median
from threading import Barrier
import time

from bench import OUT, connect, metadata, save, usage
from market_lab import Lab, burst, buy_path, check, claim, key, reconcile, request
from nodes import ensure_lab, gateway, instances

MODES = ('DIRECT', 'GUARDED', 'PAIRED')


def plan(quick):
    for mode in MODES:
        yield 'warmup', 10 if quick else 30, 0, mode
    cases = [('scarce', n) for n in ([10] if quick else [10, 50, 100, 200])]
    cases += [(name, 10 if quick else n) for name, n in (
        ('available', 30), ('one-buyer', 50), ('same-key', 50), ('parallel', 50), ('mixed', 50))]
    for number, (name, n) in enumerate(cases):
        for repeat in range(1, 2 if quick else 4):
            shift = (number + repeat - 1) % len(MODES)
            for mode in MODES[shift:] + MODES[:shift]:
                yield name, n, repeat, mode


def payment(lab):
    p = lab.product
    return dict(requestId=key(), productId=p['id'], revision=p['revision'], price=p['price'])


def mixed_calls(lab):
    """Use the same product, separate ordinary inventory and independent buyers and cards."""
    calls = []
    for i in (1, 2):
        _, status, paid = request(gateway, '/pay', lab.users[-i], payment(lab))
        assert status == 200 and not paid['replay']
        card = paid['card']['id']
        calls += [('pay', '/pay', lab.users[-2-i], payment(lab)),
                  ('verify', lab.merchant + '/verify', lab.shopper, dict(cardId=card, requestId=key())),
                  ('list', '/public/shops?size=5', '', None)]
    return calls


def concurrent(calls, phase):
    """Single barrier for all routes. Never submit user tokens or payloads to the evidence writer."""
    n = len(calls)
    gate = Barrier(n + 1, timeout=30)

    def send(call):
        kind, path, token, body = call
        row = {}
        gate.wait()
        try:
            _, code, data = request(gateway, path, token, body, record=row, kind=kind, phase=phase, workers=n)
            if code == 200:
                if kind in ('flash', 'pay'):
                    row['orderId'] = data['card']['orderId']
                if kind == 'list' and (not isinstance(data, list) or not data):
                    raise ValueError('missing shops')
                if kind == 'verify':
                    if data['status'] != 'SUCCEEDED' or data['replay'] or data['remaining'] != 0:
                        raise ValueError('receipt mismatch')
                    row.update(visitId=data['visit']['id'], cardId=body['cardId'])
        except Exception as exc:
            # Preserve transport-level classification (including status and unknown commit).
            if row.get('http') == 200 and row.get('result') != 'client_error':
                row['result'] = 'invalid_response'
            row['error'] = row.get('error') or type(exc).__name__
        return row

    with ThreadPoolExecutor(n) as pool:
        jobs = [pool.submit(send, call) for call in calls]
        while gate.n_waiting < n:
            if gate.broken:
                raise RuntimeError('client barrier')
            time.sleep(.001)
        start = time.monotonic()
        gate.wait()
        rows = [job.result() for job in jobs]
        return rows, time.monotonic() - start


def status(cur):
    cur.execute("""SHOW GLOBAL STATUS WHERE Variable_name IN
        ('Innodb_row_lock_waits','Innodb_row_lock_time','Innodb_deadlocks')""")
    return {name: int(count) for name, count in cur.fetchall()}


def distribution(values):
    values = sorted(values)
    if not values:
        return {'n': 0}
    return dict(n=len(values), max=values[-1], **{
        f'p{p}': values[math.ceil(len(values) * p / 100) - 1] for p in (50, 95, 99)})


def breakdown(rows):
    counts = Counter(row['result'] for row in rows)
    timings = defaultdict(list)
    for row in rows:
        t = row['timings']
        for stage, value in t.items():
            timings[stage].append(value)
        for mark, name in (('locked', 'campaignHeldApprox'), ('productlocked', 'productHeldApprox')):
            if mark in t and 'txend' in t and t['txend'] >= t[mark]:
                timings[name].append(round(t['txend'] - t[mark], 3))
    return dict(results=counts, responses=Counter(str(row['http']) for row in rows),
                normalRejections=counts['sold_out'] + counts['quota'], throttled=counts['throttled'],
                serverErrors=sum(row['http'] >= 500 for row in rows),
                clientErrors=counts['client_error'], unknown=sum(row['unknown'] for row in rows),
                latencyMs=distribution(row['ms'] for row in rows),
                timingsMs={k: distribution(v) for k, v in sorted(timings.items())})


def orders(cur, shop):
    cur.execute('SELECT COUNT(*) FROM orders WHERE shop_id=%s', (shop,))
    return cur.fetchone()[0]


def drain(cur, shop):
    start = time.monotonic()
    while True:
        cur.execute("""SELECT COUNT(*) FROM sale_events e JOIN orders o ON o.id=e.order_id
            WHERE o.shop_id=%s AND e.status<>'DONE'""", (shop,))
        pending = cur.fetchone()[0]
        elapsed = time.monotonic() - start
        if not pending or elapsed >= 45:
            return dict(pending=pending, ms=round(elapsed * 1000, 3))
        time.sleep(.2)


def projection(cur, shop):
    """One fixture shop and one fixed sales day. Include the ordinary purchases."""
    cur.execute("""SELECT COUNT(*), COALESCE(SUM(o.price),0), COUNT(n.id), COUNT(c.id),
            COALESCE(SUM((SELECT COUNT(*) FROM sale_events e JOIN event_receipts r ON r.event_id=e.id
                          WHERE e.order_id=o.id AND e.status='DONE')),0)
        FROM orders o LEFT JOIN notices n ON n.order_id=o.id AND n.consumer_id=o.consumer_id
        LEFT JOIN cards c ON c.order_id=o.id WHERE o.shop_id=%s""", (shop,))
    result = dict(zip(('orders', 'amount', 'notices', 'cards', 'receipts'), map(int, cur.fetchone()), strict=True))
    cur.execute("SELECT n,amount FROM daily_sales WHERE shop_id=%s AND sales_day='2026-06-10'", (shop,))
    result['dayOrders'], result['dayAmount'] = cur.fetchone() or (0, 0)
    return result


@contextmanager
def strategy(cur, mode, campaigns):
    if mode == 'DIRECT':
        cur.executemany("UPDATE campaigns SET strategy='DIRECT' WHERE id=%s", [(c['id'],) for c in campaigns])
    switches = [('PAIR_' + str(c['id']),) for c in campaigns] if mode == 'PAIRED' else []
    try:
        if switches:
            cur.executemany("INSERT INTO lab_switches(point) VALUES(%s)", switches)
        yield
    finally:
        if switches:
            cur.executemany("DELETE FROM lab_switches WHERE point=%s", switches)


def trial(cur, lab, item):
    case, n, mode = item['case'], item['flashWorkers'], item['mode']
    same = case in ('one-buyer', 'same-key')
    stock = n if case == 'available' else min(10, n // 5)
    if same:
        # After the first commit, both the stock and the per-user quota are exhausted.
        # A matching key must still replay. Another key must still identify the quota.
        stock = 1
    elif case == 'warmup':
        stock = min(10, n // 2)
    campaigns = [lab.campaign(stock) for _ in range(2 if case == 'parallel' else 1)]
    item['campaignIds'] = [c['id'] for c in campaigns]
    shared = key() if case == 'same-key' else None
    calls = []
    for i in range(n):
        c = campaigns[i % len(campaigns)]
        calls.append(('flash', buy_path(c), lab.users[0 if same else i], claim(c, shared)))
    if case == 'mixed':
        calls.extend(mixed_calls(lab))
        if drain(cur, lab.shop)['pending']:
            raise RuntimeError('setup backlog')
    item.update(workers=len(calls), stockEach=stock)
    with strategy(cur, mode, campaigns):
        before = orders(cur, lab.shop)
        item['usageBefore'] = usage()
        previous = status(cur)
        if case in ('parallel', 'mixed'):
            rows, elapsed = concurrent(calls, item['phase'])
        else:
            rows, elapsed = burst(calls[0][1], [(c[2], c[3]) for c in calls], via_proxy=True, phase=item['phase'])
        item.update(raw=rows, elapsedSeconds=round(elapsed, 6), qps=round(len(rows) / elapsed, 3))
        item['lockDelta'] = {k: v - previous[k] for k, v in status(cur).items()}
        item['usageAfter'] = usage()
    # Drain and reconcile outside the client interval, even for a failed burst.
    item['drain'] = drain(cur, lab.shop)
    item['mysql'] = [reconcile(c['id'], cursor=cur) for c in campaigns]
    item['projection'] = p = projection(cur, lab.shop)
    committed = p['orders'] - before
    issued = 1 if same else stock
    target = issued * len(campaigns)
    item.update(newOrders=committed, committedTps=round(committed / elapsed, 3),
                flashTps=round(sum(v['orders'] for v in item['mysql']) / elapsed, 3))
    failures = item['failures']
    flash = [r for r in rows if r['kind'] == 'flash']
    expected = {'same-key': 'replay', 'one-buyer': 'quota'}.get(case, 'sold_out')
    if Counter(r['result'] for r in flash) != Counter({'issued': target, expected: n-target}):
        failures.append('flash outcomes')
    if {r['instance'] for r in flash} != set(instances):
        failures.append('both nodes')
    if any(r['unknown'] or r['error'] for r in rows):
        failures.append('transport')
    if any(('lane' in r['timings']) != (mode == 'PAIRED') for r in flash if r['http'] in (200, 409)):
        failures.append('lane selection')
    if not any('locked' in r['timings'] and 'txend' in r['timings'] for r in flash):
        failures.append('missing timings')
    if not {'Innodb_row_lock_waits', 'Innodb_row_lock_time'} <= item['lockDelta'].keys():
        failures.append('missing lock counters')
    for state in item['mysql']:
        try:
            check(state, stock, issued, issued)
        except AssertionError:
            failures.append('campaign ledger')
    cur.execute("SELECT id FROM orders WHERE campaign_id IN %s", (tuple(item['campaignIds']),))
    paid = {row[0] for row in cur.fetchall()}
    if len(paid) != target or paid != {r.get('orderId') for r in flash if r['http'] == 200}:
        failures.append('order ids')
    if committed != target + (2 if case == 'mixed' else 0):
        failures.append('committed orders')
    if item['drain']['pending'] or not (p['orders'] == p['cards'] == p['notices'] == p['dayOrders']
            and p['receipts'] == 2*p['orders'] and p['amount'] == p['dayAmount']):
        failures.append('projection')
    if case == 'mixed':
        cur.execute('''SELECT p.stock,p.sold,(SELECT COUNT(*) FROM orders o
            WHERE o.product_id=p.id AND o.campaign_id IS NULL)
            FROM products p WHERE p.id=%s''', (lab.product['id'],))
        limit, sold, regular = cur.fetchone()
        item['ordinary'] = dict(limit=limit, sold=sold, orders=regular)
        if limit is not None or sold != regular:
            failures.append('ordinary inventory')
        expected = Counter({('pay', 'issued'): 2, ('list', 'ok'): 2, ('verify', 'ok'): 2})
        if Counter((r['kind'], r['result']) for r in rows if r['kind'] != 'flash') != expected:
            failures.append('ordinary responses')
        for row in rows:
            if row['kind'] == 'verify':
                cur.execute("""SELECT COUNT(*) FROM visits v JOIN cards c ON c.id=v.card_id
                    WHERE v.id=%s AND c.id=%s AND c.remaining=0 AND v.shop_id=%s""",
                    (row.get('visitId'), row.get('cardId'), lab.shop))
                if cur.fetchone()[0] != 1:
                    failures.append('visit ledger')


def summarize(trials):
    groups = defaultdict(list)
    for trial in trials:
        if trial['repeat']:
            group = f"{trial['case']}-{trial['flashWorkers']}-{trial['mode']}"
            groups[group].append(trial)
    summary = {}
    for name, runs in groups.items():
        rows = [r for trial in runs for r in trial.get('raw', [])]
        rates = {k: median(values) for k in ('qps', 'committedTps', 'flashTps')
                 if (values := [t[k] for t in runs if k in t])}
        stages = {k: breakdown([r for r in rows if r['kind'] == k]) for k in sorted({r['kind'] for r in rows})}
        summary[name] = dict(rounds=len(runs), failed=sum(bool(t['failures']) for t in runs),
                             median=rates, byKind=stages, locks=[t.get('lockDelta') for t in runs])
    return summary


def experiment(quick):
    ensure_lab()
    schedule = list(plan(quick))
    prefix = 'contention-' + ('quick-' if quick else '') + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    meta = dict(meta=metadata(), quick=quick, groups=len(schedule), modes=MODES)
    save(prefix + '-meta.json', meta)
    trials = []
    with (OUT / (prefix + '.jsonl')).open('x', encoding='utf-8') as out, Lab(max(t[1] for t in schedule)+4) as lab:
        with connect() as conn, conn.cursor() as cur:
            cur.execute('SELECT COUNT(*) FROM lab_switches')
            assert cur.fetchone()[0] == 0, 'finish any other lab first'
            cur.execute("""INSERT INTO members(org_id,consumer_id,joined_at)
                SELECT %s,id,'2026-06-09 08:00:00' FROM accounts
                WHERE LEFT(username,%s)=%s AND role='USER'""", (lab.org, len(lab.tag)+1, lab.tag+'_'))
        for case, n, repeat, mode in schedule:
            run = dict(case=case, mode=mode, repeat=repeat, flashWorkers=n, failures=[],
                       phase=f'{case}-{n}-{repeat}-{mode}')
            try:
                # A new observer connection per trial also avoids carrying a broken socket to later trials.
                with connect() as conn, conn.cursor() as cur:
                    cur.execute("""UPDATE sessions s JOIN accounts a ON a.id=s.account_id
                        SET s.expires_at=UTC_TIMESTAMP()+INTERVAL 15 MINUTE
                        WHERE LEFT(a.username,%s)=%s""", (len(lab.tag)+1, lab.tag+'_'))
                    trial(cur, lab, run)
            except Exception as exc:
                run['failures'].append(type(exc).__name__)
            trials.append(run)
            out.write(json.dumps(run, separators=(',', ':')) + '\n')
            out.flush()
            print(run['phase'], 'qps', run.get('qps'), 'flashTPS', run.get('flashTps'),
                  Counter(r['result'] for r in run.get('raw', [])), run['failures'] or 'PASS', flush=True)
    save(prefix + '-summary.json', summarize(trials))
    failed = [t['phase'] for t in trials if t['failures']]
    print('Evidence:', prefix, 'groups:', len(trials), 'failed:', len(failed), flush=True)
    assert not failed, failed


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--quick', action='store_true', help='one diagnostic round with 10 flash clients, excluded from formal results')
    experiment(parser.parse_args().quick)
