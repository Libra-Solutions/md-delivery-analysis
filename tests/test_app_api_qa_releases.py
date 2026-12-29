import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from metrics_seed import prop, put
from qa_seed import seed_dashboard
from delivery_analysis.app import auth  # noqa: F401
from delivery_analysis.app.refresh import RefreshWorker
from delivery_analysis.app.server import create_app
from delivery_analysis.settings import Settings
from delivery_analysis.store import app_users, db

CLOCK = lambda: datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)  # noqa: E731
KEYS = {"project", "today", "as_of", "browse_url", "releases", "families", "majors", "totals", "kpis", "by_origin",
        "by_status", "major_view", "defects", "caught", "before_first_window"}
PW = "correct horse battery"
ADMIN = "admin@corp.example"
ENV = {"BOOTSTRAP_ADMIN_EMAIL": ADMIN, "BOOTSTRAP_ADMIN_PASSWORD": PW, "INTERNAL_API_TOKEN": "tok-for-test"}


def _seed(path):
    conn = db.connect(path)
    db.migrate(conn)
    seed_dashboard(conn)
    version = {"id": "1", "name": "3.41.0", "releaseDate": "2026-11-12", "released": True}
    put(conn, "work_item", source="jira", source_id="md900", project="MD", key="MD-900", type="Defect",
        summary="Save fails", status="Done", status_category="done", created_at="2026-11-20T10:00:00Z",
        assignee_account="acc-tess", fetched_at="2026-12-01T00:00:00Z")
    prop(conn, "work_item", "md900", "fix_versions", json.dumps([version]))
    conn.close()


def _client(tmp_path, jira_url=None):
    path = tmp_path / "d.sqlite"
    _seed(path)
    environ = {"JIRA_BASE_URL": jira_url} if jira_url else {}
    app = create_app(path, settings=Settings(db_path=path), environ=environ,
                     worker=RefreshWorker(lambda s, f: "ok"), clock=CLOCK, port=8000)
    return TestClient(app, base_url="http://127.0.0.1")


def test_shape(tmp_path):
    client = _client(tmp_path, "https://api.atlassian.com/ex/jira/abc")
    r = client.get("/api/qa/releases")
    assert r.status_code == 200
    data = r.json()
    assert KEYS <= set(data)
    assert data["project"] == "MD" and data["today"] == "2026-12-17"
    assert data["browse_url"] == "https://keyjira.atlassian.net/browse/"
    assert "api.atlassian.com" not in r.text
    assert "acc-tess" not in r.text and "Tess" not in r.text


def test_qa_unchanged(tmp_path):
    client = _client(tmp_path)
    data = client.get("/api/qa").json()
    assert "releases" in data and "sprints" in data and "headline" in data
    assert "browse_url" not in data and "majors" not in data


@pytest.fixture
def auth_app(tmp_path):
    return create_app(tmp_path / "a.sqlite", environ=ENV, login_required=True)


def _as(app, email, role):
    conn = db.connect(app.state.auth.db_path)
    try:
        pw = app_users.add_user(conn, email, role=role)
        app_users.change_password(conn, email, pw, PW)
    finally:
        conn.close()
    c = TestClient(app, base_url="http://127.0.0.1")
    r = c.post("/api/auth/login", json={"email": email, "password": PW})
    assert r.status_code == 200, r.text
    return c


def test_viewer_qa_gets_200(auth_app):
    c = _as(auth_app, "q@corp.example", "viewer_qa")
    r = c.get("/api/qa/releases")
    assert r.status_code == 200
    assert KEYS <= set(r.json())


def test_anonymous_refused(auth_app):
    c = TestClient(auth_app, base_url="http://127.0.0.1")
    assert c.get("/api/qa/releases").status_code in (401, 403)


def test_unreadable_rules_file_is_a_clear_error(tmp_path, monkeypatch):
    from delivery_analysis.app import api

    def broken():
        raise ValueError("bad json")

    monkeypatch.setattr(api, "load_rules", broken)
    r = _client(tmp_path).get("/api/qa/releases")
    assert r.status_code == 500 and "rules file" in r.json()["detail"]
