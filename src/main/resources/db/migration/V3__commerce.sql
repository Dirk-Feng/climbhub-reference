-- A product is an offer by one selling shop. Its live scope can change.
CREATE TABLE products (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    shop_id BIGINT NOT NULL,
    name VARCHAR(64) NOT NULL,
    type ENUM('SINGLE','COUNT','TIME') NOT NULL,
    price INT NOT NULL CHECK (price BETWEEN 1 AND 999999),
    uses INT,
    days INT NOT NULL CHECK (days BETWEEN 1 AND 3650),
    enabled BOOLEAN NOT NULL,
    CONSTRAINT fk_product_shop FOREIGN KEY (shop_id) REFERENCES shops(id),
    CHECK ((type = 'TIME' AND uses IS NULL) OR
           (type = 'SINGLE' AND uses IS NOT NULL AND uses = 1) OR
           (type = 'COUNT' AND uses IS NOT NULL AND uses BETWEEN 1 AND 1000))
) ENGINE=InnoDB;

CREATE TABLE product_scope (
    product_id BIGINT NOT NULL,
    shop_id BIGINT NOT NULL,
    PRIMARY KEY(product_id,shop_id),
    FOREIGN KEY (product_id) REFERENCES products(id),
    FOREIGN KEY (shop_id) REFERENCES shops(id)
) ENGINE=InnoDB;

CREATE TABLE members (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    org_id BIGINT NOT NULL,
    consumer_id BIGINT NOT NULL,
    joined_at DATETIME(6) NOT NULL,
    FOREIGN KEY (org_id) REFERENCES orgs(id),
    FOREIGN KEY (consumer_id) REFERENCES accounts(id),
    UNIQUE (org_id, consumer_id),
    UNIQUE (id, consumer_id)
) ENGINE=InnoDB;

-- Each row is a successful, simulated payment. No partial purchase is committed.
CREATE TABLE orders (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    member_id BIGINT NOT NULL,
    consumer_id BIGINT NOT NULL,
    request_id VARCHAR(80) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    product_id BIGINT NOT NULL,
    shop_id BIGINT NOT NULL,
    name VARCHAR(64) NOT NULL,
    type ENUM('SINGLE','COUNT','TIME') NOT NULL,
    price INT NOT NULL,
    uses INT,
    days INT NOT NULL,
    purchased_at DATETIME(6) NOT NULL,
    FOREIGN KEY (member_id,consumer_id) REFERENCES members(id,consumer_id),
    FOREIGN KEY (product_id) REFERENCES products(id),
    FOREIGN KEY (shop_id) REFERENCES shops(id),
    UNIQUE (consumer_id, request_id)
) ENGINE=InnoDB;

-- Exactly one shared balance per order. activate_by and card_scope never change.
CREATE TABLE cards (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    order_id BIGINT NOT NULL UNIQUE,
    remaining INT CHECK (remaining IS NULL OR remaining >= 0),
    activate_by DATETIME(6) NOT NULL,
    activated_at DATETIME(6),
    FOREIGN KEY (order_id) REFERENCES orders(id)
) ENGINE=InnoDB;
CREATE TABLE card_scope (
    card_id BIGINT NOT NULL,
    shop_id BIGINT NOT NULL,
    PRIMARY KEY(card_id,shop_id),
    FOREIGN KEY (card_id) REFERENCES cards(id),
    FOREIGN KEY (shop_id) REFERENCES shops(id)
) ENGINE=InnoDB;

CREATE TABLE visits (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    card_id BIGINT NOT NULL,
    shop_id BIGINT NOT NULL,
    operator_id BIGINT NOT NULL,
    request_id VARCHAR(80) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    used_at DATETIME(6) NOT NULL,
    FOREIGN KEY (card_id,shop_id) REFERENCES card_scope(card_id,shop_id),
    FOREIGN KEY (shop_id) REFERENCES shops(id),
    FOREIGN KEY (operator_id) REFERENCES accounts(id),
    UNIQUE (card_id,request_id),
    UNIQUE (operator_id,request_id)
) ENGINE=InnoDB;

-- Reversals leave the visit intact. Its shop and card are always obtained from visits.
CREATE TABLE reversals (
    visit_id BIGINT PRIMARY KEY,
    operator_id BIGINT NOT NULL,
    reversed_at DATETIME(6) NOT NULL,
    reason VARCHAR(200) NOT NULL,
    FOREIGN KEY (visit_id) REFERENCES visits(id),
    FOREIGN KEY (operator_id) REFERENCES accounts(id)
) ENGINE=InnoDB;

CREATE TABLE reviews (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    visit_id BIGINT NOT NULL UNIQUE,
    discipline ENUM('BOULDER','ROPE') NOT NULL,
    level VARCHAR(16) NOT NULL,
    tags JSON NOT NULL,
    body VARCHAR(300) NOT NULL,
    hidden BOOLEAN NOT NULL DEFAULT FALSE,
    created_at DATETIME(6) NOT NULL,
    FOREIGN KEY (visit_id) REFERENCES visits(id)
) ENGINE=InnoDB;
