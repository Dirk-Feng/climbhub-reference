"""Test with a new fictional, isolated third organization. No change to the four sample logins."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
from urllib.parse import urlencode
from common import api, login, db
from market_lab import request

suffix=uuid4().hex[:10]
password='Test-'+suffix
platform=login('platform')
org=api('/platform/orgs',dict(name='测试主体'+suffix,ownerName='水杉',username='o'+suffix),platform)
oid=org['id']
def entities():
    return next(o for o in api('/platform/orgs',token=platform) if o['id']==oid)

def change(credentials):
    user=credentials['username']
    tmp=login(user,credentials['password'])
    assert api('/me',token=tmp)['mustChange']
    api('/manage/shops',token=tmp,status=403)
    api('/password',dict(oldPassword=credentials['password'],newPassword=password),tmp)
    api('/me',token=tmp,status=401)
    api('/login',dict(username=user,password=credentials['password']),status=401)
    return login(user,password)

def issue(account,token,secret=password,status=200):
    return api(f'/accounts/{account}/reset',dict(password=secret),token,status)

owner=change(org)
assert api('/manage/shops',token=owner)==[]
owner_id=entities()['ownerId']
details=dict(name='临时岩馆',brand='',city='临城市',address='演示街 12 号',lat=30.31,lng=120.15)
newshop=details|dict(orgId=oid,username='s'+suffix)
api('/platform/shops',newshop,owner,403)
sid=api('/platform/shops',newshop,platform)['id']
public=f'/public/shops/{sid}'
manage=f'/manage/shops/{sid}'
platform_shop=f'/platform/shops/{sid}'
assert not entities()['shops'][0]['published']
assert entities()['shops'][0]['city']=='临城'
api(public,status=404)
account=entities()['shops'][0]['accountId']
issue(account,owner,status=400)
issue(account,platform,'Climb123!',403)
issue(11,owner,status=403)
issue(account,login('owner1'),'Climb123!',403)
api(manage+'/appoint',dict(staffId=1),owner,403)
staff=api('/manage/staff',{'name':'第一任'},owner)['id']
api(manage+'/appoint',dict(staffId=staff),owner)
assert not entities()['shops'][0]['enabled']
issue(account,owner,'wrong',403)
manager=change(issue(account,owner))
assert api('/me',token=manager)['id']==account
api('/manage/staff',dict(name='无权限'),manager,403)
api('/manage/shops/1/schedule',token=manager,status=403)
api('/platform/audit',token=owner,status=403)
old_row=next(r for r in api('/platform/audit',token=platform) if r['actorId']==account)
assert old_row['name']=='第一任'
successor=api('/manage/staff',dict(name='第二任'),owner)['id']
api(manage+'/appoint',dict(staffId=successor),owner)
api('/me',token=manager,status=401)
api('/login',dict(username=newshop['username'],password=password),status=401)
manager=change(issue(account,owner))
assert api('/me',token=manager)['id']==account
assert next(r for r in api('/platform/audit',token=platform) if r['id']==old_row['id'])==old_row
old=manager
manager=change(issue(account,owner))
api('/me',token=old,status=401)
print('PASS separate staff / appointment / grant, same shop account, revocation, forced change, historical audit name')

api(platform_shop+'/publish',dict(published=True),owner,403)
api(platform_shop+'/profile',details|dict(notice='节日全天开放',intro='测试',facilities=['淋浴']),platform)
api(platform_shop+'/publish',dict(published=True),platform)
assert api(public)['status']=='UNKNOWN'
assert db(f"SELECT city FROM shops WHERE id={sid}")=='临城'
for variant in ('临城','临城市'):
    result=api('/public/shops?'+urlencode(dict(city=variant)))
    assert [s['id'] for s in result]==[sid] and result[0]['city']=='临城'
print('PASS city canonicalized on platform registration, correction and indexed public lookup')

def snapshot():
    return api(manage+'/schedule',token=manager)
def write(route,body,token,status=200):
    version=snapshot()['version']
    return api(manage+route+f'?expectedVersion={version}',body,token,status)

wall=write('/walls',dict(name='西墙',sport='抱石',style='仰角'),manager)
event=write('/events',dict(start='2026-06-11T08:00',end='2026-06-11T09:00',reason='检修'),owner)
assert api(public+'/calendar?month=2026-06')[10]['status']=='UNKNOWN'
def at(instant):
    return api(public+'?at=2026-06-'+instant)
write('/rules',dict(day=3,hours=['09:00-12:00','15:00-02:00']),manager)
write('/rules',dict(day=4,hours=[]),manager)
assert at('10T12:00')['status']=='CLOSED' and at('10T15:00')['status']=='OPEN'
assert at('11T01:59')['status']=='OPEN' and at('11T02:00')['status']=='CLOSED'
write('/rules',dict(date='2026-06-11',hours=['13:00-14:00']),manager)
assert at('11T00:00')['status']=='CLOSED' and at('11T13:00')['status']=='OPEN'
write('/rules/remove',dict(date='2026-06-11'),manager)
assert at('11T00:00')['status']=='OPEN'
write('/rules',dict(day=3,hours=['24:00-01:00']),manager,400)
print('PASS unknown schedule, partial closure, split shift, overnight spill, special date replaces carry, announcement ignored')

# A real stale read on each node followed by two independent POSTs. The winner is deliberately unspecified.
before=snapshot()
assert before['version']==request(18744,manage+'/schedule',owner)[2]['version']
edits=[dict(day=3,hours=['09:00-12:00','13:00-22:00']),dict(day=3,hours=['09:00-23:00'])]
gate=Barrier(2,timeout=15)
def submit(i):
    gate.wait()
    return request((18740,18744)[i],manage+f"/rules?expectedVersion={before['version']}",(owner,manager)[i],edits[i])
with ThreadPoolExecutor(2) as pool:
    results=list(pool.map(submit,(0,1)))
assert {result[0] for result in results}=={18740,18744}
codes=[result[1] for result in results]
assert sorted(codes)==[200,409],codes
winner=edits[codes.index(200)]['hours']
after=snapshot()
assert after['version']==before['version']+1
assert next(r['hours'] for r in after['rules'] if r['day']==3)==winner
assert db(f"SELECT hours FROM schedule_rules WHERE shop_id={sid} AND rule_key='3'")==','.join(winner)
for port in (18740,18744):
    assert request(port,public,manager)[2]['hours']==[h.replace('-','–') for h in winner]
# Stale writes cannot modify the child rows, scheduling version or audit log.
special=dict(date='2026-06-11',hours=['13:00-14:00'])
write('/rules',special,owner)
latest=snapshot()
def audit_count():
    return db(f"SELECT COUNT(*) FROM audit WHERE actor_id IN ({account},{owner_id})")
audits=audit_count()
for route,body in [('/rules',special|dict(hours=[])),('/rules/remove',dict(date=special['date'])),
                   ('/walls',dict(id=wall['id'],name='旧名称',sport='抱石',style='旧样式')),
                   ('/walls',dict(name='重复墙',sport='难度',style='重复')),
                   ('/events',dict(start='2026-06-12T09:00',end='2026-06-12T10:00',reason='旧安排')),
                   ('/events',dict(wallId=wall['id'],start='2026-06-12T09:00',end='2026-06-12T10:00',reason='旧换线')),
                   (f"/events/{event['id']}/remove",{})]:
    api(manage+route+f"?expectedVersion={after['version']}",body,manager,409)
assert latest==snapshot() and audits==audit_count()
write('/rules/remove',dict(date=special['date']),owner)
# The weekly allowance is 16 segments. The incoming spill adds a seventeenth displayed range.
write('/rules',dict(day=3,hours=['15:00-02:00']),manager)
slots=[f'{hour:02}:00-{hour:02}:30' for hour in range(3,19)]
write('/rules',dict(day=4,hours=slots),manager)
assert at('11T01:00')['hours']==['00:00–02:00']+[h.replace('-','–') for h in slots]
write('/rules',special,owner)
assert at('11T01:00')['hours']==['13:00–14:00']
write('/rules/remove',dict(date=special['date']),owner)
write(f"/events/{event['id']}/remove",{},manager)
restored=snapshot()
write('/rules',dict(day=4,hours=slots+['19:00-20:00']),manager,400)
write(f"/events/{event['id']}/remove",{},manager,404)
assert restored==snapshot()
print('PASS owner/manager CAS on two JVMs',codes,'version',before['version'],'->',after['version'],
      'stale mutations refused, audit unchanged, invalid edits rolled back, carry 17 -> special 1')

def state(active):
    api(f'/platform/orgs/{oid}/state',dict(active=active),platform)
def private():
    for path in [public,public+'/calendar?month=2026-06',f'/shops/{sid}/products',f'/shops/{sid}/reviews']:
        api(path,status=404)
    assert not any(s['id']==sid for s in api('/public/shops'))
api(platform_shop+'/publish',dict(published=False),platform)
private()
api(platform_shop+'/publish',dict(published=True),platform)
state(False)
private()
api(platform_shop+'/publish',dict(published=True),platform,400)
for t in [owner,manager]:
    api('/me',token=t,status=401)
issue(owner_id,platform,'Climb123!',403)
state(True)
private()
for user in [org['username'],newshop['username']]:
    api('/login',dict(username=user,password=password),status=401)
owner=change(issue(owner_id,platform,'Climb123!'))
assert not api('/manage/shops',token=owner)[0]['enabled']
manager=change(issue(account,owner))
assert not api('/manage/shops',token=manager)[0]['published']
assert password not in db('SELECT detail FROM audit')
state(False)
print('PASS suspension removes visibility and logins, hierarchical recovery does not publish, secrets absent from audit')
