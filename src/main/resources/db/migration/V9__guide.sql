-- One short-lived, session-bound summary, never raw messages, balances or business facts.
CREATE TABLE guide_threads (
    digest CHAR(64) PRIMARY KEY,
    owner_digest CHAR(64),
    summary JSON NOT NULL,
    revision BIGINT NOT NULL DEFAULT 0,
    expires_at DATETIME(6) NOT NULL,
    FOREIGN KEY (owner_digest) REFERENCES sessions(digest) ON DELETE CASCADE,
    INDEX guide_expiry (expires_at)
);
-- Personal capabilities are separate from login tokens and cannot authenticate write APIs.
CREATE TABLE guide_grants (
    digest CHAR(64) PRIMARY KEY,
    thread_digest CHAR(64) NOT NULL,
    expires_at DATETIME(6) NOT NULL,
    FOREIGN KEY (thread_digest) REFERENCES guide_threads(digest) ON DELETE CASCADE,
    INDEX grant_expiry (expires_at)
);
