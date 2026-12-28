-- Explicitly saved user settings only. No chat transcript, wallet or authorization.
CREATE TABLE guide_preferences (
    account_id BIGINT PRIMARY KEY,
    profile JSON NOT NULL,
    updated_at DATETIME(6) NOT NULL,
    FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE
);
