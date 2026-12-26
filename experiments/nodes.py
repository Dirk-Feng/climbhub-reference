"""Operations scoped to PIDs written and verified by ./demo. No remote target option."""
import os
from pathlib import Path
import runpy
import signal
import subprocess
from bench import ROOT,wait
from market_lab import request

demo=runpy.run_path(str(ROOT/'demo'))
gateway=18749
instances={18740:'backend',18744:'backend2'}
def ensure_lab():
    assert __debug__ and os.environ.get('CLIMB_LAB')=='true'
    assert all(demo['owned'](n) and demo['healthy'](n) for n in (*instances.values(),'gateway'))
    assert os.getenv('CLIMBHUB_MODEL_MODE','offline')=='offline'

def compose(*args,stdin=None):
    return subprocess.run([*demo['COMPOSE'],*args],input=stdin,capture_output=True,
                          text=True,check=True,timeout=130).stdout.strip()

def kill(port):
    name=instances[port]
    pid=demo['owned'](name)
    assert pid and demo['healthy'](name)
    os.kill(pid,signal.SIGKILL)
    wait(lambda:not demo['owned'](name),10)

def restart(port,cache=True):
    name=instances[port]
    demo['stop']([name])
    os.environ['CLIMB_CACHE_ENABLED']='true' if cache else 'false'
    demo['start'](name)

def fetch(path,token='',body=None,port=gateway,status=200):
    node,code,result=request(port,path,token,body)
    if code!=status:
        raise AssertionError((path,code,str(result.get('message',''))[:80]))
    return result

def metrics(token):
    return {p:fetch('/platform/metrics',token,port=p) for p in instances}

def diff(before,after):
    return {k:sum(after[i][k]-before[i][k] for i in after) for k in next(iter(after.values())) if k!='instance'}

def pay(lab,i,req):
    p=lab.product
    reply=fetch('/pay',lab.users[i%len(lab.users)],dict(productId=p['id'],price=p['price'],revision=p['revision'],requestId=req))
    assert not reply['replay']
    return reply['card']['orderId']
