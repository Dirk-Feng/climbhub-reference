-- created_at 对应演示付款时刻，无法和真实 UTC 回执相减。旧行保留 NULL，避免虚构历史时延。
ALTER TABLE sale_events ADD COLUMN enqueued_at DATETIME(6) NULL;
