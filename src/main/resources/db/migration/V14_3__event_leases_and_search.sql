-- Monotonic fencing token. Existing attempts remain an operational counter.
ALTER TABLE sale_events
    ADD COLUMN lease_version BIGINT NOT NULL DEFAULT 0,
    ADD INDEX ix_event_state (status,id),
    ADD INDEX ix_event_kind (kind,needs_replay,id),
    ADD INDEX ix_event_created (created_at,id);

-- Namespaced Kafka topics may exceed V12's 60-character limit.
ALTER TABLE message_rejections MODIFY channel VARCHAR(249) NOT NULL;
