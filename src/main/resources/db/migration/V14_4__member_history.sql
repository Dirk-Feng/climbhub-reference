-- A visit belongs to the immutable order owner. Avoid scanning all the member's cards,
-- joining all their visits and sorting before every page. Deploy after draining V1 writers.
ALTER TABLE visits ADD COLUMN member_id BIGINT INVISIBLE;
UPDATE visits v JOIN cards c ON c.id=v.card_id JOIN orders o ON o.id=c.order_id
SET v.member_id=o.member_id;
ALTER TABLE visits
    MODIFY COLUMN member_id BIGINT NOT NULL INVISIBLE,
    ADD INDEX ix_member_visit (member_id,id),
    ADD FOREIGN KEY (member_id) REFERENCES members(id);
