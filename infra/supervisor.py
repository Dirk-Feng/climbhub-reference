#!/usr/bin/env python3
"""Local-only supervisor for this checkout. Requires Python 3.11+."""
import argparse
from datetime import datetime, timedelta
from urllib.parse import urlencode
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
    env=os.environ.copy()
    if args[:4]!=(PYTHON,'-m','assistant','live'):
        env.pop('CLIMBHUB_MODEL_KEY',None)
    sp.run(args, cwd=cwd, check=True,env=env)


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
    mode = (RUN/'mode').read_text() if (RUN/'mode').exists() else 'up'
    names = list(SERVICES) if mode=='up' else mode.split()[1:]
    for name in names:
        alive = bool(owned(name)) and healthy(name)
        print(name, 'OK' if alive else f'未就绪，查看 .run/{name}.log')
        ok &= alive
    for service in ('db','redis','kafka'):
        process=sp.run([*COMPOSE,'ps','--format','{{.Health}}',service],text=True,capture_output=True)
        state=process.stdout.strip()
        print(service,state or '未运行')
        ok &= state=='healthy'
    if mode!='up':
        print('轻量模式',mode,'· MySQL 18743 · Redis 18745 · Kafka 18746')
        if mode.startswith('dev'):
            print('IDEA 后端未托管，需自行启停 · 18740', '响应正常' if healthy('backend') else '未响应')
        return ok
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


def prepare_query(port, path):
    # One repeat for a read-only startup timeout. Keep the first failure visible.
    try:
        return json.loads(get(port,path,timeout=20))
    except TimeoutError:
        print(port,'启动只读查询超时，重试一次',flush=True)
        return json.loads(get(port,path,timeout=20))


def start(name, *, retry_connection=True, api=GATEWAY):
    cmd = SERVICES[name][2]
    log = RUN/(name+'.log')
    env = os.environ.copy()
    env.update(CLIMB_DEMO_LOGIN='true',CLIMBHUB_JAVA_URL=api+'/api/',CLIMBHUB_GATEWAY=api,
               XDG_CONFIG_HOME=str(RUN/'config'),XDG_DATA_HOME=str(RUN/'data'))
    if name.startswith('backend'):
        # Local demo shares its CPU budget with a second JVM, Docker and the request driver.
        env.setdefault('JAVA_TOOL_OPTIONS','-XX:ActiveProcessorCount=2 -Xms256m -Xmx512m -XX:TieredStopAtLevel=1'
                       +f' -Xlog:gc,safepoint:file=.run/{name}-gc.log:utctime,uptimemillis:filecount=3,filesize=4M')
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
                page=prepare_query(SERVICES[name][0],'/api/public/shops?size=5')
                if not isinstance(page,list):
                    raise SystemExit(name+' 公开查询未就绪')
                print(f'{name} 公开查询就绪 {time.monotonic()-begin:.3f}s',flush=True)
            return
        time.sleep(.5)
    # Retry only a terminated startup process with a positively identified transient DB error.
    # Never repeat migrations on validation errors, in-flight business requests or a live JVM.
    if name.startswith('backend') and retry_connection and p.poll() is not None:
        raw=log.read_text(errors='replace')
        if ('FlywaySqlUnableToConnectToDbException' in raw and
                ('Communications link failure' in raw or 'SQLTransientConnectionException' in raw)):
            previous=log.with_suffix('.connect-failed.log')
            log.replace(previous)
            print(name,'启动时数据库连接失败，保留日志并在两秒后重启一次',previous,flush=True)
            time.sleep(2)
            return start(name,retry_connection=False)
    raise SystemExit(f'{name} 未就绪，请检查 {log}')


def prepare_reads():
    # Read-only readiness. Do not issue a guide grant, run a model or warm any frozen answer.
    for node in ('backend','backend2'):
        port=SERVICES[node][0]
        then=time.monotonic()
        today=datetime.fromisoformat(json.loads(get(port,'/api/public/clock'))['now'])
        at=(today+timedelta(days=1)).replace(hour=15,minute=0,second=0,microsecond=0)
        window=dict(at=at.isoformat(timespec='minutes'),until=(at+timedelta(hours=1)).isoformat(timespec='minutes'))
        page=prepare_query(port,'/api/public/shops?'+urlencode(dict(window,page=1,size=26)))
        if not isinstance(page,list):
            raise SystemExit('找馆摘要未就绪')
        if page:
            path='/api/public/shops/'+str(page[0]['id'])+'?'+urlencode(dict(window,summary='true'))
            if prepare_query(port,path)['id']!=page[0]['id']:
                raise SystemExit('找馆详情未就绪')
        print(node,'日历和摘要读取就绪',round(time.monotonic()-then,3),'s',flush=True)
    for _ in range(2):
        prepare_query(18749,'/api/public/shops?page=1&size=5')


def prepare_assistant():
    if not Path(PYTHON).exists():
        run(sys.executable,'-m','venv',str(RUN/'venv'))
    run(PYTHON,'-m','pip','install','--disable-pip-version-check','-q','-r','assistant/requirements.txt')


def middleware(mode):
    stop()
    ensure_free()
    (RUN/'mode').write_text(mode)
    run(*COMPOSE, 'up','-d','--wait')


def light(mode, guide):
    # No Vite, reverse proxy or second JVM. All three data services stay real.
    names=['backend'] if mode=='single' else []
    if guide:
        names.append('assistant')
    middleware(' '.join([mode,*names]))
    if mode=='single':
        run('mvn','-B','-ntp','clean','package')
        start('backend')
    else:
        path=ROOT/'src/main/resources/application.properties'
        print('IDEA hub.Reference · Program arguments')
        print('--spring.config.location="'+path.as_uri()+'" --demo.login=true --climb.guide.port=18741 --climb.lab=false',
              '--CLIMB_INSTANCE='+os.environ['CLIMB_INSTANCE'])
    if guide:
        prepare_assistant()
        start('assistant',api='http://127.0.0.1:18740')
    if not status():
        raise SystemExit(1)


def up():
    doctor()
    middleware('up')
    run(sys.executable,'infra/caddy.py')
    prepare_assistant()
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
    prepare_reads()
    if not status():
        raise SystemExit(1)


def reset():
    stop()
    ensure_free()
    # Only named volumes of this specific Compose project.
    run(*COMPOSE,'down','--volumes')
    up()


def new_checks(command=None, capture=False):
    from infra.acceptance import Checks as Suite, new_run
    return Suite(run, ROOT, command, new_run(ROOT, command) if command else None, capture)


def require_offline_ready():
    # This precondition runs after a separate MySQL test server exits. Never retry a test case.
    for attempt in range(1,4):
        try:
            if status():
                if json.loads(get(18741,'/health'))['mode']!='offline':
                    raise SystemExit('回归禁止调用真实模型')
                return
        except OSError as exc:
            print('只读就绪检查',type(exc).__name__,flush=True)
        print('未达到离线验收前提，检查轮次',attempt,flush=True)
        if attempt<3:
            time.sleep(2)
    raise SystemExit('离线验收前服务仍未就绪')


def verify_offline(checks):
    checks.check(PYTHON,'-m','unittest','discover','-s','assistant','-v',name='python')
    if not checks.step('offline',require_offline_ready):
        # Do not contact any model or an unverified stack. Leave every unstarted case visible.
        return False
    checks.check(PYTHON,'-m','assistant','smoke',name='smoke')
    checks.check(PYTHON,'evidence/agent/regression.py',name='regression')
    checks.check(PYTHON,'evidence/agent/evaluate.py','--output',str(checks.folder/'original.json'),name='original')
    checks.check(PYTHON,'-m','evidence.agent.round3','--output',str(checks.folder/'round3.json'),name='round3')
    for probe in ('consent','context'):
        def collect():
            result=sp.check_output([PYTHON,'-m','evidence.agent.'+probe],text=True).strip()
            json.loads(result)
            (checks.folder/(probe+'.json')).write_text(result+'\n',encoding='utf-8')
            print('PASS',probe,flush=True)
        checks.step(probe,collect)
    return True


def browser_checks(checks):
    checks.check(sys.executable,'tests/visibility.py',name='visibility')
    checks.check('npm','run','e2e',cwd=WEB,name='browser')
    for feature in ('product','events','payment'):
        checks.check('node',feature+'.e2e.mjs',cwd=WEB,name=feature)
    checks.check(PYTHON,'tests/desk.py',name='desk',needs=('driver-deps',))
    for script in ('schedule','governance','commerce'):
        checks.check(sys.executable,'tests/'+script+'.py',name=script)
    checks.check('node','revision.e2e.mjs',cwd=WEB,name='revision')


def rotate_logs(checks, stage):
    # The JVM supervisor opens its log in write mode on each start.
    for name in SERVICES:
        source=RUN/(name+'.log')
        if source.exists():
            folder=checks.folder/stage
            folder.mkdir(exist_ok=True)
            shutil.copyfile(source,folder/source.name)


def rolling(checks):
    rotate_logs(checks,'before-rolling')
    for name in ('backend2','backend'):
        stop([name])
        start(name)


def concurrency(checks, capture=False):
    checks.check(PYTHON,'tests/purchase_recovery.py',name='purchase',needs=('driver-deps',))
    checks.check(PYTHON,'tests/market.py',name='market')
    if capture:
        for kind, needs in [('metrics',()),('guide-trace',()),('purchase-trace',('browser',)),
                            ('cross-store-trace',('market',))]:
            checks.check(sys.executable,'evidence/verification/observe.py',kind,name=kind,needs=needs)
    checks.check(PYTHON,'tests/redeem_recovery.py',name='redeem',needs=('driver-deps',))
    checks.step('rolling',lambda: rolling(checks))
    checks.check(PYTHON,'tests/market.py','--restart-check',name='market-rolling',needs=('market','rolling'))


def restart_stack(checks):
    rotate_logs(checks,'before-restart')
    stop()
    run(*COMPOSE,'stop')
    run(*COMPOSE,'up','-d','--wait')
    for name in SERVICES:
        start(name)
    prepare_reads()
    if not status():
        raise SystemExit('整栈重启未就绪')


def verify(checks, cmd):
    if cmd=='test':
        for name, folder, pattern in [('http-tests','tests','test_http_sample.py'),
                                      ('driver-tests','tests','test_supervisor.py'),
                                      ('desk-tests','tests','test_desk.py'),
                                      ('gateway-tests','experiments','test_gateway.py')]:
            checks.check(sys.executable,'-m','unittest','discover','-s',folder,'-p',pattern,name=name)
        checks.check('node','--test','browser-lab.test.mjs','payment-recovery.test.mjs','desk-visit.test.mjs','session-switch.test.mjs',cwd=WEB,name='browser-tests')
        checks.check('mvn','-B','-ntp','failsafe:integration-test','failsafe:verify',name='mysql-it')
    if cmd!='concurrency' and not verify_offline(checks):
        return
    if cmd=='eval':
        return
    checks.check(PYTHON,'-m','pip','install','-q','-r','experiments/requirements.txt',name='driver-deps')
    if cmd=='test':
        browser_checks(checks)
    concurrency(checks, capture=cmd=='test' and checks.report['capture'])
    if cmd=='test':
        checks.check(sys.executable,'tests/reconcile.py',name='ledger')
        checks.check(sys.executable,'tests/persistence.py','before',name='snapshot')
        checks.step('restart',lambda: restart_stack(checks))
        checks.check(sys.executable,'tests/persistence.py','after',name='persistence',needs=('snapshot','restart'))
        checks.check(PYTHON,'tests/market.py','--restart-check',name='market-restart',needs=('market','restart'))
        checks.check(sys.executable,'tests/reconcile.py',name='final-ledger',needs=('restart',))


def require_seed_stack():
    if not (RUN/'mode').exists() or (RUN/'mode').read_text()!='up':
        raise SystemExit('定点回归需要双节点 ./demo up 实例')
    require_offline_ready()
    clock=json.loads(get(18740,'/api/public/clock'))
    if not clock['fixed'] or clock['now']!='2026-06-10T10:00:00':
        raise SystemExit('定点回归需要固定演示时钟')


def focused(checks):
    if checks.step('prepare',require_seed_stack):
        checks.check(PYTHON,'-m','pip','install','-q','-r','experiments/requirements.txt',name='driver-deps')
        checks.check(PYTHON,'tests/purchase_recovery.py',name='purchase',needs=('driver-deps',))
        for feature in ('payment','events','product'):
            checks.check('node',feature+'.e2e.mjs',cwd=WEB,name=feature)
        checks.check(PYTHON,'tests/desk.py',name='desk',needs=('driver-deps',))
        checks.check(sys.executable,'tests/reconcile.py',name='ledger')
    checks.finish()


def v2(command, args):
    if command!='mcp':
        prepare_assistant()
    if command in ('rag-models','mcp-test','mcp-install'):
        spec='assistant/rag/requirements.txt' if command=='rag-models' else 'assistant/mcp-requirements.txt'
        run(PYTHON,'-m','pip','install','--disable-pip-version-check','-q','-r',spec)
    if command=='mcp-install':
        return
    if command.startswith('rag-'):
        action={'rag-build':'build','rag-models':'models','rag-eval':'evaluate','rag-query':'query'}[command]
        run(PYTHON,'-m','assistant.rag',action,*args)
    else:
        module={'agent-eval':'arena','agent-eval21':'arena21','local-model':'local_model','mcp-test':'mcp_check','mcp':'mcp_server'}[command]
        # The MCP stdout pipe is reserved for JSON-RPC.
        os.execv(PYTHON,[PYTHON,'-m','assistant.'+module,*args])


def copilot_checks(checks):
    checks.check(PYTHON,'tests/copilot.py','before',name='before',needs=('prepare',))
    checks.step('restart',lambda: restart_stack(checks),needs=('before',))
    checks.check(PYTHON,'tests/copilot.py','after',name='after',needs=('restart',))


def main():
    extensions={'agent-eval','agent-eval21','rag-models','rag-build','rag-eval','rag-query',
                'local-model','mcp-install','mcp-test','mcp'}
    if sys.argv[1:2] and sys.argv[1] in extensions:
        if sys.argv[1]=='mcp' and not Path(PYTHON).exists():
            sys.exit('请先 ./demo mcp-install')
        return v2(sys.argv[1],sys.argv[2:])
    parser=argparse.ArgumentParser(description=__doc__)
    rebuild={'reset','v2-test','test','concurrency','perf','faults','eval','soak','gateway','levels','contention'}
    parser.add_argument('command',choices=sorted(extensions|rebuild|{'journey','v2-check','linkage','recovery','check','dev','single','up','down','doctor','status','logs','live'}))
    parser.add_argument('--yes',action='store_true',help='确认执行写入测试，重建类命令将清空本参考项目专用卷')
    parser.add_argument('--assistant', action='store_true',help='轻量模式额外启动离线助手')
    args=parser.parse_args()
    if args.assistant and args.command not in ('dev','single'):
        parser.error('--assistant 仅用于 dev 或 single')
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
    elif cmd in ('dev','single'):
        os.environ['CLIMB_LAB']='false'
        light(cmd,args.assistant)
    elif cmd=='up':
        os.environ['CLIMB_LAB']='false'
        up()
    elif cmd=='down':
        stop()
        run(*COMPOSE,'stop')
    elif cmd=='journey':
        if not args.yes or not __debug__ or os.getenv('PYTHONOPTIMIZE'):
            parser.error('会建馆、写入订单并核销，请启用断言并加 --yes')
        os.environ['CAPTURE']='1'
        checks=new_checks(cmd,True)
        checks.step('prepare',require_seed_stack)
        checks.check('npm','run','e2e',cwd=WEB,name='browser',needs=('prepare',))
        checks.check(sys.executable,'evidence/verification/observe.py','purchase-trace',
                     name='purchase-trace',needs=('browser',))
        checks.finish()
    elif cmd=='v2-check':
        if not args.yes or not __debug__ or os.getenv('PYTHONOPTIMIZE'):
            parser.error('会写入订单、核销并重启当前实例，请启用断言并加 --yes')
        checks=new_checks(cmd)
        checks.step('prepare',require_seed_stack)
        copilot_checks(checks)
        checks.finish()
    elif cmd in ('linkage','recovery'):
        if not args.yes or not __debug__ or os.getenv('PYTHONOPTIMIZE'):
            parser.error('会临时停止助手，linkage 另写入订单和核销记录，请启用断言并加 --yes')
        require_seed_stack()
        if not owned('assistant'):
            sys.exit('请先启动本实例固定演示栈')
        checks=new_checks(cmd)
        checks.step('prepare',lambda: stop(['assistant']))
        try:
            if cmd=='recovery':
                checks.check(PYTHON,'-m','tests.guide_recovery',name='timeout',needs=('prepare',))
            else:
                checks.check(PYTHON,'tests/linkage.py','outage',name='outage',needs=('prepare',))
        finally:
            if not owned('assistant'):
                checks.step('resume',lambda: start('assistant'))
        if cmd=='linkage':
            checks.check(PYTHON,'tests/linkage.py','exercise',name='exercise',needs=('outage','resume'))
        checks.finish()
    elif cmd=='check':
        if not args.yes or not __debug__ or os.getenv('PYTHONOPTIMIZE'):
            parser.error('定点回归会写入虚构订单并核销，请启用断言并加 --yes')
        os.environ.update(CLIMB_TIME='2026-06-10T10:00',CLIMBHUB_JAVA_URL=GATEWAY+'/api/')
        focused(new_checks(cmd,os.getenv('CAPTURE')=='1'))
    elif cmd in rebuild:
        if not args.yes:
            parser.error('此操作会清空 ClimbHub Reference 的 MySQL / Kafka 专用卷并重建虚构数据，请加 --yes')
        if not __debug__ or os.getenv('PYTHONOPTIMIZE'):
            parser.error('请启用 Python 断言')
        os.environ['CLIMB_LAB']='true' if cmd in ('faults','perf','soak','levels','gateway','contention') else 'false'
        if cmd!='reset':
            os.environ.update(CLIMB_TIME='2026-06-10T10:00',CLIMBHUB_MODEL_MODE='offline',
                              CLIMBHUB_JAVA_URL=GATEWAY+'/api/',CLIMB_CACHE_ENABLED='true')
        if cmd in ('test','eval','concurrency'):
            checks=new_checks(cmd,os.getenv('CAPTURE')=='1')
            def prepare():
                doctor()
                reset()
            if checks.step('prepare',prepare):
                verify(checks,cmd)
            checks.finish()
            print('PASS ·',cmd,'验收已完成。测试会留下业务记录，使用 ./demo reset --yes 恢复初始演示。')
            return
        doctor()
        reset()
        if cmd=='v2-test':
            checks=new_checks(cmd,os.getenv('CAPTURE')=='1')
            checks.step('prepare',require_seed_stack)
            for script in ('e2e:v2','e2e:v21'):
                checks.check('npm','run',script,cwd=WEB,name=script,needs=('prepare',))
            checks.check('node','copilot-v21.e2e.mjs','--arena',cwd=WEB,name='arena',needs=('prepare',))
            copilot_checks(checks)
            checks.finish()
        if cmd in ('perf','faults','soak','levels','gateway','contention'):
            run(PYTHON,'-m','pip','install','-q','-r','experiments/requirements.txt')
            if cmd in ('soak','levels','contention','gateway'):
                script='soak' if cmd=='levels' else cmd
                try:
                    run(PYTHON,'experiments/'+script+'.py',*(['--levels'] if cmd=='levels' else []))
                finally:
                    # Keep a failed driver exit nonzero and independently verify the original database.
                    run(sys.executable,'tests/reconcile.py')
                print('已完成隔离实验，结果位于 evidence/performance。请用 ./demo up 退出实验模式。')
                return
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
