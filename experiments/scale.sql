-- Run only against the ClimbHub Reference Compose project. Never modify the application schema.
DROP DATABASE IF EXISTS climbhub_reference_perf;
CREATE DATABASE climbhub_reference_perf;
GRANT SELECT ON climbhub_reference_perf.* TO 'reference_app'@'%';
USE climbhub_reference_perf;
CREATE TABLE digit (d INT PRIMARY KEY);
INSERT INTO digit VALUES(0),(1),(2),(3),(4),(5),(6),(7),(8),(9);
CREATE TABLE seq (n INT PRIMARY KEY);
INSERT INTO seq SELECT 1+a.d+10*b.d+100*c.d+1000*d.d+10000*e.d FROM digit a,digit b,digit c,digit d,digit e;
CREATE TABLE orgs LIKE climbhub_reference.orgs;
CREATE TABLE shops LIKE climbhub_reference.shops;
CREATE TABLE accounts LIKE climbhub_reference.accounts;
CREATE TABLE members LIKE climbhub_reference.members;
CREATE TABLE products LIKE climbhub_reference.products;
CREATE TABLE orders LIKE climbhub_reference.orders;
CREATE TABLE cards LIKE climbhub_reference.cards;
CREATE TABLE card_scope LIKE climbhub_reference.card_scope;
CREATE TABLE reversals LIKE climbhub_reference.reversals;
CREATE TABLE visits LIKE climbhub_reference.visits;
CREATE TABLE reviews LIKE climbhub_reference.reviews;
CREATE TABLE schedule_rules LIKE climbhub_reference.schedule_rules;
CREATE TABLE events LIKE climbhub_reference.events;
CREATE TABLE walls LIKE climbhub_reference.walls;
INSERT INTO orgs VALUES(1,'隔离实验主体',1);
INSERT INTO shops(id,org_id,name,city,address,lat,lng,published)
SELECT n,1,CONCAT('岩馆',n),CONCAT('测试城',n%10),'虚构街道',29+n/800,120+n/900,1 FROM seq WHERE n<=1000;
INSERT INTO accounts(id,username,name,role)
SELECT n,CONCAT('test',n),CONCAT('虚构岩友',n),'USER' FROM seq WHERE n<=10000;
INSERT INTO members SELECT id,1,id,'2025-06-01' FROM accounts;
INSERT INTO products(id,shop_id,name,type,price,uses,days,enabled,sold)
SELECT id,id,'单次票','SINGLE',60+id%35,1,1,1,100 FROM shops;
INSERT INTO orders(id,member_id,consumer_id,request_id,product_id,shop_id,name,type,price,uses,days,purchased_at)
SELECT n,IF(n<=10000,1,1+(n-1)%10000),IF(n<=10000,1,1+(n-1)%10000),n,
  IF(n<=20000,1,1+(n-1)%1000),IF(n<=20000,1,1+(n-1)%1000),'单次票','SINGLE',
  60+IF(n<=20000,1,1+(n-1)%1000)%35,1,1,TIMESTAMPADD(MINUTE,n*5,'2025-06-01') FROM seq;
INSERT INTO cards SELECT id,id,IF(id%2=0,0,1),purchased_at+INTERVAL 30 DAY,
    IF(id%2=0,purchased_at+INTERVAL 1 HOUR,NULL) FROM orders;
UPDATE products p JOIN (SELECT product_id, COUNT(*) n FROM orders GROUP BY product_id) t
ON p.id=t.product_id SET p.sold=t.n;
INSERT INTO card_scope SELECT id,shop_id FROM orders;
INSERT INTO card_scope SELECT id,1+shop_id%1000 FROM orders;
INSERT INTO visits(id,card_id,shop_id,operator_id,request_id,used_at,member_id)
SELECT id,id,shop_id,1,request_id,purchased_at+INTERVAL 1 HOUR,member_id FROM orders WHERE id%2=0;
INSERT INTO reversals SELECT id,1,used_at+INTERVAL 1 MINUTE,'模拟操作纠正' FROM visits WHERE id%10=0;
UPDATE cards SET remaining=1,activated_at=NULL WHERE id%10=0;
INSERT INTO reviews SELECT id,id,'BOULDER','V3',JSON_ARRAY('平衡'),'体验样本',0,used_at FROM visits WHERE id%4=0;
INSERT INTO walls SELECT id,id,'东区','抱石','平衡' FROM shops;
INSERT INTO schedule_rules SELECT id,d+1,'10:00-22:00' FROM shops,digit WHERE d<7;
INSERT INTO events SELECT n,1+(n-1)%1000,1+(n-1)%1000,
  TIMESTAMPADD(DAY,n DIV 1000,'2026-01-01 10:00'),TIMESTAMPADD(DAY,n DIV 1000,'2026-01-01 12:00'),'换线'
  FROM seq WHERE n<=20000;
ANALYZE TABLE card_scope,reversals,orders,visits,shops,events,schedule_rules;
-- 两类事件共 200,000 行，保留少量失败与发送中状态。只用于排序实验，绝不交给真实消费者。
CREATE TABLE sale_events LIKE climbhub_reference.sale_events;
INSERT INTO sale_events(order_id,kind,routing_key,trace_id,created_at,status,retry_at)
SELECT o.id,t.kind,IF(t.kind='REPORT',o.shop_id,o.consumer_id),CONCAT('sample-',o.id),
       o.purchased_at,CASE WHEN o.id%5003=0 THEN 'DEAD' WHEN o.id%7=0 THEN 'SENT' ELSE 'DONE' END,
       o.purchased_at
FROM orders o CROSS JOIN (SELECT 'NOTICE' AS kind UNION ALL SELECT 'REPORT') t;
ANALYZE TABLE sale_events;
