-- Mirror both V3 idempotency domains even for commands which never created a visit.
-- A rejection binds the original payload but can be retried, e.g. after another shop reverses.
CREATE TABLE redemption_attempts (
    operator_id BIGINT NOT NULL,
    request_id VARCHAR(80) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    card_id BIGINT NOT NULL,
    shop_id BIGINT NOT NULL,
    visit_id BIGINT,
    rejection VARCHAR(128),
    cancelled BOOLEAN NOT NULL,
    decided_at DATETIME(6) NOT NULL,
    PRIMARY KEY (operator_id, request_id),
    UNIQUE (card_id, request_id),
    UNIQUE (visit_id),
    FOREIGN KEY (operator_id) REFERENCES accounts(id),
    FOREIGN KEY (card_id, shop_id) REFERENCES card_scope(card_id, shop_id),
    FOREIGN KEY (visit_id) REFERENCES visits(id),
    CHECK (cancelled IN (0,1) AND (visit_id IS NOT NULL) + (rejection IS NOT NULL) + cancelled = 1)
) ENGINE=InnoDB;

-- The reversal is intentionally read from reversals on every lookup.
INSERT INTO redemption_attempts(operator_id,request_id,card_id,shop_id,visit_id,cancelled,decided_at)
SELECT operator_id,request_id,card_id,shop_id,id,FALSE,used_at FROM visits;
