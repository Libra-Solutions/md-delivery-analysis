-- People allowed to sign in to the web app, and their sessions.
CREATE TABLE IF NOT EXISTS app_user (
    email TEXT PRIMARY KEY,          -- stored lower case
    password_hash TEXT NOT NULL,     -- scrypt$n$r$p$salt_hex$hash_hex
    is_admin INTEGER NOT NULL DEFAULT 0,
    must_change_password INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);
CREATE TABLE IF NOT EXISTS app_session (
    token_hash TEXT PRIMARY KEY,     -- sha256 of the cookie value; the value itself is never stored
    email TEXT NOT NULL REFERENCES app_user (email) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS app_session_email ON app_session (email);
