CREATE TABLE sale_events (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    order_id BIGINT NOT NULL, kind ENUM('NOTICE','REPORT') NOT NULL,
    routing_key BIGINT NOT NULL,
    trace_id VARCHAR(36) NOT NULL,
    created_at DATETIME(6) NOT NULL,
    status ENUM('PENDING','SENT','DONE','DEAD') NOT NULL DEFAULT 'PENDING',
    attempts INT NOT NULL DEFAULT 0,
    retry_at DATETIME(6) NOT NULL,
    failure VARCHAR(96) NOT NULL DEFAULT '',
    UNIQUE (order_id,kind),
    INDEX dispatch(status,retry_at,id),
    INDEX trace(trace_id),
    FOREIGN KEY(order_id) REFERENCES orders(id)
);
-- Separate from the outbox to distinguish producer progress from durable business effects.
CREATE TABLE event_receipts (
    event_id BIGINT PRIMARY KEY, instance VARCHAR(12) NOT NULL, received_at DATETIME(6) NOT NULL,
    FOREIGN KEY(event_id) REFERENCES sale_events(id)
);
CREATE TABLE notices (
    id BIGINT AUTO_INCREMENT PRIMARY KEY, consumer_id BIGINT NOT NULL, order_id BIGINT UNIQUE NOT NULL,
    title VARCHAR(80) NOT NULL, body VARCHAR(200) NOT NULL, created_at DATETIME(6) NOT NULL,
    seen BOOLEAN NOT NULL DEFAULT FALSE, INDEX inbox(consumer_id,id),
    FOREIGN KEY(order_id) REFERENCES orders(id)
);
CREATE TABLE daily_sales (
    shop_id BIGINT NOT NULL, sales_day DATE NOT NULL, n BIGINT NOT NULL, amount BIGINT NOT NULL,
    PRIMARY KEY(shop_id,sales_day), FOREIGN KEY(shop_id) REFERENCES shops(id)
);
INSERT INTO daily_sales SELECT shop_id,DATE(purchased_at),COUNT(*),SUM(price) FROM orders GROUP BY shop_id,DATE(purchased_at);
-- Populated by the opt-in local fault harness only. No public write route.
CREATE TABLE lab_switches (
    point VARCHAR(32) PRIMARY KEY, port INT, event_id BIGINT
);
