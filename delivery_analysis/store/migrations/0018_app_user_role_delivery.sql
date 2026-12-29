-- Add the viewer_delivery role. SQLite cannot alter a CHECK, so app_user is rebuilt.
-- Dropping app_user would cascade-delete every session (foreign keys are on, and cannot be switched off inside the
-- migration's transaction), so the sessions are set aside and app_session is recreated as 0016 defined it.
CREATE TABLE app_session_keep AS SELECT token_hash, email, created_at, expires_at FROM app_session;
DROP TABLE app_session;

CREATE TABLE app_user_new (
    email TEXT PRIMARY KEY,          -- stored lower case
    password_hash TEXT NOT NULL,     -- scrypt$n$r$p$salt_hex$hash_hex
    is_admin INTEGER NOT NULL DEFAULT 0,
    must_change_password INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    last_login_at TEXT,
    role TEXT NOT NULL DEFAULT 'viewer_all'
        CHECK (role IN ('admin', 'viewer_all', 'viewer_qa', 'viewer_delivery'))
);
INSERT INTO app_user_new (email, password_hash, is_admin, must_change_password, created_at, last_login_at, role)
    SELECT email, password_hash, is_admin, must_change_password, created_at, last_login_at, role FROM app_user;
DROP TABLE app_user;
ALTER TABLE app_user_new RENAME TO app_user;

CREATE TABLE app_session (
    token_hash TEXT PRIMARY KEY,     -- sha256 of the cookie value; the value itself is never stored
    email TEXT NOT NULL REFERENCES app_user (email) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
INSERT INTO app_session (token_hash, email, created_at, expires_at)
    SELECT token_hash, email, created_at, expires_at FROM app_session_keep
    WHERE email IN (SELECT email FROM app_user);  -- an orphan (deleted with foreign keys off) would stop the migration
DROP TABLE app_session_keep;
CREATE INDEX app_session_email ON app_session (email);
