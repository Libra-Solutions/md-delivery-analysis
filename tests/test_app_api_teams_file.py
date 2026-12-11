import json

from metrics_seed import REPO
from test_app_api import make
from delivery_analysis.store import db


def test_export_downloads_teams_with_repos_and_cohort(tmp_path):
    client, path, *_ = make(tmp_path)
    conn = db.connect(path)
    conn.execute("INSERT INTO cohort_member (person_id, level, day0) VALUES ('p-ann', 'Mid', '2026-09-19')")
    conn.close()
    response = client.get("/api/teams/export")
    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith('attachment; filename="teams-')
    data = json.loads(response.content)
    core = data["teams"][0]
    assert core["name"] == "Core" and core["repos"] == ["bitbucket:ws/core-repo"]
    assert "Ann Example" in [m["name"] for m in core["members"]]
    assert data["cohort"][0]["name"] == "Ann Example" and data["cohort"][0]["level"] == "Mid"


def test_an_exported_file_imports_into_an_empty_app(tmp_path):
    source, *_ = make(tmp_path / "laptop")
    conn = db.connect(tmp_path / "laptop" / "d.sqlite")
    conn.execute("INSERT INTO cohort_member (person_id, level, day0) VALUES ('p-ann', 'Senior', '2026-08-01')")
    conn.close()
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
    assert lines[0].startswith("Team Core: ") and "Cohort: 1 member(s) imported" in lines
    teams = hosted.get("/api/teams").json()["teams"]
    assert teams[0]["name"] == "Core" and teams[0]["repos"][0]["repository_id"] == REPO
    members = hosted.get("/api/cohort").json()["members"]
    assert [(m["name"], m["level"], m["day0"]) for m in members] == [("Ann Example", "Senior", "2026-08-01")]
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


def test_cohort_list_set_and_remove(tmp_path):
    client, *_ = make(tmp_path)
    assert client.get("/api/cohort").json() == {"members": [], "levels": ["Mid", "Senior"]}
    put = client.put("/api/cohort/p-ann", json={"level": "Mid", "day0": "2026-09-19"})
    assert put.json() == {"person_id": "p-ann", "name": "Ann Example", "level": "Mid", "day0": "2026-09-19"}
    assert client.put("/api/cohort/p-ann", json={"level": "Senior", "day0": "2026-09-01"}).json()["level"] == "Senior"
    assert len(client.get("/api/cohort").json()["members"]) == 1
    assert client.put("/api/cohort/p-ann", json={"level": "Junior", "day0": "2026-09-01"}).status_code == 400
    assert client.put("/api/cohort/p-ann", json={"level": "Mid", "day0": "soon"}).status_code == 400
    assert client.put("/api/cohort/nobody", json={"level": "Mid", "day0": "2026-09-01"}).status_code == 404
    assert client.delete("/api/cohort/p-ann").json() == {"removed": True}
    assert client.delete("/api/cohort/p-ann").status_code == 404
    assert client.get("/api/uplift/year/people").json()["people"] == []
