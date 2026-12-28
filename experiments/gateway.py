"""Compare the two rendered Caddy policies against the same two local JVMs."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import hashlib
from http.client import HTTPException
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

PRIMARY, SECONDARY, PROXY = 18740, 18744, 18749
STEP, WORKERS = .2, 24
PULSES = {'short': 1.55, 'double': 3.55}


def micros():
    return time.time_ns() // 1000


def until(target):
    time.sleep(max(0, target - time.monotonic()))


def checked_pid(demo, name):
    # The supervisor marker is shared by both JVMs and the Agent. Check the full role too.
    pid = demo['owned'](name)
    if pid:
        cmd = subprocess.check_output(['ps', '-ww', '-p', str(pid), '-o', 'command='], text=True).strip()
        if cmd == ' '.join(demo['SERVICES'][name][2]):
            return pid
    raise RuntimeError(f'{name} 进程与当前隔离实例不符，停止实验')


def jvm_signal(stack, demo, name):
    pid = checked_pid(demo, name)
    if hasattr(os, 'pidfd_open') and hasattr(signal, 'pidfd_send_signal'):
        fd = os.pidfd_open(pid)
        stack.callback(os.close, fd)
        if checked_pid(demo, name) != pid:
            raise RuntimeError('JVM 已更换')
        return lambda sig: signal.pidfd_send_signal(fd, sig)

    def send(sig):
        if checked_pid(demo, name) != pid:
            raise RuntimeError('JVM 已更换')
        os.kill(pid, sig)
    return send


def pause(demo, phase, target):
    """Run in a separate session so a terminated load generator cannot strand stopped JVMs."""
    duration = PULSES[phase]
    if not 0 < target - time.monotonic() < 10:
        raise RuntimeError('错过预定故障时刻，请检查调度延迟')
    with ExitStack() as stack:
        senders = [jvm_signal(stack, demo, name) for name in ('backend', 'backend2')]
        until(target)
        stopped = micros()
        for send in senders:
            stack.callback(send, signal.SIGCONT)
            send(signal.SIGSTOP)
        both = micros()
        time.sleep(duration)
        resuming = micros()
    return dict(stopUs=stopped, bothStoppedUs=both, resumeUs=resuming, resumedUs=micros())


def pulse_child(phase, target):
    output = subprocess.check_output([sys.executable, __file__, phase, str(target)],
                                     text=True, start_new_session=True)
    return json.loads(output)


def rolling(demo, target):
    name = 'backend2'
    until(target)
    checked_pid(demo, name)
    times = dict(stopUs=micros())
    try:
        demo['stop']([name])  # SIGTERM, wait for owned process to exit
        times['exitedUs'] = micros()
        time.sleep(7)
    finally:
        if not demo['owned'](name):
            times['restartUs'] = micros()
            demo['start'](name)
            times['warmUs'] = micros()
    return times


def read_once(request, phase, due, direct=False):
    row = dict(lateMs=round(1000 * (time.monotonic() - due), 3))
    port, path, kind = (SECONDARY, '/live', 'direct') if direct else (PROXY, '/public/shops?size=5', 'list')
    try:
        _, status, data = request(port, path, '', record=row, kind=kind, phase=phase, workers=WORKERS)
        if status == 200:
            valid = (isinstance(data, dict) and data.get('ok') is True if direct
                     else isinstance(data, list) and bool(data))
            if not valid:
                row['result'] = 'invalid_body'
    except (HTTPException, OSError, ValueError, KeyError, TypeError):
        if 'endUs' not in row:
            raise
    return row


def summarize(rows, times):
    reads = [r for r in rows if r['kind'] == 'list']
    good = [r for r in reads if r['result'] == 'ok']
    latency = sorted(r['ms'] for r in reads)
    ends = sorted(r['endUs'] for r in good)

    def first(mark, port=None, source='list'):
        # Only fresh attempts count. A pre-pause request completing afterwards is not a recovery probe.
        return min(((r['endUs'] - times[mark]) / 1000 for r in rows
                    if r['startUs'] >= times[mark] and r['result'] == 'ok' and r['kind'] == source
                    and (port is None or r['instance'] == port)), default=None)

    stats = dict(requests=len(reads), results=Counter(r['result'] for r in reads),
                 http503=sum(r['http'] == 503 for r in reads), maxLateMs=max(r['lateMs'] for r in reads),
                 p95Ms=latency[math.ceil(.95 * len(reads)) - 1], maxMs=latency[-1],
                 maxSuccessGapMs=max(((b-a)/1000 for a, b in zip(ends, ends[1:])), default=None))
    end = 'resumedUs' if 'resumedUs' in times else 'warmUs'
    before = {r['instance'] for r in good if r['endUs'] < times['stopUs']}
    after = {r['instance'] for r in good if r['startUs'] >= times[end]}
    stats['bothBeforeAndAfter'] = before == after == {PRIMARY, SECONDARY}
    if end == 'resumedUs':
        stats.update(firstAfterResumeMs=first(end), stoppedMs=(times['resumeUs']-times['bothStoppedUs'])/1000)
    else:
        held = [r for r in reads if times['exitedUs'] <= r['startUs'] < times['restartUs']]
        stats.update(firstPrimaryAfterStopMs=first('stopUs', PRIMARY),
                     firstPrimaryAfterExitMs=first('exitedUs', PRIMARY),
                     whileExited=len(held), allToPrimary=bool(held) and all(
                         r['result'] == 'ok' and r['instance'] == PRIMARY for r in held),
                     directFromRestartMs=first('restartUs', SECONDARY, 'direct'),
                     routedFromRestartMs=first('restartUs', SECONDARY),
                     firstSecondaryAfterWarmMs=first('warmUs', SECONDARY))
    return stats


def measure(demo, request, phase, target, record):
    # Issue at a fixed cadence even while previous reads are waiting for an upstream.
    with ThreadPoolExecutor(1) as driver, ThreadPoolExecutor(WORKERS) as pool:
        is_roll = phase == 'rolling'
        action = driver.submit(rolling, demo, target) if is_roll else driver.submit(pulse_child, phase, target)
        pending = []
        due, end = target - 1.9, None if is_roll else target + 7
        record['scheduledUs'] = micros() + round((target-time.monotonic())*1e6)
        try:
            while end is None or due < end:
                if action.done():
                    action.result()
                    if end is None:
                        end = time.monotonic() + 7
                until(due)
                pending.append(pool.submit(read_once, request, phase, due))
                if is_roll:
                    pending.append(pool.submit(read_once, request, phase, due, True))
                due += STEP
            record['times'] = action.result()
        finally:
            # Keep completed observations even on an interrupted or failed restart.
            record['raw'] = [task.result() for task in pending]
    record['summary'] = summarize(record['raw'], record['times'])


def events(lines, clients=()):
    """Only allowlisted classifications and numeric fields leave the instance directory."""
    hosts = {f'127.0.0.1:{p}': p for p in (PRIMARY, SECONDARY)}
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or not isinstance(entry.get('ts'), (float, int)):
            continue
        logger, msg = entry.get('logger'), entry.get('msg')
        at = round(entry['ts'] * 1e6)
        if logger == 'http.handlers.reverse_proxy.health_checker.active':
            error = str(entry.get('error', '')).lower()
            kind = {'host is up': 'up', 'host is down': 'down'}.get(msg, 'probe_error')
            if 'timeout' in error or 'deadline' in error:
                kind = 'timeout'
            elif 'connection refused' in error:
                kind = 'refused'
            yield dict(atUs=at, instance=hosts.get(entry.get('host')), event=kind)
        elif logger == 'http.log.error' and type(entry.get('status')) is int:
            event = dict(atUs=at, http=entry['status'],
                         event='no_upstream' if msg == 'no upstreams available' else 'http_error')
            duration = entry.get('duration')
            if isinstance(duration, (float, int)):
                event['durationMs'] = round(duration * 1000, 3)
            headers = (entry.get('request') or {}).get('headers') or {}
            values = headers.get('X-Lab-Id', [])
            if (isinstance(values, list) and len(values) == 1 and
                    isinstance(values[0], str) and values[0] in clients):
                event['client'] = values[0]
            yield event


def compare(demo, trial):
    cmd = demo['SERVICES']['gateway'][2]
    default = cmd.copy()
    configs = [Path(demo['CADDY'] + suffix) for suffix in ('.v11', '')]
    for path in configs:
        ports = set(map(int, re.findall(r'127\.0\.0\.1:(\d+)', path.read_text())))
        if ports != {PRIMARY, SECONDARY, PROXY}:
            raise RuntimeError(f'{path.name} 端口与当前隔离实例不符')
    checked_pid(demo, 'gateway')
    try:
        demo['stop'](['gateway'])
        cmd[cmd.index('--config')+1] = str(configs[0])
        cmd.extend(['--adapter', 'caddyfile'])
        epoch = time.monotonic()
        demo['start']('gateway')
        trial(configs[0], epoch)
    finally:
        try:
            if demo['owned']('gateway'):
                checked_pid(demo, 'gateway')
                demo['stop'](['gateway'])
        finally:
            cmd[:] = default
        epoch = time.monotonic()
        demo['start']('gateway')
    trial(configs[1], epoch)


def next_target(epoch, now):
    # Keep the phase relative to the probe clock even after slow startup, restarts or log writes.
    return epoch + 1.75 + 2 * math.ceil((now + 7 - epoch - 1.75) / 2)


def main(demo, request):
    from bench import metadata, save
    data = dict(meta=metadata(), intervalMs=STEP*1000, policies={})

    def trial(config, epoch):
        entry = dict(configSha256=hashlib.sha256(config.read_bytes()).hexdigest(), phases={})
        data['policies'][config.name] = entry
        # Align before a nominal two-second probe tick. The log records actual probe outcomes.
        for phase in ('short', 'double', 'rolling'):
            measurement = entry['phases'][phase] = {}
            try:
                measure(demo, request, phase, next_target(epoch, time.monotonic()), measurement)
                print(config.name, phase, measurement['summary'], flush=True)
            finally:
                clients = {r['client'] for m in entry['phases'].values() for r in m.get('raw', [])}
                with (demo['RUN']/'gateway.log').open() as log:
                    entry['events'] = list(events(log, clients))
                save('gateway.json', data)

    compare(demo, trial)
    for policy in data['policies'].values():
        for item in policy['phases'].values():
            summary = item['summary']
            assert summary['bothBeforeAndAfter'], summary
        restart = policy['phases']['rolling']['summary']
        assert restart['allToPrimary'] and restart['directFromRestartMs'] is not None, restart


if __name__ == '__main__':
    from nodes import demo, ensure_lab, request

    if not __debug__:
        raise SystemExit('请启用 Python 断言')
    ensure_lab()
    if len(sys.argv) == 1:
        def interrupted(*_):
            raise SystemExit('实验中断，正在恢复默认网关')

        signal.signal(signal.SIGTERM, interrupted)
        main(demo, request)
    else:
        print(json.dumps(pause(demo, sys.argv[1], float(sys.argv[2]))))
