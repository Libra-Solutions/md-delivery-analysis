import json

from metrics_seed import REPO
from test_app_api import make
from delivery_analysis.store import db


def test_export_downloads_teams_with_repos_and_no_cohort(tmp_path):
    client, path, *_ = make(tmp_path)
    response = client.get("/api/teams/export")
    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith('attachment; filename="teams-')
    data = json.loads(response.content)
    core = data["teams"][0]
    assert core["name"] == "Core" and core["repos"] == ["bitbucket:ws/core-repo"]
    assert "Ann Example" in [m["name"] for m in core["members"]]
    assert "cohort" not in data


def test_an_exported_file_imports_into_an_empty_app(tmp_path):
    source, *_ = make(tmp_path / "laptop")
    content = source.get("/api/teams/export").text

    hosted, path, *_ = make(tmp_path / "hosted", seeded=False)
    conn = db.connect(path)
    conn.execute(
        "INSERT INTO repo_selection (source, repository_id, workspace, slug, added_at) "
        "VALUES ('bitbucket', ?, 'ws', 'core-repo', '2026-10-01T00:00:00Z')", (REPO,)
    )
    conn.close()
    response = hosted.post("/api/teams/import", json={"filename": "teams.json", "content": content})
    assert response.status_code == 200, response.text
    lines = response.json()["lines"]
    assert lines[0].startswith("Team Core: ") and not any("Cohort" in line for line in lines)
    teams = hosted.get("/api/teams").json()["teams"]
    assert teams[0]["name"] == "Core" and teams[0]["repos"][0]["repository_id"] == REPO
    accounts = hosted.get(f"/api/teams/{teams[0]['team_id']}").json()["members"]
    assert any("ann@corp.example" in m["emails"] for m in accounts)


def test_bad_uploads_get_plain_400s(tmp_path):
    client, *_ = make(tmp_path)
    assert client.post("/api/teams/import", json={"filename": "t.json", "content": "{nope"}).json()["detail"] == (
        "The uploaded file is not valid JSON."
    )
    assert client.post("/api/teams/import", json={"filename": "t.csv", "content": "{}"}).status_code == 400
    big = client.post("/api/teams/import", json={"filename": "t.json", "content": " " * 5_000_001})
    assert big.status_code == 400 and "too large" in big.json()["detail"]


def test_the_cohort_endpoints_are_gone(tmp_path):
    client, *_ = make(tmp_path)
    assert client.get("/api/cohort").status_code == 404
    assert client.put("/api/cohort/p-ann", json={"level": "Mid", "day0": "2026-09-19"}).status_code in (404, 405)
