#!/usr/bin/env python3
"""Local-only supervisor for this checkout. Requires Python 3.11+."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess as sp
import sys
import time
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parent
if os.environ.get('CH_RUNTIME_ROOT') != str(ROOT):
    raise SystemExit('请使用仓库根目录 ./demo 启动隔离实例')
os.chdir(ROOT)
RUN = ROOT / '.run'
RUN.mkdir(exist_ok=True)
WEB = ROOT / 'web'
COMPOSE = ['docker', 'compose', '-f', str(ROOT/'compose.yaml'), '-p', 'climbhub-reference']
LOCAL = build_opener(ProxyHandler({}))
JAR = ROOT/'target/reference-1.0.0.jar'
VITE = WEB/'node_modules/vite/bin/vite.js'
MARKER = f'climbhub_reference={ROOT}'
PYTHON = str(RUN/'venv/bin/python')
GATEWAY = 'http://127.0.0.1:18749'
CADDY = str(ROOT/'infra/Caddyfile')
SERVICES = {
    'backend': (18740, '/api/health', ['java', '-D'+MARKER, '-jar', str(JAR)]),
    'backend2': (18744, '/api/health', ['java','-D'+MARKER,'-jar',str(JAR),'--server.port=18744']),
    'gateway': (18749, '/api/health', [str(RUN/'caddy/caddy'),'run','--config',CADDY]),
    'assistant': (18741, '/health', [PYTHON, '-X', MARKER, '-m', 'assistant']),
    'frontend': (18742, '/', ['node', str(VITE), 'preview', '--host', '127.0.0.1', '--port', '18742', '--strictPort'])
}


def run(*args, cwd=ROOT):
    print('+', *args, flush=True)
    sp.run(args, cwd=cwd, check=True)


def output(*args):
    return sp.check_output(args, stderr=sp.STDOUT, text=True).strip()


def doctor():
    if sys.version_info < (3,11):
        raise SystemExit('请使用 Python 3.11 或更高版本')
    checks = [('curl','--version'),('java', '-version'), ('javac', '-version'), ('mvn', '-v'), ('node', '-v'), ('npm', '-v'),
              ('docker', 'compose', 'version'), ('docker', 'info', '--format', '{{.ServerVersion}}')]
    print('Python', sys.version.split()[0], '·', ROOT)
    for args in checks:
        version = output(*args)
        print(args[0], version.splitlines()[0])
        if args[0]=='javac' and not re.search(r'javac 21\b', version):
            raise SystemExit("请使用 JDK 21，并核对 JAVA_HOME 与 PATH")
        if args[0]=='node':
            major, minor, *_ = map(int, version.lstrip('v').split('.'))
            if (major, minor)<(20,19) or major==21 or (major==22 and minor<12):
                raise SystemExit("请使用 Node.js 22.12+ 或 20.19+")
    print('Chromium', os.getenv('CHROMIUM_PATH') or shutil.which('chromium') or '端到端测试需在 web 下运行 npx playwright install chromium')


def get(port, path, timeout=3):
    with LOCAL.open(f'http://127.0.0.1:{port}{path}', timeout=timeout) as response:
        return response.read()


def healthy(name):
    port, path, _ = SERVICES[name]
    try:
        data = get(port, path)
        if name=='frontend':
            return b'id="app"' in data and json.loads(get(port, '/api/health'))['ok']
        return json.loads(data)['ok']
    except (OSError, ValueError, KeyError):
        return False


def status():
    ok = True
    for name in SERVICES:
        alive = bool(owned(name)) and healthy(name)
        print(name, 'OK' if alive else f'未就绪，查看 .run/{name}.log')
        ok &= alive
    for service in ('db','redis','kafka'):
        process=sp.run([*COMPOSE,'ps','--format','{{.Health}}',service],text=True,capture_output=True)
        state=process.stdout.strip()
        print(service,state or '未运行')
        ok &= state=='healthy'
    if ok:
        print('网关',GATEWAY,'· Java 18740/18744 · Agent 18741 · MySQL 18743 · Redis 18745 · Kafka 18746')
        print('北京时间', json.loads(get(18740, '/api/public/clock'))['now'],
              '· 模型', json.loads(get(18741, '/health'))['mode'])
        print('岩友 http://127.0.0.1:18742/   商家 http://127.0.0.1:18742/merchant/   平台 http://127.0.0.1:18742/platform/')
        print('虚构数据 · 模拟支付 · 各入口登录页及 README.md 可查演示身份')
    return ok


def pidfile(name):
    return RUN / (name+'.pid')


def owned(name):
    if not pidfile(name).exists():
        return None
    pid = int(pidfile(name).read_text())
    if pid<=1:
        return None
    cmd = sp.run(['ps','-ww','-p',str(pid),'-o','command='],capture_output=True,text=True).stdout
    marker = str(VITE)+' preview ' if name=='frontend' else CADDY if name=='gateway' else MARKER
    return pid if marker in cmd else None


def stop(names=None):
    for name in reversed(names or SERVICES):
        if pid:=owned(name):
            os.kill(pid,signal.SIGTERM)
            for _ in range(400):
                if not owned(name):
                    break
                time.sleep(.1)
            else:
                raise SystemExit(f'{name} 尚未退出，请检查 .run/{name}.log')
        pidfile(name).unlink(missing_ok=True)


def ensure_free():
    for port,_,_ in SERVICES.values():
        with socket.socket() as sock:
            if sock.connect_ex(('127.0.0.1',port))==0:
                raise SystemExit(f'端口 {port} 已被占用，未接管外部进程。请检查 ./demo status')


def start(name):
    cmd = SERVICES[name][2]
    log = RUN/(name+'.log')
    env = os.environ.copy()
    env.update(CLIMB_DEMO_LOGIN='true',CLIMBHUB_JAVA_URL=GATEWAY+'/api/',CLIMBHUB_GATEWAY=GATEWAY,
               XDG_CONFIG_HOME=str(RUN/'config'),XDG_DATA_HOME=str(RUN/'data'))
    if name.startswith('backend'):
        env.setdefault('JAVA_TOOL_OPTIONS','-XX:ActiveProcessorCount=3 -Xmx512m')
    if name!='assistant':
        env = {k:v for k,v in env.items() if not k.startswith('CLIMBHUB_MODEL_')}
    with log.open('w') as f:
        p=sp.Popen(cmd, cwd=WEB if name=='frontend' else ROOT, env=env, start_new_session=True,
                   stdin=sp.DEVNULL, stdout=f, stderr=sp.STDOUT)
    pidfile(name).write_text(str(p.pid))
    for _ in range(480):
        if p.poll() is not None:
            break
        if healthy(name):
            if name.startswith('backend'):
                # The SQL ping alone does not initialize MyBatis mappings, Redis or JSON serializers.
                # Boot readiness must include a real public query before the guide's bounded first read.
                begin=time.monotonic()
                page=json.loads(get(SERVICES[name][0],'/api/public/shops?size=5',timeout=20))
                if not isinstance(page,list):
                    raise SystemExit(name+' 公开查询未就绪')
                print(f'{name} 公开查询就绪 {time.monotonic()-begin:.3f}s',flush=True)
            return
        time.sleep(.5)
    raise SystemExit(f'{name} 未就绪，请检查 {log}')


def up():
    doctor()
    stop()
    ensure_free()
    run(*COMPOSE, 'up','-d','--wait')
    run(sys.executable,'infra/caddy.py')
    if not Path(PYTHON).exists():
        run(sys.executable,'-m','venv',str(RUN/'venv'))
    run(PYTHON,'-m','pip','install','--disable-pip-version-check','-q','-r','assistant/requirements.txt')
    run('mvn','-B','-ntp','clean','package')
    # Per-instance lockfile, platform and runtime fingerprint. Always rebuild the TypeScript bundle.
    deps=hashlib.sha256((WEB/'package-lock.json').read_bytes()+(WEB/'package.json').read_bytes()
                        +output('node','-p','process.version+process.arch+process.platform').encode()).hexdigest()
    installed=RUN/'npm-installed'
    if not VITE.exists() or not installed.exists() or installed.read_text()!=deps:
        run('npm','ci','--no-audit','--no-fund',cwd=WEB)
        installed.write_text(deps)
    run('npm','run','build',cwd=WEB)
    for name in SERVICES:
        start(name)
    if not status():
        raise SystemExit(1)


def reset():
    stop()
    ensure_free()
    # Only named volumes of this specific Compose project.
    run(*COMPOSE,'down','--volumes')
    up()


def verify_offline():
    if not status():
        raise SystemExit(1)
    if json.loads(get(18741,'/health'))['mode']!='offline':
        raise SystemExit('回归禁止调用真实模型')
    if not __debug__ or os.getenv('PYTHONOPTIMIZE'):
        raise SystemExit('请启用 Python 断言')
    run(PYTHON,'-m','unittest','discover','-s','assistant','-v')
    run(PYTHON,'-m','assistant','smoke')
    run(PYTHON,'evidence/agent/regression.py')
    run(PYTHON,'evidence/agent/evaluate.py','--output',str(RUN/'original.json'))
    run(PYTHON,'-m','evidence.agent.round3')
    for probe in ('consent','context'):
        result=sp.check_output([PYTHON,'-m','evidence.agent.'+probe],text=True).strip()
        json.loads(result)
        (RUN/(probe+'.json')).write_text(result+'\n',encoding='utf-8')
        print('PASS',probe,flush=True)


def concurrency(capture=False):
    run(PYTHON,'-m','pip','install','-q','-r','experiments/requirements.txt')
    run(PYTHON,'tests/market.py')
    if capture:
        run(sys.executable,'evidence/verification/observe.py')
    for name in ('backend2','backend'):
        stop([name])
        start(name)
    run(PYTHON,'tests/market.py','--restart-check')


def restart_stack():
    run(sys.executable,'tests/persistence.py','before')
    stop()
    run(*COMPOSE,'stop')
    run(*COMPOSE,'up','-d','--wait')
    for name in SERVICES:
        start(name)
    if not status():
        raise SystemExit('整栈重启未就绪')
    run(sys.executable,'tests/persistence.py','after')
    run(PYTHON,'tests/market.py','--restart-check')


def verify():
    run('mvn','-B','-ntp','failsafe:integration-test','failsafe:verify')
    verify_offline()
    run(sys.executable,'tests/visibility.py')
    run('npm','run','e2e',cwd=WEB)
    run('node','product.e2e.mjs',cwd=WEB)
    run('node','events.e2e.mjs',cwd=WEB)
    run(sys.executable,'tests/desk.py')
    for script in ('tests/schedule.py','tests/governance.py','tests/commerce.py'):
        run(sys.executable,script)
    run('node','revision.e2e.mjs',cwd=WEB)
    concurrency(capture=os.getenv('CAPTURE')=='1')
    run(sys.executable,'tests/reconcile.py')
    restart_stack()
    print('PASS · 端到端验收已完成。测试会留下业务记录，使用 ./demo reset --yes 恢复初始演示。')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    rebuild={'reset','test','concurrency','perf','faults','eval','soak'}
    parser.add_argument('command',choices=sorted(rebuild|{'up','down','doctor','status','logs','live'}))
    parser.add_argument('--yes',action='store_true',help='确认清空本参考项目专用卷并重建虚构数据')
    args=parser.parse_args()
    cmd=args.command
    if cmd=='doctor':
        doctor()
    elif cmd=='status':
        if not status():
            sys.exit(1)
    elif cmd=='logs':
        for name in SERVICES:
            log=RUN/(name+'.log')
            if log.exists():
                print(name,flush=True)
                run('tail','-n','20',str(log))
        run(*COMPOSE,'logs','--tail','8')
    elif cmd=='live':
        if not healthy('gateway'):
            raise SystemExit('请先 ./demo up')
        os.environ['CLIMBHUB_JAVA_URL']=GATEWAY+'/api/'
        run(PYTHON,'-m','assistant','live')
    elif cmd=='up':
        os.environ['CLIMB_LAB']='false'
        up()
    elif cmd=='down':
        stop()
        run(*COMPOSE,'stop')
    elif cmd in rebuild:
        if not args.yes:
            parser.error('此操作会清空 ClimbHub Reference 的 MySQL / Kafka 专用卷并重建虚构数据，请加 --yes')
        if not __debug__ or os.getenv('PYTHONOPTIMIZE'):
            parser.error('请启用 Python 断言')
        doctor()
        os.environ['CLIMB_LAB']='true' if cmd in ('faults','perf','soak') else 'false'
        if cmd!='reset':
            os.environ.update(CLIMB_TIME='2026-06-10T10:00',CLIMBHUB_MODEL_MODE='offline',
                              CLIMBHUB_JAVA_URL=GATEWAY+'/api/',CLIMB_CACHE_ENABLED='true')
        reset()
        if cmd=='test':
            verify()
        elif cmd=='eval':
            verify_offline()
        elif cmd=='concurrency':
            concurrency()
        elif cmd in ('perf','faults','soak'):
            run(PYTHON,'-m','pip','install','-q','-r','experiments/requirements.txt')
            if cmd=='soak':
                run(PYTHON,'experiments/soak.py')
            elif cmd=='perf':
                with (RUN/'discovery-after.json').open('w') as out:
                    sp.run([PYTHON,'tests/discovery_capacity.py','--variant','after'],stdout=out,check=True)
                run(PYTHON,'tests/member_capacity.py','--variant','after','--output',str(RUN/'member-after.json'))
                run(PYTHON,'experiments/hotspot.py')
                run(PYTHON,'experiments/database.py','--generate')
                run(PYTHON,'experiments/database.py','--events-only')
                run(PYTHON,'tests/flash_benchmark.py','--extended')
                run(PYTHON,'experiments/delivery.py')
                run(PYTHON,'experiments/reads.py')
            else:
                run(PYTHON,'experiments/assistant_faults.py')
                run(PYTHON,'experiments/coherence.py')
                run(PYTHON,'experiments/faults.py')
            run(sys.executable,'tests/reconcile.py')
            print('已完成隔离实验，结果位于 evidence/performance。请用 ./demo up 退出实验模式。')


if __name__=='__main__':
    try:
        main()
    except sp.CalledProcessError as error:
        sys.exit(f'{error.cmd[0]} 失败，退出码 {error.returncode}。请检查上方输出和 ./demo doctor')
    except FileNotFoundError as error:
        sys.exit(f'缺少依赖或文件 {error.filename}，请参阅 README.md')
