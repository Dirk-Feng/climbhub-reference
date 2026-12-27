"""Public facts change immediately after a scoped merchant update."""
from common import api,login

shop=login('shop1')
path='/manage/shops/1'
event=dict(wallId=1,start="2026-06-12T12:00",end="2026-06-12T14:00",reason="换线")
def get(time,until=''):
    return api('/public/shops/1?at=2026-06-12T'+time+('&until=2026-06-12T'+until if until else ''))
def write(route,body,token=shop,status=200):
    version=api(path+'/schedule',token=shop)['version']
    return api(path+route+f'?expectedVersion={version}',body,token,status)
def add(**changes):
    return write('/events',event|changes)['id']
def remove(key):
    write(f'/events/{key}/remove',{})

for actor in ['shop2','owner2','platform','user1']:
    write('/events',event,login(actor),403)
write('/events',event|{'wallId':3},shop,403)
api('/manage/shops/4/schedule',token=shop,status=403)
assert api('/public/shops?km=2&maxPrice=88&open=true')[0]['id']==1
assert get('12:00')['walls'][0]['status']=='OPEN'
key=add()
try:
    gym=get('12:00')
    assert gym['status']=='OPEN' and [w['status'] for w in gym['walls']]==['RESET','OPEN']
    assert get('11:00','12:00')['walls'][0]['status']=='OPEN'
    assert get('11:00','12:01')['walls'][0]['status']=='RESET'
    assert get('14:00')['walls'][0]['status']=='OPEN'
    closure=add(wallId=None,start='2026-06-12T13:00',end='2026-06-12T15:00')
    try:
        assert get('14:00')['status']=='CLOSED'
        assert get('15:00')['status']=='OPEN'
    finally:
        remove(closure)
finally:
    remove(key)
assert get('12:00')['walls'][0]['status']=='OPEN'
print('PASS shop/owner/platform/user isolation, targeted reset, [start,end), overlapping closure, restoration')
