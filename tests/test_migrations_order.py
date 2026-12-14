import re
import shutil
from collections import Counter

from delivery_analysis.store import db
from tests.schema import LATEST_SCHEMA

OLD_APP_USERS = """
CREATE TABLE app_user (
    email TEXT PRIMARY KEY, password_hash TEXT NOT NULL, is_admin INTEGER NOT NULL DEFAULT 0,
    must_change_password INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, last_login_at TEXT
);
CREATE TABLE app_session (
    token_hash TEXT PRIMARY KEY, email TEXT NOT NULL REFERENCES app_user (email) ON DELETE CASCADE,
    created_at TEXT NOT NULL, expires_at TEXT NOT NULL
);
CREATE INDEX app_session_email ON app_session (email);
"""


def test_no_two_migrations_share_a_number():
    numbers = Counter(
        int(m.group(1)) for f in db.MIGRATIONS_DIR.glob("*.sql") if (m := re.match(r"(\d{4})_", f.name))
    )
    assert [n for n, count in numbers.items() if count > 1] == []


def test_app_users_migration_applies_over_tables_a_database_already_has(tmp_path):
    before = tmp_path / "migrations"
    before.mkdir()
    for f in db.MIGRATIONS_DIR.glob("*.sql"):
        if int(f.name[:4]) <= 15:
            shutil.copy(f, before / f.name)
    conn = db.connect(tmp_path / "d.sqlite")
    assert db.migrate(conn, before) == 15
    conn.executescript(OLD_APP_USERS)
    conn.execute(
        "INSERT INTO app_user (email, password_hash, created_at) VALUES ('a@x.example', 'h', '2026-01-01')"
    )
    conn.commit()
    assert db.migrate(conn) == LATEST_SCHEMA
    assert conn.execute("SELECT email FROM app_user").fetchone()["email"] == "a@x.example"
    assert db.migrate(conn) == LATEST_SCHEMA
    conn.close()


def test_app_users_migration_creates_the_tables_on_a_fresh_database(tmp_path):
    conn = db.connect(tmp_path / "d.sqlite")
    assert db.migrate(conn) >= 16
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table','index')")}
    assert {"app_user", "app_session", "app_session_email", "person_merge"} <= names
    conn.close()
