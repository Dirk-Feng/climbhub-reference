"""HTTP tests exercise the packaged Java API and the isolated Compose MySQL."""
import os
from functools import cache
import json
import subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

if os.getenv('CH_RUNTIME_ROOT') != str(Path(__file__).resolve().parents[1]):
    raise SystemExit("请使用 ./demo 的隔离入口执行")

@cache
def mysql_container():
    config = Path(__file__).resolve().parents[1] / 'compose.yaml'
    container = subprocess.check_output(['docker','compose','-p','climbhub-reference','-f',str(config),
                                         'ps','-q','db'],text=True,timeout=20).strip()
    assert container and container.isalnum()
    return container

def db(sql, *, timeout=None):
    return subprocess.run(['docker','exec','-i',mysql_container(),'sh','-c',
        'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot --default-character-set=utf8mb4 -NB climbhub_reference'],
        input=sql, capture_output=True, text=True, check=True, timeout=timeout).stdout.strip()

def api(path, data=None, token=None, status=200):
    headers={'Content-Type':'application/json'}
    if token:
        headers['Authorization']='Bearer '+token
    req=Request('http://127.0.0.1:18740/api'+path, None if data is None else json.dumps(data).encode(),headers)
    try:
        r=urlopen(req,timeout=35)
    except HTTPError as exc:
        r=exc
    with r:
        result=json.load(r)
        multiple = isinstance(status, tuple)
        assert r.status in (status if multiple else (status,)), (path, r.status, status, result.get('message') if isinstance(result,dict) else '')
        return (r.status, result) if multiple else result

def login(username,password='Climb123!'):
    return api('/login',{'username':username,'password':password})['token']
