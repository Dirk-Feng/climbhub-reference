"""Cache consistency, cross-node revocation and Redis loss with a dedicated test tenant."""
from concurrent.futures import ThreadPoolExecutor
from bench import db,metadata,save,wait
from common import login
from market_lab import Lab,key,request,claim,buy_path
from nodes import compose,diff,ensure_lab,fetch,metrics

def verify(lab):
    platform=login('platform')
    evidence=dict(meta=metadata())
    base=f'/manage/shops/{lab.shop}'
    detail=f'/public/shops/{lab.shop}'
    def change(path,body):
        version=fetch(base+'/schedule',lab.shopper,port=18744)['version']
        return fetch(base+path+f'?expectedVersion={version}',lab.shopper,body,port=18740)
    def read(_=None):
        return fetch(detail,port=18744)
    for i in range(8):
        fetch('/login','',dict(username=lab.tag,password='wrong'),port=(18740,18744)[i%2],status=401)
    fetch('/login','',dict(username=lab.tag.upper(),password='wrong'),port=18740,status=429)
    assert fetch('/me',lab.shopper,port=18744)['shopId']==lab.shop
    outsider=login('user2')
    fetch('/logout',outsider,{},port=18744)
    fetch('/me',outsider,port=18740,status=401)
    evidence['auth']='8 wrong across nodes, 429 case variant, logout B revokes A'
    change('/rules',dict(day=3,hours=['09:00-21:00']))
    assert read()['status']=='OPEN'
    wall=change('/walls',dict(name='模拟墙',sport='抱石',style='静态'))['id']
    assert read()['walls'][0]['status']=='OPEN'
    event=dict(wallId=wall,start='2026-06-10T09:30',end='2026-06-10T11:00',reason='即时换线')
    with ThreadPoolExecutor(6) as pool:
        outstanding=[pool.submit(read) for _ in range(18)]
        eid=change('/events',event)['id']
        after=list(pool.map(read,range(24)))
    status=after[0]['walls'][0]['status']
    assert status!='OPEN' and all(r['walls'][0]['status']==status for r in after)
    evidence['window']=dict(racing=[f.result()['walls'][0]['status'] for f in outstanding],afterCommit=[r['walls'][0]['status'] for r in after])
    change(f'/events/{eid}/remove',{})
    assert read()['walls'][0]['status']=='OPEN'
    close=change('/events',event|{'wallId':None})['id']
    assert read()['status']=='CLOSED'
    change(f'/events/{close}/remove',{})
    assert read()['minPrice']==60
    lab.product=lab.merch('/products',lab.product|dict(price=72))
    assert read()['minPrice']==72
    assert not fetch('/public/shops?maxPrice=70&lat=0&lng=0&km=1',port=18744)
    evidence['price']=[60,72]
    version=db(f'SELECT schedule_version FROM shops WHERE id={lab.shop}')
    cache_key=f'chref:demo:plan:v1:{lab.shop}:{version}'
    def redis(*args):
        return compose('exec','-T','redis','redis-cli',*args)
    evidence['ttl']=int(redis('ttl',cache_key))
    assert 0<evidence['ttl']<=240
    redis('set',cache_key,'null','EX','10')
    before=metrics(platform)
    assert read()['status']=='OPEN'
    assert diff(before,metrics(platform))['cacheBypass']>=1
    redis('del',cache_key)
    campaign=lab.campaign(stock=1)
    before=metrics(platform)
    compose('stop','redis')
    try:
        for node in (18740,18744):
            assert fetch(detail,port=node)['minPrice']==72
            fetch('/platform/events',lab.shopper,port=node,status=403)
            fetch('/me',outsider,port=node,status=401)
        path=buy_path(campaign)
        attempt=claim(campaign)
        result=fetch(path,lab.users[0],attempt,port=18740)
        assert fetch(path,lab.users[0],attempt,port=18744)['replay']
        fetch(path,lab.users[1],claim(campaign),port=18744,status=409)
        assert db(f"SELECT sold FROM campaigns WHERE id={campaign['id']}")=='1'
        evidence['outage']=dict(order=result['card']['orderId'],sold=1,counters=diff(before,metrics(platform)))
        assert evidence['outage']['counters']['cacheBypass']>=2
    finally:
        compose('up','-d','--wait','redis')
    before=metrics(platform)
    def reconnected():
        assert read()['minPrice']==72
        return diff(before,metrics(platform))['cacheHits']>0
    wait(reconnected,30)
    fetch(f'/platform/shops/{lab.shop}/publish',platform,dict(published=False),port=18740)
    fetch(detail,port=18744,status=404)
    fetch(f'/platform/shops/{lab.shop}/publish',platform,dict(published=True),port=18740)
    assert read()['minPrice']==72
    fetch(f'/platform/orgs/{lab.org}/state',platform,dict(active=False),port=18740)
    fetch(detail,port=18744,status=404)
    fetch('/me',lab.shopper,port=18744,status=401)
    fetch(base+'/events',lab.shopper,event,port=18744,status=401)
    evidence['revoked']='Redis restored, cache hit, unpublish 404, org inactive 404, session 401 on B'
    save('coherence.json',evidence)
    print('PASS shared login, cache invalidation, concurrent refresh, Redis outage, stock/replay and organization revocation')

if __name__=='__main__':
    ensure_lab()
    with Lab(2) as lab:
        verify(lab)
