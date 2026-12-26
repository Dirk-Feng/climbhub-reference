-- A slot is unique within (campaign, consumer). Pin its upper bound to the actual campaign limit.
-- This guards against a missed application check and makes changing the limit after sale impossible.
ALTER TABLE campaigns ADD UNIQUE KEY campaign_limit (id,product_id,per_user);
ALTER TABLE orders ADD COLUMN quota_limit INT;
UPDATE orders o JOIN campaigns c ON c.id=o.campaign_id SET o.quota_limit=c.per_user;
ALTER TABLE orders
    ADD CONSTRAINT fk_order_limit FOREIGN KEY (campaign_id,product_id,quota_limit)
        REFERENCES campaigns(id,product_id,per_user),
    ADD CONSTRAINT ck_order_limit CHECK (
        (campaign_id IS NULL AND quota_limit IS NULL) OR
        (campaign_id IS NOT NULL AND quota_limit IS NOT NULL AND quota_no <= quota_limit)
    );
