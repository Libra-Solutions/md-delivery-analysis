import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from delivery_analysis.app import auth
from delivery_analysis.app.server import create_app
from delivery_analysis.store import app_users
from delivery_analysis.store.db import connect

PW = "correct horse battery"
ADMIN = "admin@corp.example"
ENV = {"BOOTSTRAP_ADMIN_EMAIL": ADMIN, "BOOTSTRAP_ADMIN_PASSWORD": PW, "INTERNAL_API_TOKEN": "tok-for-test"}


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path / "d.sqlite", environ=ENV, login_required=True)


def _client(app):
    return TestClient(app, base_url="http://127.0.0.1")


def _login(client, email, password=PW):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r


def _seed(app, email, role):
    conn = connect(app.state.auth.db_path)
    try:
        pw = app_users.add_user(conn, email, role=role)
        app_users.change_password(conn, email, pw, PW)
    finally:
        conn.close()


def _as(app, email, role):
    _seed(app, email, role)
    c = _client(app)
    _login(c, email)
    return c


def _admin(app):
    c = _client(app)
    _login(c, ADMIN)
    return c


def _refused(r):
    return r.status_code == 403 and r.json().get("code") == "not_authorised"


def test_qa_people_403(app):
    c = _as(app, "q@corp.example", "viewer_qa")
    r = c.get("/api/people")
    assert _refused(r) and r.json()["detail"] == "You are not authorised to view this."


def test_qa_allowed_routes(app):
    c = _as(app, "q@corp.example", "viewer_qa")
    for path in ("/api/qa", "/api/sources", "/api/teams", "/api/settings", "/api/repos", "/api/projects"):
        assert c.get(path).status_code != 403, path
    assert c.post("/api/repos", json={"repo": "bitbucket:ws/none"}).status_code != 403
    assert c.delete("/api/repos/nope").status_code != 403


def test_qa_post_teams_403(app):
    c = _as(app, "q@corp.example", "viewer_qa")
    assert _refused(c.post("/api/teams", json={"name": "x"}))


def test_qa_prefix_trap(app):
    c = _as(app, "q@corp.example", "viewer_qa")
    assert _refused(c.get("/api/qaz"))
    assert not auth.qa_api_allowed("GET", "/api/qaz")
    assert auth.qa_api_allowed("GET", "/api/qa/export.csv")
    assert auth.qa_api_allowed("GET", "/api/qa")
    assert not auth.qa_api_allowed("POST", "/api/settings")


def test_every_get_route(app):
    c = _as(app, "q@corp.example", "viewer_qa")
    paths = [r.path for r in app.routes if getattr(r, "path", "").startswith("/api/")
             and "GET" in getattr(r, "methods", set())]
    assert paths
    for path in paths:
        concrete = path.replace("{", "x").replace("}", "x") if "{" in path else path
        if concrete == "/api/admin/users":
            continue
        refused = _refused(c.get(concrete))
        assert refused == (not auth.qa_api_allowed("GET", concrete)), path


def test_viewer_all_admin_403(app):
    c = _as(app, "v@corp.example", "viewer_all")
    assert _refused(c.get("/api/admin/users"))
    assert c.get("/api/people").status_code != 403
    assert c.get("/api/qaz").status_code != 403


def test_me_and_login_role(app):
    c = _client(app)
    assert c.get("/api/auth/me").json()["role"] is None
    _seed(app, "q@corp.example", "viewer_qa")
    r = _login(c, "q@corp.example")
    assert r.json()["role"] == "viewer_qa"
    me = c.get("/api/auth/me").json()
    assert me["role"] == "viewer_qa" and me["is_admin"] is False and me["signed_in"] is True
    a = _admin(app).get("/api/auth/me").json()
    assert a["role"] == "admin" and a["is_admin"] is True


def test_add_with_role(app):
    a = _admin(app)
    r = a.post("/api/admin/users", json={"email": "n@corp.example", "role": "viewer_qa"})
    assert r.status_code == 200 and r.json()["password"]
    a.post("/api/admin/users", json={"email": "d@corp.example"})
    roles = {u["email"]: u["role"] for u in a.get("/api/admin/users").json()["users"]}
    assert roles["n@corp.example"] == "viewer_qa" and roles["d@corp.example"] == "viewer_all"
    assert a.post("/api/admin/users", json={"email": "z@corp.example", "role": "owner"}).status_code == 400


def test_put_role(app):
    a = _admin(app)
    q = _as(app, "q@corp.example", "viewer_qa")
    assert _refused(q.get("/api/people"))
    assert a.put("/api/admin/users/q@corp.example/role", json={"role": "viewer_all"}).status_code == 200
    assert q.get("/api/auth/me").json()["role"] == "viewer_all"
    assert q.get("/api/people").status_code != 403
    assert a.put(f"/api/admin/users/{ADMIN}/role", json={"role": "viewer_all"}).status_code == 400
    assert a.put("/api/admin/users/ghost@corp.example/role", json={"role": "admin"}).status_code == 404
    assert a.put("/api/admin/users/q@corp.example/role", json={"role": "owner"}).status_code == 400
    assert a.put("/api/admin/users/q@corp.example/role", json={"role": "admin"}).status_code == 200
    assert q.get("/api/auth/me").json()["is_admin"] is True


def test_put_role_for_an_email_with_a_slash(app):
    # Addresses may contain "/" (reset and remove already handle it); the role route must too.
    a = _admin(app)
    q = _as(app, "dev/ops@corp.example", "viewer_qa")
    r = a.put("/api/admin/users/dev%2Fops%40corp.example/role", json={"role": "viewer_all"})
    assert r.status_code == 200
    assert q.get("/api/auth/me").json()["role"] == "viewer_all"


def test_bootstrap_on_build(tmp_path):
    short = create_app(tmp_path / "s.sqlite", environ={**ENV, "BOOTSTRAP_ADMIN_PASSWORD": "admin"}, login_required=True)
    c = _client(short)
    r = _login(c, ADMIN, "admin")
    assert r.json()["role"] == "admin" and r.json()["must_change_password"] is False
    me = c.get("/api/auth/me").json()
    assert me["role"] == "admin" and me["must_change_password"] is False


def test_internal_token_unchanged(app):
    c = _client(app)
    assert c.get("/api/people").status_code == 401
    assert c.get("/api/people", headers={"X-Internal-Token": "tok-for-test"}).status_code == 200
    assert c.get("/api/admin/users", headers={"X-Internal-Token": "tok-for-test"}).status_code == 401
    assert c.post("/api/refresh", json={}, headers={"X-Internal-Token": "tok-for-test"}).status_code == 401


def test_qa_bypass_attempts(app):
    c = _as(app, "q@corp.example", "viewer_qa")
    for path in ("/api/people/", "/api/QA/x", "/api/qa/../people", "/api/qa%2F..%2Fpeople",
                 "//api/people", "/api/teams/", "/api/admin/users", "/api/qa.x", "/api/auth%2Fx"):
        assert c.get(path).status_code in (403, 404, 307, 308), path
        assert c.get(path, follow_redirects=False).status_code != 200 or path.startswith("/api/qa/"), path
    assert not auth.qa_api_allowed("HEAD", "/api/people")
    assert auth.qa_api_allowed("HEAD", "/api/teams")
    assert not auth.qa_api_allowed("DELETE", "/api/teams")
    assert not auth.qa_api_allowed("GET", "/api/teams/")
    assert not auth.qa_api_allowed("GET", "/api/admin/users")


def test_demoted_admin_loses_admin_next_request(app):
    a = _admin(app)
    _seed(app, "b@corp.example", "admin")
    b = _client(app)
    _login(b, "b@corp.example")
    assert b.get("/api/admin/users").status_code == 200
    assert a.put("/api/admin/users/b@corp.example/role", json={"role": "viewer_qa"}).status_code == 200
    assert _refused(b.get("/api/admin/users"))
    assert _refused(b.get("/api/people"))


def test_allowlist_json_exact():
    assert auth.QA_ALLOWLIST == {
        "pages": ["/qa", "/selection", "/account/password", "/denied", "/login"],
        "api_prefixes": ["/api/qa", "/api/repos", "/api/projects", "/api/auth"],
        "api_exact": ["/api/sources", "/api/refresh", "/api/version", "/api/health"],
        "api_get_only": ["/api/teams", "/api/settings"],
    }
    on_disk = json.loads((Path(auth.__file__).parent / "qa_allowlist.json").read_text(encoding="utf-8"))
    assert on_disk == auth.QA_ALLOWLIST


def test_head_on_get_only_and_bypass_helpers():
    assert auth.qa_api_allowed("HEAD", "/api/settings")
    assert not auth.qa_api_allowed("PUT", "/api/settings")
    assert not auth.qa_api_allowed("GET", "//api/qa")
    assert not auth.qa_api_allowed("GET", "/api/QA")
    assert not auth.qa_api_allowed("GET", "/api/qa/../admin/users")  # dot segments are refused outright


def test_printed_first_admin_has_the_admin_role(tmp_path, capsys):
    # PR #11's admin@localhost fallback must be a real admin under roles (role column, not only is_admin).
    import re
    c = _client(create_app(tmp_path / "f.sqlite", environ={"INTERNAL_API_TOKEN": "tok-for-test"}, login_required=True))
    password = re.search(r"one-time password (\S+) ", capsys.readouterr().out).group(1)
    r = _login(c, "admin@localhost", password)
    assert r.json()["role"] == "admin" and r.json()["is_admin"] is True


def test_bootstrap_settings_win_over_the_printed_first_admin(tmp_path, capsys):
    c = _client(create_app(tmp_path / "b.sqlite", environ=ENV, login_required=True))
    assert "one-time password" not in capsys.readouterr().out
    assert _login(c, ADMIN).json()["role"] == "admin"


def test_put_role_returns_404_when_the_user_vanishes_mid_request(app, monkeypatch):
    c = _client(app)
    _login(c, ADMIN)
    assert c.post("/api/admin/users", json={"email": "gone@corp.example"}).status_code == 200

    def removed_meanwhile(conn, email, role):
        raise LookupError("No such user.")

    monkeypatch.setattr(app_users, "set_role", removed_meanwhile)
    r = c.put("/api/admin/users/gone@corp.example/role", json={"role": "viewer_qa"})
    assert r.status_code == 404
