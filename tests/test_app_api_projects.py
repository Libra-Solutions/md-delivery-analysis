import pytest

from delivery_analysis.connectors.jira.selection import parse_project
from delivery_analysis.connectors.jira.statuses import SEED
from jira_fakes import FakeJira, issue, jira_ts
from test_app_api import make

EMAIL = "me@corp.example"
JIRA_TOKEN = "tok-jira-LEAK-7"


@pytest.fixture
def fake():
    api = FakeJira(email=EMAIL, token=JIRA_TOKEN)
    api.add_project("MD", 10001, "Move Docs", list(SEED) + ["Brand New"])
    api.add_project("OPS", 10002, "Operations", list(SEED))
    for number in range(1, 6):
        api.add_issue(issue(number, f"MD-{number}", points=3, updated=jira_ts(2)))
    return api


def client_for(tmp_path, fake, *, email=EMAIL, token=JIRA_TOKEN):
    environ = {}
    if token:
        environ["ATLASSIAN"] = token
    if email:
        environ["ATLASSIAN_EMAIL"] = email
    client, *_ = make(tmp_path, environ=environ, transport=fake.transport())
    return client


@pytest.mark.parametrize("text, key", [
    ("MD", "MD"),
    ("md", "MD"),
    ("jira:md", "MD"),
    (" JIRA:MD ", "MD"),
    ("MD-12", "MD"),
    ("https://acme.atlassian.net/browse/MD-12", "MD"),
    ("https://acme.atlassian.net/browse/MD", "MD"),
    ("https://acme.atlassian.net/jira/software/projects/MD/boards/1", "MD"),
    ("https://acme.atlassian.net/jira/software/c/projects/OPS/issues?jql=x", "OPS"),
])
def test_parse_project_accepts_keys_prefixes_and_links(text, key):
    assert parse_project(text) == key


@pytest.mark.parametrize("text, message", [
    ("", "Enter a Jira project key"),
    ("bitbucket:x", "Only Jira"),
    ("M D", "not a valid project key"),
    ("https://acme.atlassian.net/wiki/spaces/X", "no project"),
])
def test_parse_project_refuses_bad_input(text, message):
    with pytest.raises(ValueError, match=message):
        parse_project(text)


@pytest.mark.parametrize("text", [
    "MD", "jira:md",
    "https://acme.atlassian.net/browse/MD-12",
    "https://acme.atlassian.net/jira/software/projects/MD/boards/1",
])
def test_add_list_and_remove_a_project(tmp_path, fake, text):
    client = client_for(tmp_path, fake)
    added = client.post("/api/projects", json={"project": text})
    assert added.status_code == 200, added.text
    body = added.json()
    assert (body["project_key"], body["name"], body["project_id"]) == ("MD", "Move Docs", "10001")
    assert body["story_points_field"] == "customfield_10004"
    assert body["unmapped"] == ["Brand New"]
    rows = client.get("/api/projects").json()["projects"]
    assert [(r["project_key"], r["status"], r["issues"]) for r in rows] == [("MD", "never", 0)]
    assert client.delete("/api/projects/md").json() == {"removed": 1}
    assert client.delete("/api/projects/MD").status_code == 404
    assert client.get("/api/projects").json()["projects"] == []


def test_an_explicit_points_field_is_used(tmp_path, fake):
    client = client_for(tmp_path, fake)
    body = client.post("/api/projects", json={"project": "MD", "points_field": "customfield_11168"}).json()
    assert body["story_points_field"] == "customfield_11168"
    bad = client.post("/api/projects", json={"project": "MD", "points_field": "customfield_00000"})
    assert bad.status_code == 400 and "was not found" in bad.json()["detail"]


@pytest.mark.parametrize("project, kwargs, message", [
    ("ZZ", {}, "was not found"),
    ("MD", {"token": ""}, "ATLASSIAN is not set"),
    ("MD", {"email": ""}, "ATLASSIAN_EMAIL"),
    ("MD", {"token": "wrong-LEAK"}, "rejected"),
    ("bitbucket:x", {}, "Only Jira"),
    ("M D", {}, "project key"),
])
def test_adding_explains_what_is_wrong_without_leaking_the_token(tmp_path, fake, project, kwargs, message):
    client = client_for(tmp_path, fake, **kwargs)
    response = client.post("/api/projects", json={"project": project})
    assert response.status_code == 400
    assert message in response.json()["detail"]
    assert JIRA_TOKEN not in response.text and "wrong-LEAK" not in response.text
    assert client.get("/api/projects").json()["projects"] == []


def test_a_near_tie_asks_for_a_points_field_in_web_words(tmp_path):
    api = FakeJira(email=EMAIL, token=JIRA_TOKEN)
    api.add_project("MD", 10001, "Move Docs", list(SEED))
    for number in range(1, 6):
        api.add_issue(issue(number, f"MD-{number}", points=3, extra={"customfield_11168": 3}))
    response = client_for(tmp_path, api).post("/api/projects", json={"project": "MD"})
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert "Choose a story points field." in detail and "--points-field" not in detail


def test_available_lists_projects_the_token_can_see(tmp_path, fake):
    client = client_for(tmp_path, fake)
    assert client.get("/api/projects/available").json() == {"projects": [
        {"key": "MD", "name": "Move Docs"}, {"key": "OPS", "name": "Operations"},
    ]}
    missing = client_for(tmp_path / "other", fake, token="").get("/api/projects/available")
    assert missing.status_code == 400 and "ATLASSIAN" in missing.json()["detail"]


def test_statuses_can_be_read_and_mapped(tmp_path, fake):
    client = client_for(tmp_path, fake)
    client.post("/api/projects", json={"project": "MD"})
    body = client.get("/api/projects/MD/statuses").json()
    by_name = {s["name"]: s["category"] for s in body["statuses"]}
    assert by_name["Brand New"] is None
    assert "done" in body["categories"]
    mapped = client.put("/api/projects/MD/statuses", json={"status": "Brand New", "category": "todo"})
    assert mapped.json() == {"project_key": "MD", "status": "Brand New", "category": "todo"}
    after = {s["name"]: s["category"] for s in client.get("/api/projects/MD/statuses").json()["statuses"]}
    assert after["Brand New"] == "todo"
    bad = client.put("/api/projects/MD/statuses", json={"status": "Brand New", "category": "finished"})
    assert bad.status_code == 400
    assert client.put("/api/projects/OPS/statuses", json={"status": "X", "category": "todo"}).status_code == 404
    assert client.get("/api/projects/OPS/statuses").status_code == 404


def test_client_projects_pages_until_the_last_page():
    import httpx
    from delivery_analysis.connectors.jira.client import JiraClient

    starts = []

    def handler(request):
        start = int(request.url.params["startAt"])
        starts.append(start)
        if start == 0:
            return httpx.Response(200, json={"values": [{"key": "A"}, {"key": "B"}], "isLast": False})
        return httpx.Response(200, json={"values": [{"key": "C"}], "isLast": True})

    client = JiraClient(EMAIL, JIRA_TOKEN, base_url="https://acme.example", transport=httpx.MockTransport(handler))
    assert [p["key"] for p in client.projects()] == ["A", "B", "C"]
    assert starts == [0, 2]
