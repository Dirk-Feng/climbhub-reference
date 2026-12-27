"""Unpublishing must remove a site from every public path, including the personal guide."""
from common import api,login
from uuid import uuid4

platform=login('platform')
user=login('user1')
ask=dict(message='杭州，明天下午，抱石 V3，预算100元以内，最近换线优先。')
private=ask|dict(history=[ask['message']],message='如果只去我现有次卡能用的馆呢？',consent=True)

def publish(shop, enabled):
    api(f'/platform/shops/{shop}/publish',dict(published=enabled),platform)

assert api('/chat',ask)['shopId']==1 and api('/chat',private,user)['shopId']==2
publish(1,False)
try:
    assert api('/chat',ask)['shopId']==2
    api('/pay',dict(productId=1,price=88,revision=1,requestId=uuid4().hex),user,404)
finally:
    publish(1,True)
publish(2,False)
try:
    assert 2 not in [s['id'] for s in api('/public/shops')]
    assert all(2 not in p['shopIds'] for p in api('/shops/1/products'))
    response=api('/chat',private,user)
    assert response['shopId'] is None and '江湾' not in response['answer']
    assert response['trace']['status']=='ok' and '本人次卡不可用' in response['answer']
finally:
    publish(2,True)
assert api('/chat',private,user)['shopId']==2
print('PASS unpublished locations absent from public/authorized recommendations, shared catalog and new sales')
