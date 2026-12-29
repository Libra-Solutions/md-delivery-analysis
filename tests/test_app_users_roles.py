import shutil
import sqlite3

import pytest

from delivery_analysis.store import app_users, db


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.sqlite")
    db.migrate(c)
    yield c
    c.close()


def _role(conn, email):
    return conn.execute("SELECT role, is_admin FROM app_user WHERE email = ?", (email,)).fetchone()


def _migrations_upto(tmp_path, number):
    d = tmp_path / "mig"
    d.mkdir()
    for p in db.MIGRATIONS_DIR.glob("[0-9][0-9][0-9][0-9]_*.sql"):
        if int(p.name[:4]) <= number:
            shutil.copy(p, d / p.name)
    return d


def test_backfill(tmp_path):
    c = db.connect(tmp_path / "t.sqlite")
    db.migrate(c, _migrations_upto(tmp_path, 16))
    now = "2026-01-01T00:00:00Z"
    for email, adm in (("a@corp.example", 1), ("b@corp.example", 0)):
        c.execute(
            "INSERT INTO app_user (email, password_hash, is_admin, must_change_password, created_at) "
            "VALUES (?, 'x', ?, 1, ?)", (email, adm, now))
    assert db.migrate(c) >= 17
    assert _role(c, "a@corp.example")["role"] == "admin"
    assert _role(c, "b@corp.example")["role"] == "viewer_all"
    c.close()


def _person_merge_objects(c):
    return {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE name IN ('person_merge', 'person_merge_open')")}


def test_person_merge_created_when_missing(tmp_path):
    c = db.connect(tmp_path / "t.sqlite")
    db.migrate(c, _migrations_upto(tmp_path, 16))
    c.execute("DROP TABLE person_merge")
    assert _person_merge_objects(c) == set()
    db.migrate(c)
    assert _person_merge_objects(c) == {"person_merge", "person_merge_open"}
    c.close()


def test_person_merge_untouched_when_present(tmp_path):
    c = db.connect(tmp_path / "t.sqlite")
    db.migrate(c, _migrations_upto(tmp_path, 16))
    c.execute("INSERT INTO person_merge VALUES ('m1', 'k', 'g', 'G', '{}', '2026-01-01T00:00:00Z', NULL)")
    db.migrate(c)
    assert c.execute("SELECT merge_id FROM person_merge").fetchall()[0][0] == "m1"
    c.close()


def test_role_check_constraint(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO app_user (email, password_hash, is_admin, role, must_change_password, created_at) "
            "VALUES ('x@corp.example', 'x', 0, 'owner', 1, '2026-01-01T00:00:00Z')")


def test_set_role_syncs_is_admin(conn):
    app_users.add_user(conn, "keeper@corp.example", role="admin")
    app_users.add_user(conn, "a@corp.example")
    app_users.set_role(conn, "a@corp.example", "admin")
    assert _role(conn, "a@corp.example")["is_admin"] == 1
    app_users.set_role(conn, "A@corp.example", "viewer_qa")
    r = _role(conn, "a@corp.example")
    assert (r["is_admin"], r["role"]) == (0, "viewer_qa")


def test_set_role_unknown_user(conn):
    app_users.add_user(conn, "a@corp.example")
    with pytest.raises(ValueError):
        app_users.set_role(conn, "a@corp.example", "owner")
    with pytest.raises(LookupError):
        app_users.set_role(conn, "zz@corp.example", "admin")


def test_add_user_role_default(conn):
    assert app_users.ROLES == ("admin", "viewer_all", "viewer_qa", "viewer_delivery")
    assert app_users.add_user(conn, "a@corp.example")
    assert _role(conn, "a@corp.example")["role"] == "viewer_all"
    app_users.add_user(conn, "b@corp.example", is_admin=True)
    r = _role(conn, "b@corp.example")
    assert (r["role"], r["is_admin"]) == ("admin", 1)
    app_users.add_user(conn, "c@corp.example", role="viewer_qa")
    assert _role(conn, "c@corp.example")["is_admin"] == 0
    app_users.add_user(conn, "e@corp.example", role="admin")
    assert _role(conn, "e@corp.example")["is_admin"] == 1
    with pytest.raises(ValueError):
        app_users.add_user(conn, "d@corp.example", role="owner")
    with pytest.raises(ValueError):
        app_users.add_user(conn, "d@corp.example", is_admin=True, role="viewer_qa")
    with pytest.raises(ValueError):
        app_users.add_user(conn, "a@corp.example")


def test_list_users_has_role(conn):
    app_users.add_user(conn, "a@corp.example", role="viewer_qa")
    rows = app_users.list_users(conn)
    assert rows[0]["role"] == "viewer_qa" and rows[0]["is_admin"] is False
    assert {"email", "must_change_password", "created_at", "last_login_at"} <= set(rows[0])


def test_bootstrap(conn):
    env = {"BOOTSTRAP_ADMIN_EMAIL": "Boss@corp.example", "BOOTSTRAP_ADMIN_PASSWORD": "pw-for-test-12"}
    assert app_users.ensure_bootstrap_admin(conn, env) is True
    user = app_users.get_user(conn, "boss@corp.example")
    assert user["must_change_password"] == 0 and user["is_admin"] == 1
    assert _role(conn, "boss@corp.example")["role"] == "admin"
    assert app_users.authenticate(conn, "boss@corp.example", "pw-for-test-12")
    assert app_users.ensure_bootstrap_admin(conn, env) is False


def test_bootstrap_skips(conn):
    env = {"BOOTSTRAP_ADMIN_EMAIL": "boss@corp.example", "BOOTSTRAP_ADMIN_PASSWORD": "pw-for-test-12"}
    assert app_users.ensure_bootstrap_admin(conn, {"BOOTSTRAP_ADMIN_EMAIL": "boss@corp.example"}) is False
    assert app_users.ensure_bootstrap_admin(conn, {"BOOTSTRAP_ADMIN_PASSWORD": "x"}) is False
    assert app_users.ensure_bootstrap_admin(conn, {}) is False
    app_users.add_user(conn, "root@corp.example", is_admin=True)
    assert app_users.ensure_bootstrap_admin(conn, env) is False
    assert app_users.get_user(conn, "boss@corp.example") is None


def test_bootstrap_skips_existing_email(conn):
    app_users.add_user(conn, "boss@corp.example")
    env = {"BOOTSTRAP_ADMIN_EMAIL": "boss@corp.example", "BOOTSTRAP_ADMIN_PASSWORD": "pw-for-test-12"}
    assert app_users.ensure_bootstrap_admin(conn, env) is False
    assert _role(conn, "boss@corp.example")["role"] == "viewer_all"


def test_session_user_role(conn):
    app_users.add_user(conn, "a@corp.example", role="viewer_qa")
    token = app_users.create_session(conn, "a@corp.example")
    assert app_users.session_user(conn, token) == {
        "email": "a@corp.example", "is_admin": False, "must_change_password": True, "role": "viewer_qa"}
    assert app_users.session_user(conn, "nope") is None
    assert app_users.session_user(conn, "") is None


def test_bootstrap_bad_settings_do_not_crash_or_create(conn):
    assert app_users.ensure_bootstrap_admin(conn, {"BOOTSTRAP_ADMIN_EMAIL": "not-an-email", "BOOTSTRAP_ADMIN_PASSWORD": "long-enough-password"}) is False
    assert app_users.list_users(conn) == []


def test_bootstrap_short_password_creates_and_warns(conn, caplog):
    env = {"BOOTSTRAP_ADMIN_EMAIL": "boss@corp.example", "BOOTSTRAP_ADMIN_PASSWORD": "admin"}
    with caplog.at_level("WARNING"):
        assert app_users.ensure_bootstrap_admin(conn, env) is True
    assert app_users.authenticate(conn, "boss@corp.example", "admin") is not None
    assert _role(conn, "boss@corp.example")["role"] == "admin"
    warned = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert len(warned) == 1 and "admin" not in warned[0].replace("administrator", "")


def test_set_role_keeps_one_admin(conn):
    app_users.add_user(conn, "a@corp.example", role="admin")
    app_users.add_user(conn, "b@corp.example", role="admin")
    app_users.set_role(conn, "a@corp.example", "viewer_all")
    with pytest.raises(ValueError, match="administrator must remain"):
        app_users.set_role(conn, "b@corp.example", "viewer_all")  # the other half of a mutual demotion
    assert _role(conn, "b@corp.example")["role"] == "admin"
    app_users.set_role(conn, "b@corp.example", "admin")  # a no-op promotion is still allowed
