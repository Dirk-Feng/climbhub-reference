-- Never persist broker payloads. An invalid envelope cannot be retried from an outbox row.
CREATE TABLE message_rejections (
  channel VARCHAR(60) NOT NULL, shard INT NOT NULL, position_id BIGINT NOT NULL,
  received_at DATETIME(6) NOT NULL, reason VARCHAR(50) NOT NULL,
  PRIMARY KEY(channel,shard,position_id)
);
