from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from delivery_analysis.app.auth import COOKIE, login_required_from
from delivery_analysis.app.server import create_app
from delivery_analysis.cli.main import main
from delivery_analysis.store import app_users
from delivery_analysis.store.db import connect, migrate

ADMIN = "admin@corp.example"
ALICE = "alice@corp.example"
NEW_PASSWORD = "correct horse battery"


def _app(tmp_path, **kw):
    kw.setdefault("login_required", True)
    return create_app(tmp_path / "d.sqlite", **kw)


def _seed(tmp_path, email, *, is_admin=False, changed=True):
    conn = connect(tmp_path / "d.sqlite")
    try:
        migrate(conn)
        password = app_users.add_user(conn, email, is_admin=is_admin)
        if changed:
            app_users.change_password(conn, email, password, NEW_PASSWORD)
            return NEW_PASSWORD
        return password
    finally:
        conn.close()


def _client(app):
    return TestClient(app, base_url="http://127.0.0.1")


def _login(client, email, password):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_login_required_follows_public_hosts_and_the_override():
    assert login_required_from({}, ()) is False
    assert login_required_from({}, ("app.example",)) is True
    assert login_required_from({"LOGIN_REQUIRED": "0"}, ("app.example",)) is False
    assert login_required_from({"LOGIN_REQUIRED": "1"}, ()) is True


def test_without_login_required_the_api_stays_open(tmp_path):
    client = _client(_app(tmp_path, login_required=False))
    assert client.get("/api/teams").status_code == 200
    me = client.get("/api/auth/me").json()
    assert me["login_required"] is False and me["is_admin"] is True


def test_every_api_route_rejects_anonymous_callers(tmp_path):
    app = _app(tmp_path)
    client = _client(app)
    data_routes = [r.path for r in app.routes if getattr(r, "path", "").startswith("/api/")
                   and "GET" in getattr(r, "methods", set()) and "{" not in r.path]
    open_routes = {"/api/auth/me", "/api/version"}
    for path in data_routes:
        if path in open_routes:
            continue
        r = client.get(path)
        assert r.status_code == 401, path
        assert r.json()["code"] == "sign_in_required"
    assert client.get("/api/people/somebody").status_code == 401
    assert client.post("/api/refresh", json={}).status_code == 401
    assert client.get("/openapi.json").status_code == 401
    assert client.get("/api/version").status_code == 200


def test_wrong_password_and_unknown_email_get_the_same_answer(tmp_path):
    _seed(tmp_path, ALICE)
    client = _client(_app(tmp_path))
    wrong = _login(client, ALICE, "not the password")
    unknown = _login(client, "stranger@other.example", "whatever it is")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert "not authorised" in wrong.json()["detail"]


def test_email_is_compared_case_insensitively(tmp_path):
    _seed(tmp_path, ALICE)
    client = _client(_app(tmp_path))
    r = _login(client, "  Alice@CORP.example ", NEW_PASSWORD)
    assert r.status_code == 200
    assert r.json()["email"] == ALICE
    assert client.get("/api/teams").status_code == 200


def test_session_cookie_is_httponly_and_secure_on_public_hosts(tmp_path):
    _seed(tmp_path, ALICE)
    client = _client(_app(tmp_path, public_hosts=("app.example",)))
    r = _login(client, ALICE, NEW_PASSWORD)
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie


def test_first_sign_in_forces_a_password_change(tmp_path):
    one_time = _seed(tmp_path, ALICE, changed=False)
    client = _client(_app(tmp_path))
    r = _login(client, ALICE, one_time)
    assert r.status_code == 200 and r.json()["must_change_password"] is True
    blocked = client.get("/api/teams")
    assert blocked.status_code == 403 and blocked.json()["code"] == "password_change_required"
    short = client.post("/api/auth/password", json={"current_password": one_time, "new_password": "short"})
    assert short.status_code == 400
    ok = client.post("/api/auth/password", json={"current_password": one_time, "new_password": NEW_PASSWORD})
    assert ok.status_code == 200
    assert client.get("/api/teams").status_code == 200


def test_logout_ends_the_session(tmp_path):
    _seed(tmp_path, ALICE)
    client = _client(_app(tmp_path))
    _login(client, ALICE, NEW_PASSWORD)
    token = client.cookies.get(COOKIE)
    client.post("/api/auth/logout")
    client.cookies.set(COOKIE, token)  # replaying the old cookie must not work
    assert client.get("/api/teams").status_code == 401


def test_non_admin_cannot_manage_users(tmp_path):
    _seed(tmp_path, ALICE)
    client = _client(_app(tmp_path))
    _login(client, ALICE, NEW_PASSWORD)
    r = client.get("/api/admin/users")
    assert r.status_code == 403 and r.json()["code"] == "not_authorised"
    assert client.post("/api/admin/users", json={"email": "x@corp.example"}).status_code == 403


def test_admin_adds_resets_and_removes_a_person(tmp_path):
    _seed(tmp_path, ADMIN, is_admin=True)
    app = _app(tmp_path)
    admin = _client(app)
    _login(admin, ADMIN, NEW_PASSWORD)
    added = admin.post("/api/admin/users", json={"email": "Bob@Corp.example"}).json()
    assert added["email"] == "bob@corp.example" and len(added["password"]) >= 12
    assert admin.post("/api/admin/users", json={"email": "bob@corp.example"}).status_code == 400
    users = {u["email"]: u for u in admin.get("/api/admin/users").json()["users"]}
    assert users["bob@corp.example"]["must_change_password"] is True
    assert "password_hash" not in users["bob@corp.example"]

    bob = _client(app)
    assert _login(bob, "bob@corp.example", added["password"]).status_code == 200
    bob.post("/api/auth/password", json={"current_password": added["password"], "new_password": NEW_PASSWORD})
    assert bob.get("/api/teams").status_code == 200

    reset = admin.post("/api/admin/users/bob@corp.example/reset").json()
    assert bob.get("/api/teams").status_code == 401  # a reset signs the person out
    assert _login(bob, "bob@corp.example", reset["password"]).status_code == 200

    assert admin.delete("/api/admin/users/bob@corp.example").status_code == 200
    assert bob.get("/api/auth/me").json()["signed_in"] is False
    assert _login(bob, "bob@corp.example", reset["password"]).status_code == 401


def test_admin_account_cannot_be_removed_from_the_screen(tmp_path):
    _seed(tmp_path, ADMIN, is_admin=True)
    admin = _client(_app(tmp_path))
    _login(admin, ADMIN, NEW_PASSWORD)
    assert admin.delete(f"/api/admin/users/{ADMIN}").status_code == 400
    assert admin.post(f"/api/admin/users/{ADMIN}/reset").status_code == 400


def test_repeated_failures_lock_the_email(tmp_path):
    _seed(tmp_path, ALICE)
    client = _client(_app(tmp_path))
    for _ in range(5):
        assert _login(client, ALICE, "wrong password!").status_code == 401
    assert _login(client, ALICE, NEW_PASSWORD).status_code == 429


def test_internal_token_allows_reads_only(tmp_path):
    _seed(tmp_path, ADMIN, is_admin=True)
    client = _client(_app(tmp_path, environ={"INTERNAL_API_TOKEN": "s3cret-internal"}))
    good = {"x-internal-token": "s3cret-internal"}
    assert client.get("/api/teams", headers=good).status_code == 200
    assert client.get("/api/teams", headers={"x-internal-token": "guess"}).status_code == 401
    assert client.post("/api/refresh", json={}, headers=good).status_code == 401
    assert client.get("/api/admin/users", headers=good).status_code == 401


def test_internal_token_is_ignored_when_not_configured(tmp_path):
    client = _client(_app(tmp_path))
    assert client.get("/api/teams", headers={"x-internal-token": ""}).status_code == 401


def test_sign_in_does_not_move_the_data_version(tmp_path):
    _seed(tmp_path, ALICE)
    app = _app(tmp_path)
    client = _client(app)
    before = client.get("/api/version").json()["version"]
    _login(client, ALICE, NEW_PASSWORD)
    client.post("/api/auth/logout")
    assert app.state.context.write_count == 0
    assert client.get("/api/version").json()["version"] == before


def test_expired_sessions_are_refused(tmp_path):
    conn = connect(tmp_path / "s.sqlite")
    migrate(conn)
    app_users.add_user(conn, ALICE)
    past = datetime.now(timezone.utc) - timedelta(days=app_users.SESSION_DAYS + 1)
    token = app_users.create_session(conn, ALICE, now=past)
    assert app_users.session_user(conn, token) is None
    fresh = app_users.create_session(conn, ALICE)
    assert app_users.session_user(conn, fresh)["email"] == ALICE
    stored = [r[0] for r in conn.execute("SELECT token_hash FROM app_session")]
    assert fresh not in stored  # only the hash is kept
    conn.close()


def test_passwords_are_hashed_with_a_salt():
    a, b = app_users.hash_password("same password"), app_users.hash_password("same password")
    assert a != b and "same password" not in a
    assert app_users.verify_password("same password", a)
    assert not app_users.verify_password("other password", a)
    assert not app_users.verify_password("x", "garbage")


def test_users_cli_adds_lists_and_removes(tmp_path, capsys):
    env = {"GITHUB_ANALYSIS_RESULTS": str(tmp_path)}
    env_file = tmp_path / ".env"
    assert main(["users", "add", "Admin@Corp.example", "--admin"], env_path=env_file, environ=env) == 0
    out = capsys.readouterr().out
    assert "admin@corp.example as administrator" in out and "One-time password" in out
    assert main(["users", "list"], env_path=env_file, environ=env) == 0
    assert "admin@corp.example  (admin, must change password)" in capsys.readouterr().out
    assert main(["users", "add", "admin@corp.example"], env_path=env_file, environ=env) == 2
    assert main(["users", "remove", "admin@corp.example"], env_path=env_file, environ=env) == 0
    assert "Removed." in capsys.readouterr().out


@pytest.mark.parametrize("bad", ["", "no-at-sign", "@corp.example", "a b@corp.example"])
def test_bad_emails_are_rejected(bad):
    with pytest.raises(ValueError):
        app_users.normalise_email(bad)


def test_parallel_wrong_guesses_cannot_pass_the_limit(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    _seed(tmp_path, ALICE)
    app = _app(tmp_path)
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda _: _login(_client(app), ALICE, "wrong password!").status_code, range(12)))
    assert codes.count(401) <= 5 and codes.count(429) >= 7
    assert _login(_client(app), ALICE, NEW_PASSWORD).status_code == 429


def test_wrong_current_password_counts_toward_the_lock(tmp_path):
    _seed(tmp_path, ALICE)
    client = _client(_app(tmp_path))
    _login(client, ALICE, NEW_PASSWORD)
    body = {"current_password": "not it at all", "new_password": "another long password"}
    codes = [client.post("/api/auth/password", json=body).status_code for _ in range(6)]
    assert codes[:5] == [400] * 5 and codes[5] == 429


def test_admin_reset_lifts_a_lock(tmp_path):
    _seed(tmp_path, ADMIN, is_admin=True)
    _seed(tmp_path, ALICE)
    app = _app(tmp_path)
    for _ in range(5):
        _login(_client(app), ALICE, "wrong password!")
    admin = _client(app)
    _login(admin, ADMIN, NEW_PASSWORD)
    password = admin.post(f"/api/admin/users/{ALICE}/reset").json()["password"]
    assert _login(_client(app), ALICE, password).status_code == 200


def test_failures_across_all_emails_are_capped(tmp_path):
    from delivery_analysis.app import auth
    cfg = auth.AuthConfig(tmp_path / "x.sqlite", login_required=True, secure_cookie=False)
    allowed = [cfg.try_attempt(f"user{i}@corp.example", now=1.0) for i in range(auth.MAX_FAILURES_ALL + 3)]
    assert allowed.count(True) == auth.MAX_FAILURES_ALL
    assert cfg.try_attempt("late@corp.example", now=1.0 + auth.LOCK_SECONDS) is True  # old entries are pruned
    assert len(cfg._failures) == 1


def test_non_ascii_internal_token_is_refused_not_an_error(tmp_path):
    client = _client(_app(tmp_path, environ={"INTERNAL_API_TOKEN": "s3cret-internal"}))
    assert client.get("/api/teams", headers={"x-internal-token": "caf\u00e9".encode("utf-8")}).status_code == 401


def _reset_during_verify(monkeypatch, tmp_path, email):
    """Make the next password check pause while an administrator resets that person's password."""
    real = app_users.verify_password
    fired = []

    def verify(password, stored):
        ok = real(password, stored)
        if not fired:
            fired.append(True)
            conn = connect(tmp_path / "d.sqlite")
            try:
                fired.append(app_users.reset_password(conn, email))
            finally:
                conn.close()
        return ok

    monkeypatch.setattr(app_users, "verify_password", verify)
    return fired


def test_login_racing_a_password_reset_gets_no_session(tmp_path, monkeypatch):
    password = _seed(tmp_path, ALICE)
    client = _client(_app(tmp_path))
    _reset_during_verify(monkeypatch, tmp_path, ALICE)
    assert _login(client, ALICE, password).status_code == 401
    conn = connect(tmp_path / "d.sqlite")
    try:
        assert conn.execute("SELECT COUNT(*) FROM app_session").fetchone()[0] == 0
    finally:
        conn.close()


def test_password_change_racing_a_reset_cannot_undo_it(tmp_path, monkeypatch):
    password = _seed(tmp_path, ALICE)
    fired = _reset_during_verify(monkeypatch, tmp_path, ALICE)
    conn = connect(tmp_path / "d.sqlite")
    try:
        with pytest.raises(PermissionError):
            app_users.change_password(conn, ALICE, password, "another long passphrase")
        user = app_users.get_user(conn, ALICE)
        assert user["must_change_password"] == 1
        assert app_users.verify_password(fired[1], user["password_hash"])
    finally:
        conn.close()


def test_an_email_with_a_slash_can_be_reset_and_removed(tmp_path):
    _seed(tmp_path, ADMIN, is_admin=True)
    admin = _client(_app(tmp_path))
    _login(admin, ADMIN, NEW_PASSWORD)
    assert admin.post("/api/admin/users", json={"email": "dev/ops@corp.example"}).status_code == 200
    assert admin.post("/api/admin/users/dev%2Fops%40corp.example/reset").status_code == 200
    assert admin.delete("/api/admin/users/dev%2Fops%40corp.example").status_code == 200
    assert "dev/ops@corp.example" not in {u["email"] for u in admin.get("/api/admin/users").json()["users"]}


def test_a_duplicate_add_that_slips_past_the_check_is_still_a_value_error(tmp_path, monkeypatch):
    _seed(tmp_path, ALICE)
    monkeypatch.setattr(app_users, "get_user", lambda conn, email: None)  # as if a parallel add won the race
    conn = connect(tmp_path / "d.sqlite")
    try:
        with pytest.raises(ValueError, match="already allowed"):
            app_users.add_user(conn, ALICE)
    finally:
        conn.close()


BOOT = "first admin one-time 42"


def test_admin_password_setting_creates_the_first_admin_who_must_change_it(tmp_path):
    env = {"ADMIN_EMAIL": "Boss@Corp.example", "ADMIN_PASSWORD": BOOT}
    client = _client(_app(tmp_path, environ=env))
    r = _login(client, "boss@corp.example", BOOT)
    assert r.status_code == 200 and r.json()["is_admin"] and r.json()["must_change_password"]
    assert client.post("/api/auth/password", json={"current_password": BOOT, "new_password": NEW_PASSWORD}).status_code == 200
    # A restart with the setting still present must not undo the change.
    again = _client(_app(tmp_path, environ=env))
    assert _login(again, "boss@corp.example", BOOT).status_code == 401
    assert _login(again, "boss@corp.example", NEW_PASSWORD).status_code == 200


def test_admin_email_defaults_to_admin_at_localhost(tmp_path):
    client = _client(_app(tmp_path, environ={"ADMIN_PASSWORD": BOOT}))
    assert _login(client, "admin@localhost", BOOT).status_code == 200


def test_admin_password_setting_is_ignored_once_an_admin_exists(tmp_path):
    _seed(tmp_path, ADMIN, is_admin=True)
    _app(tmp_path, environ={"ADMIN_EMAIL": "other@corp.example", "ADMIN_PASSWORD": BOOT})
    conn = connect(tmp_path / "d.sqlite")
    try:
        assert [u["email"] for u in app_users.list_users(conn)] == [ADMIN]
    finally:
        conn.close()


@pytest.mark.parametrize("weak", ["admin", "short pass"])
def test_a_weak_admin_password_setting_creates_nobody(tmp_path, weak):
    client = _client(_app(tmp_path, environ={"ADMIN_PASSWORD": weak}))
    assert _login(client, "admin@localhost", weak).status_code == 401


def test_no_admin_password_setting_creates_nobody(tmp_path):
    _app(tmp_path, environ={"ADMIN_EMAIL": "boss@corp.example"})
    conn = connect(tmp_path / "d.sqlite")
    try:
        assert app_users.list_users(conn) == []
    finally:
        conn.close()
