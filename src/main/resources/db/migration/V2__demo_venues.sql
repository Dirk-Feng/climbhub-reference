-- Fictional accounts and venues for local use only
INSERT INTO orgs VALUES (1,'岚坡运动（演示 A）',1),(2,'石屿体育（演示 B）',1);
INSERT INTO staff VALUES (1,1,'顾河'),(2,1,'夏安'),(3,1,'俞叶'),(4,2,'文溪');
INSERT INTO shops VALUES
(1,1,'山序 · 云栖馆','山序','杭州','云栖街 17 号 · 2F',30.256,120.151,'淋浴,储物柜,租鞋,咖啡','自然光洒进缓板区，适合慢慢打磨脚法。','抱石区已完成本周换线，欢迎来试。',1,1),
(2,1,'山序 · 江湾馆','山序','杭州','江湾路 26 号 · 1F',30.237,120.185,'淋浴,储物柜,租鞋,停车场','沿江的双层攀岩空间，垂壁与绳攀分区。','首次到店请先在前台完成安全说明。',1,2),
(3,1,'野径 · 北岸馆','野径','杭州','北岸巷 3 号 · B1',30.30,120.14,'储物柜,租鞋','专注力量与耐力的训练空间。','进馆请更换室内鞋。',1,3),
(4,2,'山序 · 远峰馆','山序','杭州','远峰大道 8 号',30.219,120.201,'淋浴,停车场','开阔的高墙与丰富的立体造型。','自带装备请先检查。',1,4);
SET @demo_hash = '$2b$10$R51jGCz55WCy5QL/NXSdb.h6lV0mShHjAIsqEOM7kZrld9BAaCj2q';
INSERT INTO accounts(id,username,name,role,org_id,shop_id,password_hash) VALUES
(1,'platform','平台值班员','PLATFORM',NULL,NULL,@demo_hash),
(2,'owner1','周辰','OWNER',1,NULL,@demo_hash),(3,'owner2','陈北','OWNER',2,NULL,@demo_hash),
(11,'shop1','顾河','SHOP',1,1,@demo_hash),(12,'shop2','夏安','SHOP',1,2,@demo_hash),
(13,'shop3','俞叶','SHOP',1,3,@demo_hash),(14,'shop4','文溪','SHOP',2,4,@demo_hash),
(101,'user1','林小满','USER',NULL,NULL,NULL),(102,'user2','陆青','USER',NULL,NULL,NULL);
INSERT INTO walls VALUES
(1,1,'晨光缓板','抱石','垂壁、缓板、平衡'),(2,1,'天井高墙','难度','直壁、先锋'),
(3,2,'潮汐垂壁','抱石','垂壁、平衡'),(4,2,'江面','难度','顶绳、先锋'),
(5,3,'浪尖','抱石','大仰角、力量'),(6,4,'飞瀑','难度','顶绳、速度');
INSERT INTO schedule_rules
SELECT s.id, d.n,'09:00-22:00' FROM shops s CROSS JOIN
(SELECT 1 n UNION SELECT 2 UNION SELECT 3 UNION SELECT 4 UNION SELECT 5 UNION SELECT 6 UNION SELECT 7) d;
INSERT INTO events(shop_id,wall_id,start_at,end_at,reason) VALUES
(1,1,'2026-06-08 09:00','2026-06-08 18:00','缓板换线'),
(2,3,'2026-05-15 10:00','2026-05-15 12:00','抱石换线'),
(3,NULL,'2026-06-16 12:00','2026-06-16 18:00','场馆维护');
