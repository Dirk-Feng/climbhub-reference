INSERT INTO products(id,shop_id,name,type,price,uses,days,enabled) VALUES
(1,1,'双馆畅攀 · 单次票','SINGLE',88,1,1,1),
(2,1,'双馆通用 · 5 次卡','COUNT',368,5,90,1),
(3,1,'云栖畅攀 · 月卡','TIME',498,NULL,30,1),
(4,2,'江湾畅攀 · 单次票','SINGLE',98,1,1,1),
(5,2,'江湾限定 · 5 次卡','COUNT',398,5,60,1),
(6,3,'北岸畅攀 · 单次票','SINGLE',118,1,1,1),
(7,4,'远峰畅攀 · 单次票','SINGLE',128,1,1,1);
INSERT INTO product_scope VALUES (1,1),(1,2),(2,1),(2,2),(3,1),(4,2),(5,2),(6,3),(7,4);

INSERT INTO members(id,org_id,consumer_id,joined_at) VALUES (1,1,101,'2026-06-09 12:00:00');
INSERT INTO orders(id,member_id,consumer_id,request_id,product_id,shop_id,name,type,price,uses,days,purchased_at)
SELECT 1,1,101,'seed-jiangwan',id,shop_id,name,type,price,uses,days,'2026-06-09 12:00:00' FROM products WHERE id=5;
INSERT INTO cards(id,order_id,remaining,activate_by) VALUES (1,1,5,'2026-07-09 12:00:00');
INSERT INTO card_scope VALUES (1,2);
