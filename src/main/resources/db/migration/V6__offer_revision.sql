-- Quote changes include scope and validity even when price is unchanged.
ALTER TABLE products ADD COLUMN revision BIGINT NOT NULL DEFAULT 1;
