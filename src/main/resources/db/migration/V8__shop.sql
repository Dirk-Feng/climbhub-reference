-- Ordinary offers and promotions each own a dedicated inventory pool, measured in tickets.
ALTER TABLE products
    ADD COLUMN hidden BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN stock INT,
    ADD COLUMN sold INT NOT NULL DEFAULT 0,
    ADD CONSTRAINT ck_product_balance CHECK (sold >= 0 AND (stock IS NULL OR stock >= sold)),
    ADD KEY ix_product_listing (hidden,enabled,id);
UPDATE products p JOIN (SELECT product_id, COUNT(*) n FROM orders GROUP BY product_id) o ON o.product_id=p.id
SET p.sold=o.n;

CREATE TABLE campaigns (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    product_id BIGINT NOT NULL,
    title VARCHAR(64) NOT NULL,
    price INT NOT NULL CHECK (price BETWEEN 1 AND 999999),
    starts DATETIME NOT NULL,
    ends DATETIME NOT NULL,
    stock INT NOT NULL CHECK (stock BETWEEN 1 AND 1000000),
    sold INT NOT NULL DEFAULT 0,
    per_user INT NOT NULL CHECK (per_user BETWEEN 1 AND 20),
    revision BIGINT NOT NULL DEFAULT 1,
    enabled BOOLEAN NOT NULL,
    hidden BOOLEAN NOT NULL DEFAULT FALSE,
    -- Only the isolated performance fixture sets DIRECT. Never selectable via HTTP.
    strategy ENUM('GUARDED','DIRECT') NOT NULL DEFAULT 'GUARDED',
    CHECK (sold >= 0 AND sold <= stock),
    CHECK (starts < ends),
    FOREIGN KEY (product_id) REFERENCES products(id),
    UNIQUE (id,product_id),
    INDEX ix_campaign_listing (hidden,enabled,id),
    INDEX ix_campaign_product (product_id,id)
) ENGINE=InnoDB;

ALTER TABLE orders
    ADD COLUMN campaign_id BIGINT,
    ADD COLUMN campaign_title VARCHAR(64),
    ADD COLUMN quota_no INT,
    ADD CONSTRAINT ck_campaign_order CHECK (
        (campaign_id IS NULL AND quota_no IS NULL AND campaign_title IS NULL) OR
        (campaign_id IS NOT NULL AND quota_no IS NOT NULL AND quota_no BETWEEN 1 AND 20 AND campaign_title IS NOT NULL)
    ),
    ADD CONSTRAINT fk_order_campaign FOREIGN KEY (campaign_id,product_id) REFERENCES campaigns(id,product_id),
    ADD UNIQUE KEY uk_campaign_buyer_slot (campaign_id,consumer_id,quota_no),
    ADD KEY ix_sale_by_date (shop_id,purchased_at,price),
    ADD KEY ix_all_sale_by_date (purchased_at,price);
ALTER TABLE visits ADD KEY ix_use_by_date (shop_id,used_at), ADD KEY ix_all_use_by_date (used_at);

INSERT INTO campaigns(id,product_id,title,price,starts,ends,stock,per_user,enabled) VALUES
(1,1,'云栖晨光 · 双馆首攀特惠',59,'2026-06-10 09:00','2026-06-10 12:00',10,1,TRUE),
(2,5,'江湾夏日 · 次卡限量抢',299,'2026-06-10 12:00','2026-06-12 20:00',30,1,TRUE),
(3,3,'云栖月卡 · 早鸟礼遇',399,'2026-06-01 08:00','2026-06-10 09:00',15,1,TRUE);
