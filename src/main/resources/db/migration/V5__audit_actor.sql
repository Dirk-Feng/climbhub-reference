-- A shop login survives manager reassignment. Keep the operator name at event time.
ALTER TABLE audit ADD COLUMN actor_name VARCHAR(80);
UPDATE audit t JOIN accounts a ON t.actor_id=a.id SET t.actor_name=a.name;
ALTER TABLE audit MODIFY actor_name VARCHAR(80) NOT NULL;
