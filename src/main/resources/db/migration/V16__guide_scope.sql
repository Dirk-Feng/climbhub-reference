-- Never let a V1 count-only capability read the wider V2 wallet projection.
ALTER TABLE guide_threads ADD version TINYINT NOT NULL DEFAULT 1;
