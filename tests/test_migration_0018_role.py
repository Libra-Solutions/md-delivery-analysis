import shutil
import sqlite3

import pytest

from delivery_analysis.store import app_users, db
from tests.schema import LATEST_SCHEMA

USERS = (("a@corp.example", 1, "admin"), ("b@corp.example", 0, "viewer_all"), ("c@corp.example", 0, "viewer_qa"))


def _at_0017(tmp_path):
    d = tmp_path / "mig"
    d.mkdir()
    for p in db.MIGRATIONS_DIR.glob("[0-9][0-9][0-9][0-9]_*.sql"):
        if int(p.name[:4]) <= 17:
            shutil.copy(p, d / p.name)
    conn = db.connect(tmp_path / "t.sqlite")
    assert db.migrate(conn, d) == 17
    for email, is_admin, role in USERS:
        conn.execute(
            "INSERT INTO app_user (email, password_hash, is_admin, role, must_change_password, created_at, "
            "last_login_at) VALUES (?, 'h', ?, ?, 0, '2026-01-01T00:00:00Z', '2026-01-02T00:00:00Z')",
            (email, is_admin, role))
    conn.execute("INSERT INTO app_session VALUES ('t', 'b@corp.example', '2026-01-01T00:00:00Z', '2099-01-01T00:00:00Z')")
    return conn


def _dump(conn, table):
    return [dict(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY 1")]


def test_migration_keeps_rows_and_roles(tmp_path):
    conn = _at_0017(tmp_path)
    users, sessions = _dump(conn, "app_user"), _dump(conn, "app_session")
    assert db.migrate(conn) == LATEST_SCHEMA
    assert _dump(conn, "app_user") == users
    assert _dump(conn, "app_session") == sessions
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master")}
    assert "app_session_email" in names
    assert not {n for n in names if n.endswith(("_new", "_old", "_keep"))}
    # sessions still follow their user
    conn.execute("DELETE FROM app_user WHERE email = 'b@corp.example'")
    assert _dump(conn, "app_session") == []
    conn.close()


def test_check_rejects_unknown_role(tmp_path):
    conn = _at_0017(tmp_path)
    db.migrate(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE app_user SET role = 'x'")
    conn.close()


def test_set_role_delivery(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    db.migrate(conn)
    app_users.add_user(conn, "d@corp.example")
    app_users.set_role(conn, "d@corp.example", "viewer_delivery")
    user = app_users.get_user(conn, "d@corp.example")
    assert (user["role"], user["is_admin"]) == ("viewer_delivery", 0)
    conn.close()


def test_migration_drops_orphan_sessions(tmp_path):
    # A user deleted with foreign keys off (the sqlite3 shell default) leaves a session behind.
    conn = _at_0017(tmp_path)
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute(
        "INSERT INTO app_session VALUES ('o', 'gone@corp.example', '2026-01-01T00:00:00Z', '2099-01-01T00:00:00Z')")
    conn.execute("PRAGMA foreign_keys=ON")
    assert db.migrate(conn) == LATEST_SCHEMA
    assert [r["token_hash"] for r in _dump(conn, "app_session")] == ["t"]
    conn.close()
