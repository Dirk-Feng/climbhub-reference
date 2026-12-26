ALTER TABLE shops ADD COLUMN schedule_version BIGINT NOT NULL DEFAULT 1,
 ADD INDEX city_search(city,published,id);
ALTER TABLE events ADD INDEX shop_events(shop_id,start_at,end_at);
ALTER TABLE products ADD INDEX shop_price(shop_id,enabled,price);
ALTER TABLE members ADD INDEX org_members(org_id,id);
ALTER TABLE orders ADD INDEX sales_page(shop_id,id,price),
 ADD INDEX consumer_history(consumer_id,id), ADD INDEX member_history(member_id,id);
ALTER TABLE visits ADD INDEX checkins(shop_id,id), ADD INDEX first_visit(card_id,used_at);
ALTER TABLE reviews ADD INDEX visibility(hidden,visit_id);
ALTER TABLE sessions ADD INDEX expiry(expires_at);
ALTER TABLE audit ADD COLUMN trace_id VARCHAR(36), ADD INDEX by_trace(trace_id);
CREATE TABLE login_budget (
  bucket CHAR(64) PRIMARY KEY,
  window_start DATETIME NOT NULL,
  attempts INT NOT NULL, INDEX by_age(window_start)
);
