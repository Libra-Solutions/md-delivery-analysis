from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from delivery_analysis.app.refresh import RefreshWorker
from delivery_analysis.app.server import create_app
from delivery_analysis.metrics.delivery import incidents_weekly
from delivery_analysis.settings import Settings
from delivery_analysis.store import db
from metrics_seed import pr, prop, put

NOW = datetime(2026, 12, 29, 16, 0, tzinfo=timezone.utc)


def make(tmp_path, environ=None):
    path = tmp_path / "d.sqlite"
    conn = db.connect(path)
    db.migrate(conn)
    pr(conn, 1, "acc-ann", "MERGED", "2026-12-22T15:00:00Z", "2026-12-22T15:00:00Z")
    # PR history older than the window, so every shown week is returned with a rate.
    pr(conn, 2, "acc-ann", "MERGED", "2025-01-07T15:00:00Z", "2025-01-07T15:00:00Z")
    put(conn, "work_item", source="jira", source_id="md1", project="MD", key="MD-1", type="Defect",
        status="To Do", created_at="2026-12-23T15:00:00Z")
    prop(conn, "work_item", "md1", "priority", "Critical")
    conn.close()
    app = create_app(path, settings=Settings(db_path=path), environ=environ or {}, worker=RefreshWorker(lambda s, f: "ok"),
                     clock=lambda: NOW, port=8000)
    return TestClient(app, base_url="http://127.0.0.1"), path


def test_default_shape(tmp_path):
    client, _ = make(tmp_path)
    response = client.get("/api/delivery/incidents")
    assert response.status_code == 200
    data = response.json()
    assert (data["weeks"], data["per"], len(data["rows"])) == (52, 5, 52)
    assert data["priorities"] == ["Highest", "High"]
    assert data["rows"][-1] == {"week": "2026-12-21", "merged_prs": 1, "incidents": 0, "rate": 0.0}


def test_params_and_env_pass_through(tmp_path, monkeypatch):
    # The app's environment (which includes .env) decides, not the process environment.
    monkeypatch.setenv("INCIDENT_PRIORITIES", "Low")
    client, path = make(tmp_path, {"INCIDENT_PRIORITIES": "Critical"})
    data = client.get("/api/delivery/incidents?weeks=4&per=100").json()
    conn = db.connect(path)
    tz = Settings(db_path=path).report_tz
    assert data == incidents_weekly(conn, NOW.astimezone(tz).date(), tz, weeks=4, per=100, priorities=["Critical"])
    conn.close()
    assert data["rows"][-1]["rate"] == 100.0


@pytest.mark.parametrize("query", ["weeks=3", "weeks=157"])
def test_weeks_out_of_range_400(tmp_path, query):
    client, _ = make(tmp_path)
    assert client.get(f"/api/delivery/incidents?{query}").status_code == 400


@pytest.mark.parametrize("query", ["per=0", "per=10001"])
def test_per_out_of_range_400(tmp_path, query):
    client, _ = make(tmp_path)
    assert client.get(f"/api/delivery/incidents?{query}").status_code == 400


@pytest.mark.parametrize("query", ["weeks=abc", "per=1.5", "weeks=", "weeks=1_0", "per=%205", "per=%2B5", "per=%D9%A5"])
def test_non_integer_400(tmp_path, query):
    client, _ = make(tmp_path)
    response = client.get(f"/api/delivery/incidents?{query}")
    assert response.status_code == 400
    assert response.json()["detail"]
