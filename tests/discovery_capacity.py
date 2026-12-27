"""Run only through the instance-scoped V1.1 driver, on one revision at a time."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
from urllib.parse import urlencode
from urllib.request import urlopen
from uuid import uuid4

from common import api, db


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def setup(tag, city, owner, manager):
    return tuple(map(int, db(f"""
        START TRANSACTION;
        INSERT INTO orgs(name) VALUES('找馆实验 {tag}');
        SET @org=LAST_INSERT_ID();
        INSERT INTO staff(org_id,name) VALUES(@org,'演示店长');
        SET @manager=LAST_INSERT_ID();
        INSERT INTO shops(org_id,name,city,address,lat,lng,published,facilities)
        WITH RECURSIVE nums(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM nums WHERE i<25)
        SELECT @org,CONCAT('高山攀岩中心 · 演示馆 ',i),'{city}','试验路',30.25,120.16,1,'租鞋' FROM nums;
        SET @first=(SELECT MIN(id) FROM shops WHERE org_id=@org);
        UPDATE shops SET manager_id=@manager WHERE id=@first;
        INSERT INTO accounts(username,name,role,org_id) VALUES('{tag}_owner','演示负责人','OWNER',@org);
        INSERT INTO sessions VALUES('{digest(owner)}',LAST_INSERT_ID(),UTC_TIMESTAMP()+INTERVAL 10 MINUTE);
        INSERT INTO accounts(username,name,role,org_id,shop_id)
        VALUES('{tag}_shop','演示店长','SHOP',@org,@first);
        INSERT INTO sessions VALUES('{digest(manager)}',LAST_INSERT_ID(),UTC_TIMESTAMP()+INTERVAL 10 MINUTE);
        INSERT INTO products(shop_id,name,type,price,uses,days,enabled)
        WITH RECURSIVE nums(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM nums WHERE i<11)
        SELECT s.id,CONCAT('单次票 ',i),'SINGLE',50+i,1,1,1 FROM shops s CROSS JOIN nums WHERE s.org_id=@org;
        INSERT INTO product_scope
        SELECT p.id,s.id FROM products p JOIN shops selling ON selling.id=p.shop_id
        JOIN shops s ON selling.org_id=s.org_id WHERE selling.org_id=@org;
        COMMIT;
        SELECT @org,@first,COUNT(DISTINCT p.shop_id),COUNT(DISTINCT p.id),COUNT(*)
        FROM product_scope ps JOIN products p ON p.id=ps.product_id
        JOIN shops s ON s.id=p.shop_id WHERE s.org_id=@org;
    """).split()))


def measure(variant, city, first, org, owner, manager):
    before = variant == 'before'
    path = '/public/shops?' + urlencode(dict(city=city, size=25, page=1))
    with urlopen('http://127.0.0.1:18740/api' + path, timeout=45) as response:
        assert not response.headers.get('Content-Encoding')
        raw = response.read()
        more = response.headers.get('X-Has-More')
        trace = response.headers.get('X-Request-Id')
        instance = response.headers.get('X-Instance')
    rows = json.loads(raw)
    ids = [item['id'] for item in rows]
    assert len(rows) == 25 and ids == sorted(set(ids)) and ids[0] == first
    assert all(item['minPrice'] == 51 and item['city'] == city for item in rows)
    bound = 256 * 1024
    assert (len(raw) > bound) == before, len(raw)
    detail = api(f'/public/shops/{first}')
    assert len(detail['products']) == 11
    assert all(product['shopIds'] == ids for product in detail['products'])
    dropped = set(detail) - set(rows[0])
    assert dropped == (set() if before else {'products', 'intro', 'notice'})
    assert rows[0] == {k: v for k, v in detail.items() if k not in dropped}
    if not before:
        assert more == 'false'
        assert api(f'/public/shops/{first}?summary=true') == rows[0]
        assert api('/public/shops?' + urlencode(dict(city=city+'市', size=25))) == rows

    # Independent sessions read the same snapshot before either writes. V1 ignores expectedVersion.
    manage = f'/manage/shops/{first}'
    latest = api(manage + '/schedule', token=owner)
    assert latest == api(manage + '/schedule', token=manager)
    assert latest.get('version') == (None if before else 1)
    path = manage + '/rules?expectedVersion=1'
    lunch = ['09:00-12:00', '13:00-22:00']
    late = ['09:00-23:00']
    code1, _ = api(path, dict(day=3, hours=lunch), owner, (200,))
    code2, _ = api(path, dict(day=3, hours=late), manager, (200, 409))
    version, hours, audits = db(f"""
        SELECT s.schedule_version,r.hours,
               (SELECT COUNT(*) FROM audit a JOIN accounts u ON u.id=a.actor_id WHERE u.org_id={org})
        FROM shops s JOIN schedule_rules r ON r.shop_id=s.id WHERE s.id={first} AND r.rule_key='3';
    """).split()
    assert (code2, int(version), hours.split(','), int(audits)) == (
        (200, 3, late, 2) if before else (409, 2, lunch, 1))
    return dict(variant=variant, instance=instance, trace=trace, shops=25, products=275,
                scopes=6875, listBytes=len(raw), guideLimitBytes=bound, exceedsLimit=len(raw)>bound,
                droppedFields=sorted(dropped), hasMoreHeader=more, minPrice=rows[0]['minPrice'],
                detailProducts=len(detail['products']), scopePerProduct=len(detail['products'][0]['shopIds']),
                schedule=dict(readVersion=latest.get('version'), ownerStatus=code1, managerStatus=code2,
                              storedHours=hours, finalVersion=int(version), audits=int(audits)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--variant', required=True, choices=('before', 'after'))
    args = parser.parse_args()
    assert os.environ.get('CH_RUNTIME_ROOT') == str(Path(__file__).resolve().parents[1])
    assert db('SELECT DATABASE()') == 'climbhub_reference'
    assert api('/public/clock')['fixed']
    tag = 'v' + uuid4().hex[:10]
    city = '临城' + tag
    owner, manager = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    org, first, shops, products, scopes = setup(tag, city, owner, manager)
    try:
        assert (shops, products, scopes) == (25, 275, 6875)
        result = measure(args.variant, city, first, org, owner, manager)
    finally:
        check = db(f"""
            START TRANSACTION;
            UPDATE orgs SET active=0 WHERE id={org} AND name='找馆实验 {tag}';
            UPDATE shops SET published=0 WHERE org_id={org};
            UPDATE accounts SET enabled=0 WHERE org_id={org};
            DELETE s FROM sessions s JOIN accounts a ON a.id=s.account_id WHERE a.org_id={org};
            COMMIT;
            SELECT o.active,SUM(s.published) FROM orgs o JOIN shops s ON o.id=s.org_id
            WHERE o.id={org} GROUP BY o.active;
        """)
        assert check.split() == ['0', '0']
    print(json.dumps(result | dict(fixtureActive=False), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
