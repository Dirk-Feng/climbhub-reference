-- 平台默认页按失败优先、同组新事件在前。失败与否只有两个分组，按 status 排序会打乱其他状态的时间顺序。
ALTER TABLE sale_events
    ADD COLUMN needs_replay TINYINT GENERATED ALWAYS AS (status='DEAD') VIRTUAL,
    ADD INDEX ix_event_priority (needs_replay,id);
