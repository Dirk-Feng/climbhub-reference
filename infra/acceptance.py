"""One immutable run directory and an incremental ledger for required acceptance steps."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import time
from uuid import uuid4


def new_run(root, command):
    identity = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:12]
    folder = root / 'acceptance' / identity
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    (folder.parent/'latest').write_text(identity+'\n')
    os.environ.update(CH_RUN_ID=identity, CH_ACCEPTANCE_DIR=str(folder))
    print('验收编号', identity, command, folder, flush=True)
    return folder


def plan(command, capture):
    steps = ['prepare']
    if command == 'journey':
        return steps + ['browser','purchase-trace']
    if command == 'recovery':
        return steps + ['timeout','resume']
    if command == 'linkage':
        return steps + ['outage','resume','exercise']
    if command == 'v2-check':
        return steps + ['before','restart','after']
    if command == 'v2-test':
        return steps + ['e2e:v2','e2e:v21','arena','before','restart','after']
    if command == 'check':
        return steps + ['driver-deps','purchase','payment','events','product','desk','ledger']
    if command == 'test':
        steps += ['http-tests', 'driver-tests', 'desk-tests', 'gateway-tests', 'browser-tests', 'mysql-it']
    if command in ('test', 'eval'):
        steps += ['python', 'offline', 'smoke', 'regression', 'original', 'round3', 'consent', 'context']
    if command in ('test', 'concurrency'):
        steps += ['driver-deps']
        if command == 'test':
            steps += ['visibility', 'browser', 'product', 'events', 'payment', 'desk', 'schedule', 'governance',
                      'commerce', 'revision']
        steps += ['purchase', 'market']
        if command == 'test' and capture:
            steps += ['metrics', 'guide-trace', 'purchase-trace', 'cross-store-trace']
        steps += ['redeem', 'rolling', 'market-rolling']
        if command == 'test':
            steps += ['ledger', 'snapshot', 'restart', 'persistence', 'market-restart', 'final-ledger']
    return steps


class Checks:
    """A blocked step and an unstarted step both prevent a successful verdict."""
    def __init__(self, runner, root, command=None, folder=None, capture=False):
        self.runner, self.root, self.folder = runner, root, folder
        self.steps = {name: dict(state='not_run') for name in plan(command, capture)} if command else {}
        self.report = dict(runId=folder.name if folder else None, command=command, capture=capture,
                           steps=self.steps, state='running')
        self.save()

    def save(self):
        if self.folder:
            tmp = self.folder / 'report.tmp'
            tmp.write_text(json.dumps(self.report, ensure_ascii=False, indent=2)+'\n')
            tmp.replace(self.folder / 'report.json')

    def step(self, name, action, needs=()):
        item = self.steps.setdefault(name, dict(state='not_run'))
        if item['state'] != 'not_run':
            raise RuntimeError('重复执行 '+name)
        missing = [n for n in needs if self.steps[n]['state'] != 'passed']
        if missing:
            item.update(state='blocked', missing=missing)
            print('BLOCKED', name, missing, flush=True)
            self.save()
            return False
        item.update(state='running')
        self.save()
        start = time.monotonic()
        try:
            action()
            item.update(state='passed', exit=0)
        except (Exception, SystemExit) as exc:
            # Keep the original process code without persisting credentials or response bodies.
            code = exc.returncode if isinstance(exc, subprocess.CalledProcessError) else (
                exc.code if isinstance(exc, SystemExit) and isinstance(exc.code, int) else None)
            item.update(state='failed', exit=code, error=type(exc).__name__)
            print('FAIL', name, type(exc).__name__, 'exit', code, flush=True)
            if not isinstance(exc, subprocess.CalledProcessError):
                import traceback
                traceback.print_exc()
        finally:
            item['seconds'] = round(time.monotonic()-start, 3)
            self.save()
        return item['state'] == 'passed'

    def check(self, *args, name=None, cwd=None, needs=()):
        return self.step(name or ' '.join(args[1:]), lambda: self.runner(*args, cwd=cwd or self.root), needs)

    def finish(self):
        unfinished = [name for name, item in self.steps.items() if item['state'] != 'passed']
        self.report['state'] = 'failed' if unfinished else 'passed'
        self.save()
        if unfinished:
            raise SystemExit('未通过的验收步骤 ' + ' | '.join(unfinished))
