"""Recompute local observations. Standard library, offline, never changes a verdict."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(folder, name):
    for file in (folder / name, folder / (name + '.gz')):
        if file.exists():
            data = file.read_bytes()
            if file.suffix == '.gz':
                data = gzip.decompress(data)
            if name.endswith('.jsonl'):
                return [json.loads(line) for line in data.splitlines()]
            return json.loads(data)
    return None


def guide_summary(folder):
    guide = read(folder, 'guide.jsonl') or []
    http = read(folder, 'http.jsonl') or []
    if not guide or not http:
        print('guide correlation unavailable')
        return
    turns = {t['id']: t['status'] for t in guide}
    print('guide log', dict(Counter(t['status'] for t in guide)))
    print('HTTP 200 with business timeout', sum(
        row['message'] == 'http' and row['status'] == 200 and turns.get(row['traceId']) == 'timeout'
        for row in http))
    observed = {(r.get('parentTrace'), r.get('readId'), r['traceId']) for r in http
                if r['message'] == 'linked-read' and r.get('readId')}
    successful = {(t['id'], r.get('readId'), r.get('trace')) for t in guide for r in t['reads']
                  if r.get('status') == 'ok' and t.get('clockSource') == 'bridge'}
    print('linked reads', len(observed), 'matched successful bridge reads',
          len(observed & successful), 'of', len(successful))


def describe(folder):
    report = read(folder, 'report.json')
    if not report:
        print(folder.name, 'no report')
        return
    print(report['runId'], report['command'], report['state'])
    for state in ('passed', 'failed', 'blocked', 'not_run', 'running'):
        names = [k for k, v in report['steps'].items() if v['state'] == state]
        print(' ', state, len(names), names if state != 'passed' else '')
    for test in ('original', 'round3'):
        data = read(folder, test + '.json')
        if data:
            scores = data['summary']
            print(test, {k: v['success'] for k, v in scores.get('combined', scores).items()})
    payment = read(folder, 'purchase-recovery.json')
    if payment:
        print('purchase', payment.get('passed'), payment.get('daily'))
        print('unknown at client', [r['result'] for r in payment['requests'] if r.get('unknown')])
        for label, row in payment['database'].items():
            print(label, [row[k] for k in ('orders', 'sold', 'cards', 'members', 'outbox')])
    desk = read(folder, 'after.json')
    if desk:
        lost = {c['lost']['visit']: (c['lost']['instance'], c['lost']['recoveredOn'])
                for c in desk['checks'] if c.get('lost')}
        print('desk', len(desk['checks']), 'cross-node recovery', lost)
    guide_summary(folder)
    for stage in ('Test', 'IT'):
        suites = [r for r in (read(folder, 'java.json') or []) if r['name'].endswith(stage)]
        if suites:
            print(stage, {field: sum(int(r[field]) for r in suites)
                          for field in ('tests', 'failures', 'errors', 'skipped')})
    tables = read(folder, 'persistence.json')
    if tables:
        print('before restart', {k: v['count'] for k, v in tables.items()})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('folders', nargs='*', type=Path, help='portable archive directories')
    args = parser.parse_args()
    for file in sorted(HERE.glob('host-*.jsonl')):
        samples = read(HERE, file.name)
        diff = [sum(s['end'][i] - s['start'][i] for s in samples) for i in range(8)]
        print(file.name, 'steal %.2f%%' % (100 * diff[7] / sum(diff)),
              'max gap', max(s['elapsed'] for s in samples))
    for folder in args.folders or sorted(f.parent for f in HERE.glob('*/report.json')):
        describe(folder)


if __name__ == '__main__':
    main()
