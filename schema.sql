CREATE TABLE IF NOT EXISTS ns_users (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
 password_hash TEXT NOT NULL, session_version INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL, avatar_id TEXT NOT NULL DEFAULT 'avatar-01'
);
CREATE TABLE IF NOT EXISTS ns_scans (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES ns_users(id) ON DELETE CASCADE,
 request_id TEXT NOT NULL, name TEXT NOT NULL, brand TEXT NOT NULL,
 classification TEXT NOT NULL, created_at TEXT NOT NULL, payload TEXT NOT NULL,
 thumbnail TEXT, UNIQUE(user_id, request_id)
);
CREATE INDEX IF NOT EXISTS ns_scans_owner_date ON ns_scans(user_id, created_at DESC);
CREATE TABLE IF NOT EXISTS ns_auth_limits (
 bucket TEXT PRIMARY KEY, attempts INTEGER NOT NULL, expires INTEGER NOT NULL
);
