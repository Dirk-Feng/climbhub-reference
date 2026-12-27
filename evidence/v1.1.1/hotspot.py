"""Rebuild the comparison tables in HOTSPOT_ENGINEERING from the 84 original groups."""
from collections import Counter
from statistics import median
import sys

from summarize import ROOT, group, latency, lines


def p95(values):
    return f'{latency([dict(ms=v) for v in values])[1]:.1f}' if values else '—'


def timing(rows,stage):
    return p95([r['timings'][stage] for r in rows if stage in r['timings']])


def report(folder):
    records=list(lines(next(folder.glob("contention-*.jsonl.gz"))))
    trials=[r for r in records if r["repeat"]]
    groups=group(trials,lambda r:(r["case"],r["flashWorkers"],r["mode"]))
    print('| 场景 | 模式 | 失败组 | 请求/s | 成交/s | 售罄 / 限购 / 重放 | 429 | 5xx / 客户端 | P50 / P95 / P99 / 最大 ms | 入口 / 事务前 P95 ms | 锁等待次数 / 累计 ms |')
    print('|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|')
    for (case,n,mode),runs in groups.items():
        all_rows=[x for r in runs for x in r['raw']]
        flash=[x for x in all_rows if x['kind']=='flash']
        counts=Counter(r["result"] for r in flash)
        print(f"| {case} {n} | {mode} | {sum(bool(r['failures']) for r in runs)} |",
              f"{median(r['qps'] for r in runs):.2f} | {median(r['flashTps'] for r in runs):.2f} |",
              f"{counts['sold_out']} / {counts['quota']} / {counts['replay']} | {counts['throttled']} |",
              f"{sum(r['http']>=500 for r in all_rows)} / {sum(r['result']=='client_error' for r in all_rows)} |",
              ' / '.join(f'{v:.0f}' for v in latency(all_rows)[:4]),'|',
              timing(flash,'entry'),'/',timing(flash,'admission'),'|',
              sum(r['lockDelta']['Innodb_row_lock_waits'] for r in runs),'/',
              sum(r['lockDelta']['Innodb_row_lock_time'] for r in runs),'|')
    print()
    print('| 全场景抢购分段 P95 ms | DIRECT | GUARDED | PAIRED |')
    print('|---|---:|---:|---:|')
    by_mode=group(trials,lambda r:r['mode'])
    def breakdown(mode,stage):
        raw=[x for r in by_mode[mode] for x in r['raw'] if x['kind']=='flash']
        if stage=='held':
            values=[t['txend']-t['locked'] for x in raw if 'locked' in (t:=x['timings']) and 'txend' in t]
        elif stage in ('fastreject','replay'):
            values=[x['ms'] for x in raw if stage in x['timings']]
        else:
            values=[x['timings'][stage] for x in raw if stage in x['timings']]
        return f'{p95(values)} ({len(values)})' if values else '—'
    for stage in 'entry auth strategy redis admission lane begin product promotion held stock member order card outbox audit issued commit tx fastreject replay'.split():
        print('|',stage,'|',' | '.join(breakdown(m,stage) for m in ('DIRECT','GUARDED','PAIRED')),'|')


if __name__=='__main__':
    report(ROOT/(sys.argv[1] if len(sys.argv)>1 else 'trade1'))
